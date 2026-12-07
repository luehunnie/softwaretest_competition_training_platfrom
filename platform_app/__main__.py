import argparse
import logging
import webbrowser
from pathlib import Path

from .config import Config, PROJECT_DIR
from .server import PlatformServer


def main():
    parser = argparse.ArgumentParser(description="启动软件测试竞赛训练平台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--data-dir", type=Path, default=PROJECT_DIR / "runtime")
    parser.add_argument("--open-browser", action="store_true")
    parser.add_argument("--no-open-path", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        config = Config(data_dir=args.data_dir, host=args.host, port=args.port, open_paths=not args.no_open_path)
        server = PlatformServer(config)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    with server:
        print(f"训练平台 {server.url}/", flush=True)
        if args.open_browser:
            webbrowser.open(server.url + "/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
