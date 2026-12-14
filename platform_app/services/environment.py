import http.client
import logging
import os
import random
import subprocess
import sys
from dataclasses import asdict, replace
from threading import Thread
from uuid import uuid4

from platform_app.config import ERPInstance

from . import ApiError
from .runner import ERP_NAMES

ACTIVE_STATES = {"running", "paused"}
PERFORMANCE_NOTICE = "性能测试机仅用于性能测试，请勿在性能测试机开展功能/接口修改操作。"
RESET_INSTRUCTIONS = [
    "暂停故障实例上的测试，打开该实例的重置地址。",
    "选择本轮 ERP 版本，输入部署目录 .训练密钥.env 中的 ERP_RESET_KEY，勾选确认并恢复。",
    "恢复完成后打开清单中的恢复后访问地址，重新登录 ERP。",
]
ACCOUNTS = (
    ("trainingadmin", "系统管理员", "系统管理"),
    ("purchaselead", "采购主管", "采购部"),
    ("purchase01", "采购专员", "采购部"),
    ("purchase02", "采购专员", "采购部"),
    ("saleslead", "销售主管", "销售部"),
    ("sales01", "销售专员", "销售部"),
    ("sales02", "销售专员", "销售部"),
    ("stocklead", "仓库主管", "仓库部"),
    ("stock01", "仓库专员", "仓库部"),
    ("finlead", "财务主管", "财务部"),
    ("fin01", "财务专员", "财务部"),
)


def _instance_details(instance):
    purpose = {
        "function": "功能测试、自动化测试和接口测试",
        "performance": "性能测试",
    }
    return {
        "name": ERP_NAMES[instance.target], "purpose": purpose[instance.target],
        "ip": instance.host, "port": instance.port, "access_url": instance.access_url,
        "reset_ip": instance.reset_host or instance.host, "reset_port": instance.reset_port,
        "reset_url": instance.reset_url, "recovery_url": instance.access_url,
    }


class Environment:
    def __init__(self, config, storage, runner):
        self.config = config
        self.storage = storage
        self.runner = runner
        self.running = False
        self.resetting = False
        self.checks = []
        self.record = storage.environment() or {
            "round_id": None, "version_id": None, "instances": [asdict(item) for item in config.instances],
            "prepared": False, "setup_logs": [], "last_error": None,
        }

    @property
    def instances(self):
        return tuple(ERPInstance(**item) for item in self.record["instances"])

    def manifest(self, instances):
        return {
            "instances": {instance.target: _instance_details(instance) for instance in instances},
            "performance_only_notice": PERFORMANCE_NOTICE,
            "accounts": [
                {"username": username, "role": role, "department": department, "password": self.config.training_password}
                for username, role, department in ACCOUNTS
            ],
            "reset_instructions": RESET_INSTRUCTIONS,
        }

    def _erp_checks(self, instances, version=None):
        return [item for instance in instances for item in self.runner.check_erp(instance, version)]

    def _ready(self):
        return (
            self.record["prepared"] and not self.running and not self.resetting
            and self.storage.round(self.record["round_id"]) is None
            and self.storage.materials_dir.is_dir() and self.storage.submission_dir.is_dir()
            and bool(self.checks) and all(item["ok"] for item in self.checks)
        )

    def _snapshot(self):
        version = self.config.versions[self.record["version_id"]] if self.record["prepared"] else None
        return {
            "checks": self.checks,
            "prepared_version": {key: version[key] for key in ("version_id", "version_name")} if version else None,
            "materials_dir": str(self.storage.materials_dir) if version else None,
            "submission_dir": str(self.storage.submission_dir) if version else None,
            "setup_running": self.running,
            "setup_logs": self.record["setup_logs"].copy(),
            "last_error": self.record["last_error"],
            "ready_to_start": self._ready(),
        }

    def status(self):
        with self.storage.lock:
            if self.running or self.resetting:
                return self._snapshot()
            record, instances = self.record, self.instances
        checks = self.runner.check_tools() + self._erp_checks(
            instances, record["version_id"] if record["prepared"] else None,
        )
        with self.storage.lock:
            if record is self.record and not (self.running or self.resetting):
                self.checks = checks
            return self._snapshot()

    def setup(self, offline, skip_tool_install, hosts):
        with self.storage.lock:
            current = self.storage.latest_round()
            if self.running or self.resetting or (current and current["state"] in ACTIVE_STATES):
                raise ApiError(409, "请在考试和 ERP 恢复结束后配置环境。")
            previous = self.record["version_id"]
            candidates = [version for version in self.config.versions if version != previous]
            version = random.choice(candidates or list(self.config.versions))
            instances = tuple(
                replace(instance, host=hosts.get(instance.target, instance.host))
                for instance in self.config.instances
            )
            self.record = {
                "round_id": uuid4().hex, "version_id": version, "instances": [asdict(item) for item in instances],
                "prepared": False, "setup_logs": [f"本轮抽中 ERP {version}。"], "last_error": None,
            }
            self.storage.save_environment(self.record)
            self.running = True
            self.checks = []
            Thread(target=self._setup, args=(offline, skip_tool_install, instances, version),
                   name="environment-setup", daemon=True).start()
            return self._snapshot()

    def _log(self, message):
        with self.storage.lock:
            self.record["setup_logs"].append(message)

    def resume(self):
        if not self.runner.native or not self.record["prepared"]:
            return
        current = self.storage.round(self.record["round_id"])
        if current and current["state"] == "submitted":
            return
        self.running = True
        Thread(target=self._setup, args=(True, True, self.instances, self.record["version_id"]),
               kwargs={"resume": True}, name="erp-resume", daemon=True).start()

    def _setup(self, offline, skip_tool_install, instances, version, resume=False):
        error = None
        try:
            if resume:
                self._log(f"重新启动本轮 ERP {version}。")
            else:
                self._log("配置并检查训练工具。")
                self.runner.configure_tools(offline, skip_tool_install, self._log)
            tools = self.runner.check_tools()
            with self.storage.lock:
                self.checks = tools
            for instance in instances:
                self.runner.ensure_started(instance, version, offline, self._log)
                if not resume:
                    self._log(f"恢复{ERP_NAMES[instance.target]}至 {version}。")
                    self._log(self.runner.reset(instance, version))
            checks = tools + self._erp_checks(instances, version)
            with self.storage.lock:
                self.checks = checks
            failed = [item["name"] for item in checks if not item["ok"]]
            if failed:
                raise RuntimeError("环境检测未通过：" + "、".join(failed))
            if not resume:
                self._log("刷新原始素材并创建空提交目录。")
                self.storage.refresh_workspace(self.config.version_materials(version), self.config.submission_templates)
            self._log("环境已就绪。")
        except Exception as exc:
            logging.exception("环境配置失败")
            error = str(exc)
            self._log(error)
        finally:
            with self.storage.lock:
                self.running = False
                self.record.update(prepared=resume or error is None, last_error=error)
                self.storage.save_environment(self.record)

    def reset_erp(self, target):
        with self.storage.lock:
            if self.running or self.resetting:
                raise ApiError(409, "环境正在配置或恢复。")
            version = self.record["version_id"]
            if version is None:
                raise ApiError(409, "请先配置环境，抽取本轮 ERP 版本。")
            instances = tuple(item for item in self.instances if target in (item.target, "both"))
            self.resetting = True

        results = {}
        try:
            for instance in instances:
                try:
                    message = self.runner.reset(instance, version)
                    checks = self.runner.check_erp(instance, version)
                    ok = all(item["ok"] for item in checks)
                    if not ok:
                        message = "，".join(item["detail"] for item in checks if not item["ok"])
                except (OSError, ValueError, KeyError, RuntimeError, http.client.HTTPException) as error:
                    ok, message = False, str(error)
                results[instance.target] = {**_instance_details(instance), "ok": ok, "message": message}
        finally:
            with self.storage.lock:
                self.resetting = False
        return {
            "ok": all(result["ok"] for result in results.values()), "erp_version": version,
            "instances": results, "manual_reset_instructions": RESET_INSTRUCTIONS,
        }

    def open_path(self, target):
        path = self.storage.materials_dir if target == "materials" else self.storage.submission_dir
        if not path.is_dir():
            raise ApiError(409, "请先配置本轮目录。")
        if self.config.open_paths:
            command = "explorer.exe" if os.name == "nt" else "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([command, str(path)])
        return {"ok": True, "path": str(path)}
