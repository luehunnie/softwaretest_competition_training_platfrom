import ctypes
import importlib.util
import os
import secrets
import socket
import subprocess
import sys
import time


LOCAL = "127.0.0.1"
PORTS = {"function": (13306, 16379, 19999), "performance": (23306, 26379, 29999)}
MYSQLD = "mysql/bin/mysqld.exe"
MYSQL = "mysql/bin/mysql.exe"
REDIS = "redis/redis-server.exe"
JAVA = "jre/bin/java.exe"
CADDY = "caddy/caddy.exe"
SCHEMA = "源码/jshERP-boot/docs/jsh_erp.sql"
SEED = "数据/30训练账号与业务.sql"


def missing_components(config):
    package = config.project_dir / "windows-erp"
    paths = [
        *(package / name for name in (MYSQLD, MYSQL, REDIS, JAVA, CADDY, "jshERP.jar", "web/index.html")),
        *(config.deployment_dir / name for name in ("构建/reset.py", "构建/Caddyfile", SCHEMA, SEED)),
        config.version_dir / "catalog.json",
    ]
    if (config.version_dir / "catalog.json").is_file():
        paths.extend(config.version_dir / version[key] for version in config.versions.values() for key in ("manifest", "seed"))
    missing = [str(path.relative_to(config.project_dir)) for path in paths if not path.is_file()]
    missing.extend(name for name in ("pymysql", "cryptography", "redis") if not importlib.util.find_spec(name))
    return missing


def credentials(config, *, create=False):
    path = config.deployment_dir / ".训练密钥.env"
    if create and not path.exists():
        keys = ("ERP_DB_PASSWORD", "ERP_DB_ROOT_PASSWORD", "ERP_RESET_KEY")
        path.write_text("".join(f"{key}={secrets.token_hex(24)}\n" for key in keys), encoding="ascii")
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8-sig").splitlines()
                if line and not line.startswith("#"))


def reset_key(instance, config):
    return (os.getenv(f"ERP_{instance.target.upper()}_RESET_KEY") or os.getenv("ERP_RESET_KEY")
            or credentials(config)["ERP_RESET_KEY"])


class WindowsJob:
    # 关闭控制台时 Python 可能来不及执行 finally，由 Windows 随句柄关闭回收整棵进程树。
    class Limits(ctypes.Structure):
        _fields_ = [
            ("time_limits", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32),
            ("working_set", ctypes.c_size_t * 2), ("active_process_limit", ctypes.c_uint32),
            ("affinity", ctypes.c_size_t), ("priority", ctypes.c_uint32), ("scheduling", ctypes.c_uint32),
            ("io_counters", ctypes.c_uint64 * 6), ("memory_limits", ctypes.c_size_t * 4),
        ]

    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateJobObjectW.restype = ctypes.c_void_p
        self.handle = ctypes.c_void_p(self.kernel.CreateJobObjectW(None, None))
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = self.Limits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def assign(self, process):
        if not self.kernel.AssignProcessToJobObject(self.handle, ctypes.c_void_p(int(process._handle))):
            error = ctypes.WinError(ctypes.get_last_error())
            process.kill()
            raise error

    def close(self):
        self.kernel.CloseHandle(self.handle)


class WindowsERP:
    def __init__(self, config, instance, version):
        self.config = config
        self.instance = instance
        self.version = version
        self.package = config.project_dir / "windows-erp"
        self.directory = config.data_dir / "erp" / instance.target
        self.db_port, self.redis_port, self.api_port = PORTS[instance.target]
        self.processes = {}
        self.job = WindowsJob()

    def close(self):
        self.job.close()
        for process in list(self.processes.values()):
            process.wait()

    def check_running(self):
        for path, process in self.processes.items():
            if process.poll() is not None:
                raise RuntimeError(f"{path.stem} 已退出（{process.returncode}），请查看 {path}。")

    def _launch(self, name, command, *, env=None, stdin=None, wait=False):
        path = self.directory / f"{name}.log"
        with path.open("wb") as output:
            try:
                process = subprocess.Popen(command, cwd=self.directory, stdin=stdin, stdout=output,
                                           stderr=subprocess.STDOUT, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError as error:
                raise RuntimeError(f"无法启动 {command[0]}，请检查文件与运行库。{error}") from error
        self.job.assign(process)
        self.processes[path] = process
        if wait:
            try:
                if process.wait(timeout=180):
                    self.check_running()
            except subprocess.TimeoutExpired as error:
                raise RuntimeError(f"{name} 超时，请查看 {path}。") from error
            del self.processes[path]

    def _wait_port(self, name, host, port):
        deadline = time.monotonic() + 120
        while True:
            self.check_running()
            with socket.socket() as probe:
                probe.settimeout(1)
                if probe.connect_ex((host, port)) == 0:
                    return
            if time.monotonic() >= deadline:
                raise RuntimeError(f"{host}:{port} 启动超时，请查看 {self.directory / name}.log。")
            time.sleep(0.3)

    def _start_mysql(self, keys, log):
        import pymysql

        data = self.directory / "mysql"
        server = [
            self.package / MYSQLD, "--no-defaults", "--console", f"--basedir={self.package / 'mysql'}",
            f"--datadir={data}", "--mysqlx=OFF", "--secure-file-priv=NULL", "--skip-log-bin",
            f"--bind-address={LOCAL}", f"--port={self.db_port}", "--default-time-zone=+08:00",
            "--innodb-buffer-pool-size=32M", "--innodb-log-buffer-size=4M",
            "--innodb-redo-log-capacity=32M", "--innodb-log-writer-threads=OFF",
            "--table-open-cache=256", "--table-open-cache-instances=4", "--key-buffer-size=1M",
        ]
        fresh = not data.exists()
        marker = data / "schema.ready"
        if not fresh and not marker.exists():
            raise RuntimeError(f"MySQL 首次初始化未完成。请关闭平台，将 {data} 移到其他位置后重新配置。")
        if fresh:
            log("首次初始化 MySQL 数据目录。")
            self._launch("mysql-init", [*server, "--initialize-insecure"], wait=True)
        self._launch("mysql", server)
        self._wait_port("mysql", LOCAL, self.db_port)
        if fresh:
            with pymysql.connect(host=LOCAL, port=self.db_port, user="root") as db, db.cursor() as cursor:
                cursor.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s", (keys["ERP_DB_ROOT_PASSWORD"],))
                cursor.execute("CREATE DATABASE jsh_erp CHARACTER SET utf8mb4")
                cursor.execute("CREATE USER 'erp_training'@'127.0.0.1' IDENTIFIED BY %s", (keys["ERP_DB_PASSWORD"],))
                cursor.execute("GRANT ALL ON jsh_erp.* TO 'erp_training'@'127.0.0.1'")
            with (self.config.deployment_dir / SCHEMA).open("rb") as schema:
                self._launch("mysql-schema", [
                    self.package / MYSQL, "--no-defaults", "--protocol=TCP", f"--host={LOCAL}",
                    f"--port={self.db_port}", "--user=erp_training", "--default-character-set=utf8mb4", "jsh_erp",
                ], env={**os.environ, "MYSQL_PWD": keys["ERP_DB_PASSWORD"]}, stdin=schema, wait=True)
            marker.touch()

    def start(self, log):
        instance = self.instance
        reset_host = instance.reset_host or instance.host
        if not all(host.startswith("127.") for host in (instance.host, reset_host)):
            raise ValueError("随包 ERP 只能使用本机回环地址，请使用 127.0.10.1 和 127.0.20.1。")
        for host, port in ((instance.host, instance.port), (reset_host, instance.reset_port),
                           (LOCAL, self.db_port), (LOCAL, self.redis_port), (LOCAL, self.api_port)):
            with socket.socket() as probe:
                try:
                    probe.bind((host, port))
                except OSError as error:
                    raise RuntimeError(f"无法绑定 {host}:{port}，请检查地址和端口占用。{error}") from error

        self.directory.mkdir(parents=True, exist_ok=True)
        deployment = self.config.deployment_dir
        keys = credentials(self.config, create=True)
        self._start_mysql(keys, log)
        self._launch("redis", [self.package / REDIS, "--bind", LOCAL, "--port", str(self.redis_port), "--save", ""])
        self._wait_port("redis", LOCAL, self.redis_port)
        env = {
            **os.environ, "ERP_TRAINING_PERFORMANCE": str(instance.target == "performance").lower(),
            "ERP_TRAINING_VERSION": self.version, "ERP_VERSIONS_DIR": str(self.config.version_dir),
        }
        self._launch("reset", [sys.executable, "-X", "utf8", deployment / "构建/reset.py"], env={
            **env, "ERP_SCHEMA": str(deployment / SCHEMA), "ERP_TRAINING_SEED": str(deployment / SEED),
            "ERP_DB_HOST": LOCAL, "ERP_DB_PORT": str(self.db_port), "ERP_DB_PASSWORD": keys["ERP_DB_PASSWORD"],
            "ERP_REDIS_HOST": LOCAL, "ERP_REDIS_PORT": str(self.redis_port),
            "ERP_RESET_BIND": reset_host, "ERP_RESET_PORT": str(instance.reset_port),
            "ERP_RESET_KEY": reset_key(instance, self.config),
        })
        self._wait_port("reset", reset_host, instance.reset_port)
        log("启动 Java 后端和静态站点。")
        self._launch("java", [
            self.package / JAVA, "-Xms64m", "-Xmx768m", "-XX:+UseSerialGC", "-XX:CICompilerCount=2",
            "-Dfile.encoding=UTF-8", "-Duser.timezone=Asia/Shanghai",
            "-Dlogs.home=.", "-Dspring.redis.password=", "-jar", self.package / "jshERP.jar", f"--server.address={LOCAL}",
            f"--server.port={self.api_port}", "--server.tomcat.basedir=tomcat", "--server.tomcat.min-spare-threads=2",
            # HikariCP 2.7.8 只设 minimumIdle 时会把连接上限也设成该值。
            "--spring.datasource.hikari.minimum-idle=1", "--spring.datasource.hikari.maximum-pool-size=10",
            "--spring.datasource.hikari.idle-timeout=60000", "--logging.level.com.jsh.erp.datasource.mappers=INFO",
            "--file.path=upload", "--file.exportTmp=export",
        ], env={
            **env, "SPRING_DATASOURCE_USERNAME": "erp_training", "SPRING_DATASOURCE_PASSWORD": keys["ERP_DB_PASSWORD"],
            "SPRING_DATASOURCE_URL": f"jdbc:mysql://{LOCAL}:{self.db_port}/jsh_erp?useUnicode=true&characterEncoding=utf8"
                                     "&useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=Asia/Shanghai"
                                     "&allowMultiQueries=true&useCursorFetch=true&defaultFetchSize=500&rewriteBatchedStatements=true",
            "SPRING_REDIS_HOST": LOCAL, "SPRING_REDIS_PORT": str(self.redis_port),
        })
        caddyfile = self.directory / "Caddyfile"
        routes = (deployment / "构建/Caddyfile").read_text(encoding="utf-8")
        caddyfile.write_text(
            "{\n    admin off\n    persist_config off\n    default_bind " + instance.host + "\n}\n" + routes,
            encoding="utf-8",
        )
        self._launch("caddy", [self.package / CADDY, "run", "--config", "Caddyfile"], env={
            **os.environ, "APPDATA": str(self.directory), "ERP_API": f"{LOCAL}:{self.api_port}",
            "ERP_WEB_PORT": str(instance.port),
            "ERP_WEB_ROOT": (self.package / "web").as_posix(),
        })
