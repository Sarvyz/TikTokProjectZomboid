r"""Arranca el backend HTTP local de TikTok Zomboid Controller (para la interfaz C# WPF).

Uso (desde la carpeta TikTokZomboid):
    py -3.11 run_api.py                         # escucha en 127.0.0.1:8765
    py -3.11 run_api.py --host 0.0.0.0          # permite conectarse desde otra PC en tu red local (LAN)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.controller import AppController  # noqa: E402
from app.local_api import create_http_server  # noqa: E402
from app.log_setup import setup_logging  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Backend local HTTP+JSON para TikTok Zomboid Controller")
    ap.add_argument("--host", default="127.0.0.1", help="Direccion de escucha (usa 0.0.0.0 para LAN)")
    ap.add_argument("--port", type=int, default=8765, help="Puerto TCP (defecto: 8765)")
    ap.add_argument("--config-dir", help="Carpeta de configuracion (defecto: config)")
    ap.add_argument("--lua-dir", help="Carpeta Zomboid\\Lua")
    args = ap.parse_args()

    setup_logging()
    controller = AppController(config_dir=args.config_dir, lua_dir=args.lua_dir)
    controller.manager.start()
    httpd = create_http_server(controller, host=args.host, port=args.port)
    print(f"TikTok Zomboid Controller API activa en http://{args.host}:{args.port}", flush=True)
    print("Pulsa Ctrl+C para detener limpiamente.", flush=True)
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nCerrando backend...", flush=True)
    finally:
        httpd.server_close()
        controller.shutdown_sync()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
