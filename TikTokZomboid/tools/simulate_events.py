r"""Simula eventos de TikTok y los pasa por el motor de reglas y la cola.

Sirve para probar tus reglas SIN necesidad de estar en directo:

    py -3.11 tools\simulate_events.py --dry-run     # no toca el juego: muestra lo que se enviaria
    py -3.11 tools\simulate_events.py               # ENVIA las ordenes al juego (aplica los efectos de verdad)
    py -3.11 tools\simulate_events.py --events mis_eventos.jsonl

Formato de los eventos: una linea JSON por evento (ver config\sample_events.jsonl).
En modo --dry-run el tiempo corre mas rapido (--speed 20 por defecto) para no esperar los cooldowns.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config_store import DEFAULT_CONFIG_DIR, ConfigError, ConfigStore  # noqa: E402
from app.event_manager import EventManager  # noqa: E402
from app.events import Event  # noqa: E402
from app.log_setup import setup_logging  # noqa: E402
from app.preset_catalog import CatalogProvider  # noqa: E402
from app.zomboid_bridge import AckResult, ZomboidBridge  # noqa: E402


class DryBridge:
    """Puente falso: no escribe nada en el juego."""

    def __init__(self) -> None:
        self.seq = 0

    def send(self, preset: str, args: dict) -> int:
        self.seq += 1
        return self.seq

    def wait_for(self, seq: int, timeout: float = 0.0) -> AckResult:
        return AckResult(seq, "ok", "dry-run")

    def acknowledge(self, seq: int) -> None:
        pass


def show(rec: dict) -> None:
    kind = rec["type"]
    if kind == "event":
        print(f"\nEVENTO  {rec['event']}")
    elif kind == "queued":
        print(f"   en cola   {rec['preset']} {rec['args']}   (pendientes: {rec['pending']})")
    elif kind == "result":
        print(f"   ENVIADO   {rec['preset']} {rec['args']} -> {rec['status']} ({rec['detail']})")
    elif kind == "duplicate":
        print(f"\nDUPLICADO ignorado: {rec['event']}")
    elif kind == "clamped":
        print(f"   recortado {rec['preset']}.{rec['arg']}: {rec['from']} -> {rec['to']} (presupuesto)")
    elif kind == "deferred":
        print(f"   espera    {rec['preset']}: {rec['reason']} ({rec.get('wait_s', 0)} s)")
    else:
        extra = rec.get("reason", "")
        print(f"   {kind:9s} {rec.get('preset') or rec.get('rule') or ''} {extra}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Simula eventos de TikTok")
    ap.add_argument("--events", default=str(DEFAULT_CONFIG_DIR / "sample_events.jsonl"), help="archivo .jsonl de eventos")
    ap.add_argument("--dry-run", action="store_true", help="no enviar nada al juego")
    ap.add_argument("--speed", type=float, default=20.0, help="aceleracion del tiempo en --dry-run")
    ap.add_argument("--config-dir", help="carpeta de configuracion (por defecto: config)")
    ap.add_argument("--lua-dir", help="carpeta Zomboid\\Lua")
    args = ap.parse_args()

    store = ConfigStore(args.config_dir)
    store.ensure_defaults()
    setup_logging()
    bridge_real = ZomboidBridge(args.lua_dir or store.load_settings().get("lua_dir") or None)
    provider = CatalogProvider(bridge_real.manifest_path, store.catalog_cache_path)
    if provider.get() is None:
        print("No hay catalogo de presets: arranca el servidor con el mod una vez (o usa --lua-dir).")
        return 2
    print(f"Catalogo de presets: {len(provider.get().presets)} presets (fuente: {provider.source})")

    if args.dry_run:
        t0, m0 = time.monotonic(), time.monotonic()
        clock = lambda: t0 + (time.monotonic() - m0) * args.speed  # noqa: E731
        bridge: object = DryBridge()
    else:
        clock, bridge = time.monotonic, bridge_real
        print("ATENCION: se enviaran las ordenes al juego y los efectos se aplicaran de verdad.")

    try:
        manager = EventManager(store, bridge, provider, clock=clock)
    except ConfigError as exc:
        print(f"Error de configuracion: {exc}")
        return 2
    for issue in manager.issues:
        print(f"AVISO: {issue}")
    manager.add_listener(show)

    try:
        lines = Path(args.events).read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        print(f"No se pudo leer {args.events}: {exc}")
        return 2
    for n, line in enumerate(lines, start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            event = Event.from_dict(json.loads(line))
        except (ValueError, TypeError) as exc:
            print(f"Linea {n} ignorada ({exc})")
            continue
        manager.handle_event(event)

    deadline = time.monotonic() + 180
    while manager.pending() and time.monotonic() < deadline:
        manager.process_due()
        time.sleep(0.02)
    manager._save_state_if_due(force=True)
    s = manager.stats
    print(f"\nResumen: {s['executed']} ordenes ok, {s['failed']} con fallo, {s['dropped']} descartadas, "
          f"{s['duplicates']} eventos duplicados | likes={s['likes']} regalos={s['gifts']} monedas={s['coins']}")
    for rule_id, (have, need) in manager.likes_progress().items():
        print(f"Likes de la regla '{rule_id}': {have}/{need} hacia el siguiente disparo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
