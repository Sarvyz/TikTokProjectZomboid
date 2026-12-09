r"""Herramienta CLI para gestionar el servidor dedicado de Project Zomboid.

Uso (desde la carpeta TikTokZomboid):
    py -3.11 tools\server_cli.py status              # comprueba latido del mod y puerto RCON
    py -3.11 tools\server_cli.py start               # arranca el servidor (Ctrl+C guarda y apaga limpio)
    py -3.11 tools\server_cli.py start --heap 3g     # arranca con heap personalizado
    py -3.11 tools\server_cli.py rcon "players"      # envia un comando por RCON (requiere RCONPassword)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config_store import ConfigError, ConfigStore  # noqa: E402
from app.log_setup import setup_logging  # noqa: E402
from app.zomboid_bridge import ZomboidBridge  # noqa: E402
from server.server_manager import (  # noqa: E402
    RconError,
    ServerConfig,
    ServerManager,
    probe_tcp_port,
)


def _stamp() -> str:
    return time.strftime("%H:%M:%S")


def main() -> int:
    ap = argparse.ArgumentParser(description="Gestor del servidor dedicado de Project Zomboid")
    ap.add_argument("--config-dir", help="Carpeta de configuracion (defecto: config)")
    ap.add_argument("--lua-dir", help="Carpeta Zomboid\\Lua")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Comprueba si el mod responde y si el puerto RCON esta abierto")

    p_start = sub.add_parser("start", help="Arranca el servidor dedicado y espera Ctrl+C para cerrarlo limpio")
    p_start.add_argument("--heap", help="Memoria RAM del servidor (ej. 3g, 4g, 6g)")
    p_start.add_argument("--verbose", action="store_true", help="Mostrar todas las lineas del servidor")

    p_rcon = sub.add_parser("rcon", help="Envia un comando por RCON al servidor")
    p_rcon.add_argument("command", help="Comando (ej. players, save, quit)")

    args = ap.parse_args()
    store = ConfigStore(args.config_dir)
    store.ensure_defaults()
    setup_logging()

    try:
        settings = store.load_settings()
    except ConfigError as exc:
        print(f"Error en settings.json: {exc}")
        return 2

    cfg = ServerConfig.from_settings(settings)
    bridge = ZomboidBridge(args.lua_dir or settings.get("lua_dir") or None)

    if args.cmd == "status":
        alive, ack = bridge.check_alive(timeout=4.0, interval=0.4)
        rcon_open = probe_tcp_port(cfg.rcon_host, cfg.rcon_port)
        print(f"Servidor configurado : {cfg.server_name} (heap={cfg.heap})")
        print(f"Carpeta servidor     : {cfg.pz_server_dir}")
        print(f"Puerto RCON {cfg.rcon_port}    : {'ABIERTO' if rcon_open else 'cerrado'}")
        if ack:
            print(f"Mod (ZTC_ack.txt)    : {'RESPONDE' if alive else 'sin latido'} (boot={ack.boot}, hb={ack.heartbeat})")
        else:
            print("Mod (ZTC_ack.txt)    : sin archivo ack todavia")
        return 0 if alive else 1

    if args.cmd == "rcon":
        mgr = ServerManager(cfg, bridge=bridge)
        try:
            reply = mgr.send_rcon_command(args.command)
            print(reply or "(sin texto de respuesta)")
            return 0
        except RconError as exc:
            print(f"ERROR RCON: {exc}")
            return 1

    # start
    if args.heap:
        cfg.heap = args.heap

    def on_status(snap: dict) -> None:
        print(f"[{_stamp()}] SERVER [{snap['state'].upper()}] {snap['detail']}")

    def on_log(line: str) -> None:
        if args.verbose or "[ZTC]" in line or "*** SERVER STARTED" in line or "OutOfMemoryError" in line:
            print(f"  | {line}")

    mgr = ServerManager(cfg, bridge=bridge, on_status=on_status, on_log=on_log)
    print(f"Arrancando servidor '{cfg.server_name}' (heap={cfg.heap})...")
    if not mgr.start():
        print(f"Fallo: {mgr.status(include_mod=False)['detail']}")
        return 1

    if not mgr.wait_until_ready():
        st = mgr.status(include_mod=False)
        print(f"No se pudo completar el arranque: {st['detail']}")
        mgr.stop()
        return 1

    print("Servidor listo. Pulsa Ctrl+C para guardar el mundo y apagar limpiamente.\n")
    try:
        while mgr.is_running():
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\nApagando limpiamente (save + quit)...")
        mgr.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
