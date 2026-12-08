import json
import os
import re
from dataclasses import dataclass, field
from functools import cached_property
from ipaddress import ip_address
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
EXAM_DURATION = 4 * 60 * 60


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def local_ip(host):
    address = ip_address("127.0.0.1" if host.lower() == "localhost" else host)
    if not address.is_private or address.is_unspecified or address.is_multicast:
        raise ValueError("请输入训练网内的 IP 地址。")
    return str(address)


def http_authority(host, port):
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


@dataclass(frozen=True)
class ERPInstance:
    target: str
    host: str
    port: int
    reset_port: int
    reset_host: str | None = None

    @property
    def access_url(self):
        return f"http://{http_authority(self.host, self.port)}/"

    @property
    def reset_url(self):
        return f"http://{http_authority(self.reset_host or self.host, self.reset_port)}/"


def configured_instances():
    instances = []
    for target, default_host in (("function", "127.0.10.1"), ("performance", "127.0.20.1")):
        prefix = f"ERP_{target.upper()}_"
        reset_host = os.getenv(prefix + "RESET_HOST")
        instances.append(ERPInstance(
            target=target,
            host=local_ip(os.getenv(prefix + "HOST") or os.getenv(prefix + "BIND") or default_host),
            port=int(os.getenv(prefix + "WEB_PORT", 13000)),
            reset_port=int(os.getenv(prefix + "RESET_PORT", 8080)),
            reset_host=local_ip(reset_host) if reset_host else None,
        ))
    return tuple(instances)


@dataclass
class Config:
    data_dir: Path = PROJECT_DIR / "runtime"
    host: str = "127.0.0.1"
    port: int = 18080
    project_dir: Path = PROJECT_DIR
    instances: tuple[ERPInstance, ...] = field(default_factory=configured_instances)
    open_paths: bool = True

    def __post_init__(self):
        self.data_dir = self.data_dir.resolve()
        self.host = local_ip(self.host)
        if not ip_address(self.host).is_loopback:
            raise ValueError("平台服务必须监听本机回环地址。")

    @property
    def deployment_dir(self):
        return self.project_dir / "赛后训练资料" / "03 ERP部署"

    @property
    def version_dir(self):
        return self.project_dir / "erp_versions"

    @cached_property
    def versions(self):
        return {
            version["version_id"]: version
            for version in read_json(self.version_dir / "catalog.json")["versions"]
        }

    def version_materials(self, version_id):
        return self.version_dir / self.versions[version_id]["materials"]

    @property
    def submission_templates(self):
        return self.project_dir / "赛后训练资料" / "01 选手材料" / "提交模板"

    @cached_property
    def training_password(self):
        deployment = (self.deployment_dir / "部署说明.txt").read_text(encoding="utf-8-sig")
        return re.search(r"训练初始密码\s+([^。\s]+)", deployment)[1]

    @property
    def windows_setup(self):
        return self.project_dir / "赛后训练资料" / "02 Windows环境" / "setup.ps1"

    @property
    def tools_dir(self):
        return Path(os.environ.get("LOCALAPPDATA", self.data_dir)) / "ERP-Test-Training"

    @property
    def junit_dir(self):
        return Path(os.environ.get("ERP_JUNIT_DIR", self.tools_dir / "junit")).resolve()
