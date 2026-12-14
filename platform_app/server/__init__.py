import json
import logging
import shutil
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

from platform_app.config import EXAM_DURATION, http_authority, local_ip
from platform_app.services import ApiError
from platform_app.services.environment import Environment
from platform_app.services.review import Review, mime_type, safe_file
from platform_app.services.runner import LocalRunner
from platform_app.services.session import Sessions
from platform_app.storage import Storage

STATUS_PAGE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<title>软件测试竞赛训练平台</title>
<h1>软件测试竞赛训练平台</h1>
<p>本地服务已启动。</p>
<p><a href="/api/health">服务健康</a> · <a href="/api/environment/status">环境检测</a></p>
</html>""".encode()


def _field(body, name, value_type, default=None):
    value = body.get(name, default)
    if type(value) is not value_type:
        raise ApiError(400, f"字段 {name} 的格式不正确。")
    return value


def _choice(body, name, choices, default=None):
    value = _field(body, name, str, default)
    if value not in choices:
        raise ApiError(400, f"字段 {name} 必须是 {' / '.join(choices)}。")
    return value


class Handler(BaseHTTPRequestHandler):
    def _headers(self, status, kind, size):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")

    def _send(self, status, kind, body):
        self._headers(status, kind, len(body))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, body):
        self._send(status, "application/json; charset=utf-8", json.dumps(body, ensure_ascii=False).encode())

    def _file(self, path, kind, archived=False):
        with path.open("rb") as stream:
            self._headers(200, kind, path.stat().st_size)
            if archived:
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
                if not kind.startswith("image/") or kind == "image/svg+xml":
                    self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(path.name, safe='')}")
            self.end_headers()
            shutil.copyfileobj(stream, self.wfile)

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= 65536:
                raise ValueError
            if length == 0:
                return {}
            if self.headers.get_content_type() != "application/json":
                raise ApiError(415, "请使用 application/json 提交请求。")
            fields = json.loads(self.rfile.read(length))
            if not isinstance(fields, dict):
                raise ValueError
            return fields
        except ValueError as exc:
            raise ApiError(400, "请求应为有效的 JSON 对象。") from exc

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def _dispatch(self):
        try:
            authority = self.headers.get("Host", "").lower()
            origin = self.headers.get("Origin")
            if authority not in self.server.authorities or (origin and origin.lower() != f"http://{authority}"):
                raise ApiError(403, "请从本地训练平台访问。")
            url = urlsplit(self.path)
            path = unquote(url.path)
            if self.command == "GET":
                if path == "/api" or path.startswith("/api/"):
                    self._api_get(path, parse_qs(url.query))
                else:
                    self._static(path)
            else:
                self._api_post(path, self._body())
        except ApiError as exc:
            self._json(exc.status, {"ok": False, "error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            logging.exception("本地 API 请求失败")
            self._json(500, {"ok": False, "error": "平台处理请求失败，请查看服务日志。"})

    def _static(self, path):
        project = self.server.config.project_dir
        brand = "/assets/brand/"
        if path.startswith(brand):
            file = safe_file(project / "assets" / "brand", path.removeprefix(brand))
        else:
            web = project / "platform_app" / "web"
            if path == "/" and not (web / "index.html").is_file():
                self._send(200, "text/html; charset=utf-8", STATUS_PAGE)
                return
            file = safe_file(web, path.removeprefix("/") or "index.html")
        self._file(file, mime_type(file))

    def _api_get(self, path, query):
        review = self.server.review
        if path == "/api/health":
            self._json(200, {"ok": True})
        elif path == "/api/environment/status":
            self._json(200, self.server.environment.status())
        elif path == "/api/session/current":
            self._json(200, self.server.sessions.current(include_files=query.get("files") != ["0"]))
        elif path == "/api/rounds":
            self._json(200, review.history())
        elif path.startswith("/api/rounds/"):
            parts = path.split("/")[3:]
            if len(parts) == 1:
                self._json(200, review.detail(parts[0]))
            elif len(parts) == 2 and parts[1] in ("submission-file", "reference-file"):
                relative = query.get("path", [""])[0]
                if query.get("raw") == ["1"]:
                    file = review.file(*parts, relative)
                    self._file(file, mime_type(file), archived=True)
                else:
                    self._json(200, review.file_preview(*parts, relative))
            elif len(parts) == 2 and parts[1] == "compare":
                self._json(200, review.compare(
                    parts[0], query.get("submission_path", [""])[0], query.get("reference_path", [None])[0],
                ))
            else:
                raise ApiError(404, "找不到 API 路径。")
        else:
            raise ApiError(404, "找不到 API 路径。")

    def _api_post(self, path, body):
        environment, sessions = self.server.environment, self.server.sessions
        if path == "/api/environment/setup":
            hosts = {}
            for target in ("function", "performance"):
                name = f"{target}_host"
                if name in body:
                    try:
                        hosts[target] = local_ip(_field(body, name, str))
                    except ValueError as exc:
                        raise ApiError(400, f"字段 {name} 必须是训练网内的 IP 地址。") from exc
            offline = _field(body, "offline", bool, False)
            skip = _field(body, "skip_tool_install", bool, False)
            self._json(202, environment.setup(offline, skip, hosts))
        elif path == "/api/environment/reset-erp":
            self._json(200, environment.reset_erp(_choice(body, "target", ("function", "performance", "both"))))
        elif path == "/api/session/start":
            duration = _field(body, "duration_seconds", int, EXAM_DURATION)
            if not 0 < duration <= EXAM_DURATION:
                raise ApiError(400, f"考试时长必须在 1 到 {EXAM_DURATION} 秒之间。")
            self._json(200, sessions.start(duration))
        elif path in ("/api/session/pause", "/api/session/resume"):
            self._json(200, sessions.change_timer("paused" if path.endswith("/pause") else "running"))
        elif path == "/api/session/submit":
            if not _field(body, "confirmed", bool, False):
                raise ApiError(400, "请确认交卷。")
            self._json(200, sessions.submit(include_files=_field(body, "include_files", bool, True)))
        elif path == "/api/system/open-path":
            self._json(200, environment.open_path(_choice(body, "target", ("materials", "submission"))))
        elif path.startswith("/api/rounds/"):
            self._round_action(path.split("/")[3:], body)
        else:
            raise ApiError(404, "找不到 API 路径。")

    def _round_action(self, parts, body):
        review = self.server.review
        if len(parts) == 2 and parts[1] == "rerun":
            relative = _field(body, "path", str)
            kind = _choice(body, "kind", ("auto", "python", "junit"), "auto")
            self._json(200, review.rerun(parts[0], relative, kind))
        elif len(parts) == 4 and parts[1] == "extra-defects" and parts[3] == "verify":
            verified = _field(body, "verified", bool)
            note = _field(body, "note", str, "")
            self._json(200, review.verify(parts[0], parts[2], verified, note))
        else:
            raise ApiError(404, "找不到 API 路径。")


class PlatformServer(ThreadingHTTPServer):
    def __init__(self, config, runner=None, clock=time.time):
        self.config = config
        if ":" in config.host:
            self.address_family = socket.AF_INET6
        storage = Storage(config.data_dir)
        self.environment = Environment(config, storage, runner if runner is not None else LocalRunner(config))
        self.review = Review(config, storage)
        self.sessions = None
        super().__init__((config.host, config.port), Handler)
        self.authorities = {http_authority(host, self.server_port) for host in (config.host, "localhost")}
        if self.server_port == 80:
            self.authorities.update(authority.removesuffix(":80") for authority in tuple(self.authorities))
        self.sessions = Sessions(config, storage, self.environment, clock)
        self.environment.resume()

    @property
    def url(self):
        return f"http://{http_authority(self.config.host, self.server_port)}"

    def server_close(self):
        if self.sessions:
            self.sessions.close()
        self.environment.runner.close()
        super().server_close()
