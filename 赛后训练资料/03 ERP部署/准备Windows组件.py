"""下载并校验 Windows x64 发行包，生成 .artifacts/windows-erp 下的离线组件。"""

import hashlib
import shutil
import ssl
import sys
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

ARTIFACTS = Path(__file__).resolve().parents[2] / ".artifacts"
CACHE = ARTIFACTS / "windows-erp-downloads"
OUTPUT = ARTIFACTS / "windows-erp"

# MySQL 的 SHA-256 取自通过 Oracle .asc 签名验证的 ZIP，其余三个来自 GitHub Release。
ARCHIVES = {
    "mysql": (
        "https://cdn.mysql.com/Downloads/MySQL-8.0/mysql-8.0.46-winx64.zip",
        "28e9eda019d88eff4478d811ea2110b83f02a3966be157fe91cc55def3ab0d4d",
    ),
    "redis": (
        "https://github.com/redis-windows/redis-windows/releases/download/6.2.24/"
        "Redis-6.2.24-Windows-x64-cygwin.zip",
        "91e2fce98de2fb5358113c846857aa0623543bb2a46bc323ab91a70e540b50ee",
    ),
    "jre": (
        "https://github.com/adoptium/temurin8-binaries/releases/download/jdk8u514-b01/"
        "OpenJDK8U-jre_x64_windows_hotspot_8u514b01.zip",
        "24c1162da5716dc261a57544a9a97ab302f5b3bd425ebea68769a39a29af3efe",
    ),
    "caddy": (
        "https://github.com/caddyserver/caddy/releases/download/v2.11.9/caddy_2.11.9_windows_amd64.zip",
        "ad93112d335ee687100c4c9f11bced16ca590377976b7fe7883882b9e797e472",
    ),
}

RAW = "https://raw.githubusercontent.com/"
LICENSES = {
    "mysql/VC-LICENSE.docx": (
        "https://visualstudio.microsoft.com/wp-content/uploads/2026/07/"
        "Visual-C-Runtime-2015-2022-License-1-2-1.docx",
        "f1e3d56ceb2ad68aae0711b910375009e651ac5530fa0760f0dea6e81e54fae1",
    ),
    "redis/COPYING": (
        RAW + "redis/redis/6.2.24/COPYING",
        "97f0a15b7bbae580d2609dad2e11f1956ae167be296ab60f4691ab9c30ee9828",
    ),
    "redis/COPYING.hiredis": (
        RAW + "redis/redis/6.2.24/deps/hiredis/COPYING",
        "dca05ce8fc87a8261783b4aed0deef8becc9350b6aa770bc714d0c1833b896eb",
    ),
    "redis/COPYRIGHT.lua": (
        RAW + "redis/redis/6.2.24/deps/lua/COPYRIGHT",
        "ee5e3e82af1e1b543c4f216e399d7c8cfee797711913f349e385101c4ae60a79",
    ),
    "redis/LICENSE.windows": (
        RAW + "redis-windows/redis-windows/6.2.24/LICENSE",
        "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
    ),
    "redis/CYGWIN_LICENSE": (
        RAW + "cygwin/cygwin/cygwin-3.6.10/winsup/CYGWIN_LICENSE",
        "794433752103cf4bbb4a84a1bdb8fbc150abb1762704bb35fecc9f7f820be984",
    ),
    "redis/COPYING.LIB": (
        RAW + "cygwin/cygwin/cygwin-3.6.10/winsup/COPYING.LIB",
        "da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768",
    ),
    "redis/COPYING.GPL3": (
        RAW + "cygwin/cygwin/cygwin-3.6.10/winsup/COPYING",
        "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
    ),
    "redis/COPYING.NEWLIB": (
        RAW + "cygwin/cygwin/cygwin-3.6.10/COPYING.NEWLIB",
        "fcfb5ec69b6ab52676dcc4dab7cf4338c8000ef97812dadd35b8592a640a8419",
    ),
    "redis/LICENSE.openssl": (
        RAW + "openssl/openssl/openssl-3.5.7/LICENSE.txt",
        "7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a",
    ),
    "redis/LICENSE.zlib": (
        RAW + "madler/zlib/v1.3.2/LICENSE",
        "e32ff4e00d9d94930537635291da39e7e612703334bf6fde8c7f1686fe8a45a2",
    ),
}

MYSQL_FILES = {
    "LICENSE", "README", "bin/mysql.exe", "bin/mysqld.exe", "bin/jemalloc.dll",
    "bin/libcrypto-3-x64.dll", "bin/libssl-3-x64.dll", "bin/libprotobuf-lite.dll",
    "bin/abseil_dll.dll",
}
REDIS_FILES = {"redis-server.exe", "cygwin1.dll", "cygssl-3.dll", "cygcrypto-3.dll", "cygz.dll"}
VC_RUNTIME = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")


def download(path, url, expected):
    if not path.exists():
        print(f"下载 {url}", flush=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        context = ssl.create_default_context()
        if sys.platform == "darwin":
            context.load_verify_locations("/etc/ssl/cert.pem")
        with urlopen(url, context=context) as response, path.open("wb") as target:
            shutil.copyfileobj(response, target)
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"{path} 的 SHA-256 校验失败，请删除后重新下载")
    return path


def unpack(component, archive):
    target = OUTPUT / component
    if target.exists():
        shutil.rmtree(target)
    with ZipFile(archive) as package:
        for entry in package.infolist():
            if entry.is_dir():
                continue
            name = entry.filename if component == "caddy" else entry.filename.split("/", 1)[1]
            if component == "mysql" and name not in MYSQL_FILES and not name.startswith("share/"):
                continue
            if component == "redis" and name not in REDIS_FILES:
                continue
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with package.open(entry) as source, path.open("wb") as dest:
                shutil.copyfileobj(source, dest)


def main():
    archives = {
        name: download(CACHE / url.rsplit("/", 1)[1], url, sha256)
        for name, (url, sha256) in ARCHIVES.items()
    }
    for name, (url, sha256) in LICENSES.items():
        download(CACHE / name, url, sha256)

    for name, archive in archives.items():
        unpack(name, archive)
    for name in LICENSES:
        shutil.copyfile(CACHE / name, OUTPUT / name)
    for dll in VC_RUNTIME:
        shutil.copyfile(OUTPUT / "jre/bin" / dll, OUTPUT / "mysql/bin" / dll)

    sources = [
        f"{name}  SHA-256 {sha256}  {url}"
        for name, (url, sha256) in (ARCHIVES | LICENSES).items()
    ]
    sources.extend([
        "",
        "mysql/bin: Microsoft VC++ 14.40.33810 from jre/bin (" + ", ".join(VC_RUNTIME) + ")",
        "MySQL signature: " + ARCHIVES["mysql"][0] + ".asc",
        "MySQL signing key: BCA4 3417 C3B4 85DD 128E C6D4 B7B3 B788 A8D3 785C",
        "MySQL source: https://cdn.mysql.com/Downloads/MySQL-8.0/mysql-8.0.46.tar.gz",
        "Redis source: https://github.com/redis/redis/tree/6.2.24",
        "Cygwin source: https://github.com/cygwin/cygwin/tree/cygwin-3.6.10",
        "Temurin source: https://github.com/adoptium/temurin8-binaries/releases/download/"
        "jdk8u514-b01/OpenJDK8U-jdk-sources_8u514b01.tar.gz",
    ])
    (OUTPUT / "SOURCES.txt").write_text("\n".join(sources) + "\n", encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
