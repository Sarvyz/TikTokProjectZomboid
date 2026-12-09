r"""Conecta un LIVE real de TikTok con el motor de reglas y Project Zomboid (Etapa 5).

Uso (desde la carpeta TikTokZomboid):
    py -3.11 tools\tiktok_live.py usuario --dry-run    # escucha un LIVE real SIN tocar el juego
    py -3.11 tools\tiktok_live.py usuario              # escucha un LIVE real y APLICA efectos en PZ
    py -3.11 tools\tiktok_live.py                      # usa 'tiktok_username' de config\settings.json
    (Nota PowerShell: escribe el usuario sin '@' o entre comillas "@usuario".)

Pulsa Ctrl+C para detener limpiamente (guarda los likes acumulados en state.json).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config_store import ConfigError, ConfigStore  # noqa: E402
from app.event_manager import EventManager  # noqa: E402
from app.log_setup import setup_logging  # noqa: E402
from app.preset_catalog import CatalogProvider  # noqa: E402
from app.tiktok_connection import (  # noqa: E402
    TikTokConfig,
    TikTokConnection,
    normalize_username,
)
from app.zomboid_bridge import AckResult, ZomboidBridge  # noqa: E402


class DryBridge:
    """Puente falso para --dry-run: no escribe nada en Project Zomboid."""

    def __init__(self) -> None:
        self.seq = 0

    def send(self, preset: str, args: dict) -> int:
        self.seq += 1
        return self.seq

    def wait_for(self, seq: int, timeout: float = 0.0) -> AckResult:
        return AckResult(seq, "ok", "dry-run")

    def acknowledge(self, seq: int) -> None:
        pass


def _stamp() -> str:
    return time.strftime("%H:%M:%S")


def show_record(rec: dict) -> None:
    ts = _stamp()
    kind = rec["type"]
    if kind == "event":
        print(f"[{ts}] EVENTO    {rec['event']}")
    elif kind == "queued":
        print(f"[{ts}]   cola    {rec['preset']} {rec['args']} (pendientes: {rec['pending']})")
    elif kind == "result":
        print(f"[{ts}]   JUEGO   {rec['preset']} {rec['args']} -> {rec['status']} ({rec['detail']}) [{rec.get('latency_s', 0)}s]")
    elif kind == "duplicate":
        print(f"[{ts}]   dupl.   ignorado: {rec['event']}")
    elif kind == "clamped":
        print(f"[{ts}]   tope    {rec['preset']}.{rec['arg']}: {rec['from']} -> {rec['to']}")
    elif kind == "deferred":
        print(f"[{ts}]   espera  {rec['preset']}: {rec['reason']} ({rec.get('wait_s', 0)}s)")
    else:
        print(f"[{ts}]   {kind:7s} {rec.get('preset') or rec.get('rule') or ''} {rec.get('reason', '')}")


def show_status(snap: dict) -> None:
    print(f"[{_stamp()}] TIKTOK    [{snap['state'].upper()}] @{snap['username']} - {snap['detail']}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Conecta TikTok LIVE con TikTok Zomboid Controller")
    ap.add_argument("username", nargs="?", help="Usuario de TikTok (con o sin @). Si se omite, lee settings.json")
    ap.add_argument("--dry-run", action="store_true", help="Escucha el LIVE real pero NO envia ordenes al juego")
    ap.add_argument("--streak-mode", choices=["end", "incremental"], help="Modo de regalos en racha (defecto: settings.json)")
    ap.add_argument("--no-reconnect", action="store_true", help="No reintentar si se desconecta o esta offline")
    ap.add_argument("--save-username", action="store_true", help="Guardar el usuario en config\\settings.json")
    ap.add_argument("--config-dir", help="Carpeta de configuracion (defecto: config)")
    ap.add_argument("--lua-dir", help="Carpeta Zomboid\\Lua")
    args = ap.parse_args()

    store = ConfigStore(args.config_dir)
    store.ensure_defaults()
    setup_logging()

    try:
        settings = store.load_settings()
    except ConfigError as exc:
        print(f"Error en settings.json: {exc}")
        return 2

    username = normalize_username(args.username or settings.get("tiktok_username") or "")
    if not username:
        print("Falta indicar el usuario de TikTok.")
        print("Ejemplo: py -3.11 tools\\tiktok_live.py tu_usuario --dry-run")
        return 2

    if args.save_username:
        settings["tiktok_username"] = username
        store.save_settings(settings)
        print(f"Usuario @{username} guardado en {store.settings_path}")

    bridge_real = ZomboidBridge(args.lua_dir or settings.get("lua_dir") or None)
    provider = CatalogProvider(bridge_real.manifest_path, store.catalog_cache_path)
    catalog = provider.get()
    if catalog is None:
        print("AVISO: no hay catalogo de presets todavia (arranca el servidor con el mod una vez).")
        if not args.dry_run:
            return 2
    else:
        print(f"Catalogo de presets : {len(catalog.presets)} presets (fuente: {provider.source})")

    if args.dry_run:
        bridge: object = DryBridge()
        print("Modo                : DRY-RUN (escucha TikTok LIVE real, NO toca Project Zomboid)")
    else:
        bridge = bridge_real
        alive, _ = bridge_real.check_alive(timeout=3.0, interval=0.4)
        print(f"Modo                : REAL (mod {'RESPONDE' if alive else 'NO RESPONDE todavia'})")
        if not alive:
            print("AVISO: el mod no respondio al latido ahora; asegurate de tener el servidor y la partida abiertos.")

    try:
        manager = EventManager(store, bridge, provider)
    except ConfigError as exc:
        print(f"Error de configuracion: {exc}")
        return 2

    for issue in manager.issues:
        print(f"AVISO config        : {issue}")
    active_rules = sum(1 for r in manager.rules if r.active)
    print(f"Reglas activas      : {active_rules} de {len(manager.rules)}")
    manager.add_listener(show_record)

    tk_cfg = settings.get("tiktok", {})
    config = TikTokConfig(
        username=username,
        streak_mode=args.streak_mode or str(tk_cfg.get("streak_mode", "end")),
        reconnect=False if args.no_reconnect else bool(tk_cfg.get("reconnect", True)),
        offline_retry_s=float(tk_cfg.get("offline_retry_s", 15.0)),
        reconnect_min_s=float(tk_cfg.get("reconnect_min_s", 5.0)),
        reconnect_max_s=float(tk_cfg.get("reconnect_max_s", 30.0)),
    )
    print(f"TikTok LIVE         : @{config.username} (rachas: {config.streak_mode}, reconectar: {config.reconnect})")
    print("Pulsa Ctrl+C para salir.\n")

    conn = TikTokConnection(config, on_event=manager.handle_event, on_status=show_status)
    manager.start()
    conn.start()

    try:
        while True:
            st = conn.status()
            if not st["running"] and not config.reconnect:
                break
            if not st["running"] and st["state"] == "error":
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nDeteniendo...")
    finally:
        conn.stop()
        manager.stop()
        if not args.dry_run:
            try:
                bridge_real.close()
            except OSError:
                pass
        s = manager.stats
        print(
            f"Resumen: {s['executed']} ordenes ok, {s['failed']} fallos, {s['dropped']} descartadas, "
            f"{s['duplicates']} duplicados | likes={s['likes']} regalos={s['gifts']} "
            f"monedas={s['coins']} follows={s['follows']} shares={s['shares']} chat={s['chats']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
