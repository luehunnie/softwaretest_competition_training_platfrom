import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen


def find_chrome():
    env_bin = os.getenv("CHROME_BIN")
    if env_bin and Path(env_bin).is_file():
        return env_bin
    if sys.platform == "darwin":
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    elif os.name == "nt":
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        candidates = [
            str(program_files / "Google/Chrome/Application/chrome.exe"),
            str(local / "Google/Chrome/Application/chrome.exe"),
        ]
    else:
        candidates = [
            shutil.which("google-chrome"),
            shutil.which("google-chrome-stable"),
            shutil.which("chromium"),
            shutil.which("chromium-browser"),
        ]
    return next((path for path in candidates if path and Path(path).is_file()), None)


class _WebSocketClient:
    """Minimal RFC 6455 client for local Chrome DevTools Protocol."""

    def __init__(self, ws_url, timeout=15.0):
        parsed = urlsplit(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(handshake.encode("ascii"))
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake closed unexpectedly")
            response += chunk
        header_end = response.index(b"\r\n\r\n") + 4
        headers = response[:header_end].decode("ascii", errors="replace")
        if "101" not in headers.splitlines()[0]:
            raise RuntimeError(f"WebSocket handshake failed: {headers.splitlines()[0]}")
        expected_accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        if expected_accept not in headers:
            raise RuntimeError("WebSocket Sec-WebSocket-Accept mismatch")
        self._buf = bytearray(response[header_end:])

    def _read_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise RuntimeError("WebSocket closed while reading")
            self._buf.extend(chunk)
        data = bytes(self._buf[:n])
        del self._buf[:n]
        return data

    def send_text(self, text):
        payload = text.encode("utf-8")
        self._send_frame(0x1, payload)

    def _send_frame(self, opcode, payload):
        mask = os.urandom(4)
        header = bytearray([0x80 | opcode])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def recv_text(self, timeout=None):
        old_timeout = self.sock.gettimeout()
        if timeout is not None:
            self.sock.settimeout(timeout)
        try:
            chunks = []
            while True:
                head = self._read_exact(2)
                fin = bool(head[0] & 0x80)
                opcode = head[0] & 0x0F
                masked = bool(head[1] & 0x80)
                length = head[1] & 0x7F
                if length == 126:
                    length = struct.unpack("!H", self._read_exact(2))[0]
                elif length == 127:
                    length = struct.unpack("!Q", self._read_exact(8))[0]
                mask_key = self._read_exact(4) if masked else None
                payload = self._read_exact(length)
                if mask_key:
                    payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
                if opcode == 0x9:  # Ping
                    self._send_frame(0xA, payload)
                    continue
                if opcode == 0xA:  # Pong
                    continue
                if opcode == 0x8:  # Close
                    raise RuntimeError("WebSocket closed by browser")
                chunks.append(payload)
                if fin:
                    return b"".join(chunks).decode("utf-8")
        finally:
            self.sock.settimeout(old_timeout)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class ChromeSession:
    """Headless Chrome driver via CDP with zero external Python dependencies."""

    def __init__(self, width=1440, height=900):
        self.chrome_bin = find_chrome()
        if not self.chrome_bin:
            raise RuntimeError("未找到本机 Chrome / Edge 浏览器")
        self._profile_dir = tempfile.TemporaryDirectory(prefix="sttp-chrome-")
        self._cmd_id = 0
        self.console_errors = []
        self.exceptions = []
        self.network_requests = []
        self.network_responses = []
        self.network_failures = []
        self._proc = subprocess.Popen(
            [
                self.chrome_bin,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--disable-background-networking",
                "--disable-sync",
                "--metrics-recording-only",
                "--disable-default-apps",
                "--mute-audio",
                "--remote-debugging-port=0",
                f"--user-data-dir={self._profile_dir.name}",
                f"--window-size={width},{height}",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        port_file = Path(self._profile_dir.name) / "DevToolsActivePort"
        deadline = time.monotonic() + 15.0
        while not port_file.is_file():
            if self._proc.poll() is not None:
                raise RuntimeError(f"Headless Chrome 提前退出（code={self._proc.returncode}）")
            if time.monotonic() > deadline:
                raise TimeoutError("等待 Chrome DevToolsActivePort 超时")
            time.sleep(0.05)
        port = int(port_file.read_text(encoding="utf-8").splitlines()[0].strip())

        ws_url = None
        while time.monotonic() < deadline:
            try:
                with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                page = next((t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.05)
        if not ws_url:
            raise RuntimeError("未能获取 Chrome Page WebSocket 地址")

        self.ws = _WebSocketClient(ws_url)
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("Network.enable")
        self.send("Log.enable")
        self.set_viewport(width, height)

    def _record_event(self, msg):
        method = msg.get("method")
        params = msg.get("params", {})
        if method == "Runtime.consoleAPICalled" and params.get("type") == "error":
            parts = [arg.get("value") or arg.get("description") or "" for arg in params.get("args", [])]
            self.console_errors.append(" ".join(str(p) for p in parts))
        elif method == "Log.entryAdded":
            entry = params.get("entry", {})
            if entry.get("level") == "error":
                self.console_errors.append(f"{entry.get('text', '')} ({entry.get('url', '')})")
        elif method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails", {})
            text = details.get("text", "")
            exc = details.get("exception", {}).get("description", "")
            self.exceptions.append(f"{text}: {exc}".strip(": "))
        elif method == "Network.requestWillBeSent":
            req = params.get("request", {})
            self.network_requests.append({"url": req.get("url", ""), "method": req.get("method", "")})
        elif method == "Network.responseReceived":
            res = params.get("response", {})
            self.network_responses.append({"url": res.get("url", ""), "status": res.get("status", 0)})
        elif method == "Network.loadingFailed":
            if not params.get("canceled"):
                self.network_failures.append(params)

    def send(self, method, params=None):
        self._cmd_id += 1
        target_id = self._cmd_id
        self.ws.send_text(json.dumps({"id": target_id, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv_text())
            if msg.get("id") == target_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} 失败：{msg['error']}")
                return msg.get("result", {})
            self._record_event(msg)

    def drain_events(self, duration=0.05):
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            try:
                raw = self.ws.recv_text(timeout=0.02)
            except TimeoutError:
                break
            except socket.timeout:
                break
            self._record_event(json.loads(raw))

    def reset_logs(self):
        self.drain_events(0.05)
        self.console_errors.clear()
        self.exceptions.clear()
        self.network_requests.clear()
        self.network_responses.clear()
        self.network_failures.clear()

    def set_viewport(self, width, height, scale=1):
        self.send("Emulation.setDeviceMetricsOverride", {
            "width": width,
            "height": height,
            "deviceScaleFactor": scale,
            "mobile": False,
        })

    def goto(self, url, wait_ready=True):
        self.send("Page.navigate", {"url": url})
        if wait_ready:
            self.wait_for("document.readyState === 'complete'", timeout=10.0)
            self.drain_events(0.1)

    def reload(self):
        self.send("Page.reload", {"ignoreCache": True})
        self.wait_for("document.readyState === 'complete'", timeout=10.0)
        self.drain_events(0.1)

    def eval(self, expression):
        res = self.send("Runtime.evaluate", {
            "expression": expression,
            "awaitPromise": True,
            "returnByValue": True,
        })
        if "exceptionDetails" in res:
            raise RuntimeError(f"页面 JS 异常：{res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def wait_for(self, expression, timeout=10.0, interval=0.08):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            self.drain_events(0.01)
            last = self.eval(expression)
            if last:
                return last
            time.sleep(interval)
        raise TimeoutError(f"等待条件超时：{expression}（最后结果：{last!r}）")

    def click(self, selector):
        ok = self.eval(f"""(() => {{
            const el = document.querySelector({json.dumps(selector)});
            if (!el) return "missing";
            el.scrollIntoView({{ block: "center" }});
            if (el.disabled) return "disabled";
            el.click();
            return "ok";
        }})()""")
        if ok != "ok":
            raise AssertionError(f"无法点击 {selector}：{ok}")

    def screenshot(self, path, full_page=False):
        params = {"format": "png", "captureBeyondViewport": bool(full_page)}
        if full_page:
            metrics = self.send("Page.getLayoutMetrics")
            size = metrics.get("cssContentSize") or metrics.get("contentSize")
            params["clip"] = {
                "x": 0, "y": 0,
                "width": size["width"], "height": size["height"],
                "scale": 1,
            }
        data = self.send("Page.captureScreenshot", params)["data"]
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(base64.b64decode(data))

    def assert_clean(self, allowed_origin):
        self.drain_events(0.1)
        assert not self.exceptions, f"页面未捕获 JS 异常：{self.exceptions}"
        assert not self.console_errors, f"页面控制台错误：{self.console_errors}"
        assert not self.network_failures, f"网络加载失败：{self.network_failures}"
        bad_status = [r for r in self.network_responses if r["status"] >= 400]
        assert not bad_status, f"出现 HTTP 错误响应：{bad_status}"
        external = [
            r for r in self.network_requests
            if not (r["url"].startswith(allowed_origin) or r["url"].startswith("data:") or r["url"].startswith("about:"))
        ]
        assert not external, f"检测到非本地外网请求：{external}"

    def close(self):
        try:
            self.ws.close()
        finally:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._profile_dir.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
