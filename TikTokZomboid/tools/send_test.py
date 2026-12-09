r"""Herramienta de prueba del puente Python -> Project Zomboid.

Uso (desde la carpeta TikTokZomboid):
    py -3.11 tools\send_test.py status
    py -3.11 tools\send_test.py presets
    py -3.11 tools\send_test.py ping
    py -3.11 tools\send_test.py message "Hola desde Python"
    py -3.11 tools\send_test.py run spawn_zombie quantity=3 radius=20
    py -3.11 tools\send_test.py run gunshot
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.preset_catalog import PresetCatalog, ValidationError  # noqa: E402
from app.zomboid_bridge import ZomboidBridge  # noqa: E402


def _load_catalog(bridge: ZomboidBridge) -> PresetCatalog | None:
    catalog = PresetCatalog.load(bridge.manifest_path)
    if catalog is None:
        print(f"No se encontro un manifiesto valido en {bridge.manifest_path}")
        print("Arranca el servidor con el mod y espera unos segundos.")
    return catalog


def _print_presets(catalog: PresetCatalog, bridge: ZomboidBridge) -> None:
    ack = bridge.read_ack()
    print(f"Mod v{catalog.version} (boot {catalog.boot}), {len(catalog.presets)} presets")
    if ack and ack.boot and ack.boot != catalog.boot:
        print("AVISO: el manifiesto es de otro arranque del servidor (puede estar desactualizado).")
    for spec in sorted(catalog.presets.values(), key=lambda p: p.name):
        print(f"\n{spec.name}  [{spec.where}]\n  {spec.description}\n  ejemplo: {spec.example}")
        for a in spec.args:
            rng = ""
            if a.min is not None or a.max is not None:
                lo = f"{a.min:g}" if a.min is not None else ""
                hi = f"{a.max:g}" if a.max is not None else ""
                rng = f" [{lo}..{hi}]"
            dflt = "obligatorio" if a.required else f"defecto={a.default}"
            print(f"    - {a.name} ({a.type}{rng}, {dflt}): {a.description}")


def _run(bridge: ZomboidBridge, preset: str, args: dict[str, object], timeout: float) -> int:
    seq = bridge.send(preset, args)
    print(f"Orden #{seq} '{preset}' {args} enviada, esperando confirmacion (max {timeout:.0f}s)...")
    result = bridge.wait_for(seq, timeout=timeout)
    if result is None:
        print("RESULTADO   : SIN CONFIRMACION (el mod no proceso la orden a tiempo)")
        bridge.close()
        return 2
    print(f"RESULTADO   : {result.status} ({result.detail})")
    bridge.close()
    return 0 if result.status == "ok" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Prueba del puente Python -> Project Zomboid")
    parser.add_argument("--lua-dir", help="Carpeta Zomboid\\Lua (por defecto: %%USERPROFILE%%\\Zomboid\\Lua)")
    parser.add_argument("--timeout", type=float, default=15.0, help="Segundos de espera de confirmacion")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="Comprueba si el mod responde (latido)")
    sub.add_parser("presets", help="Lista los presets publicados por el mod")
    sub.add_parser("ping", help="Envia 'ping' y espera confirmacion")
    msg = sub.add_parser("message", help="Muestra un mensaje en el juego")
    msg.add_argument("text")
    run = sub.add_parser("run", help="Ejecuta un preset: run <preset> clave=valor ...")
    run.add_argument("preset")
    run.add_argument("pairs", nargs="*", help="argumentos clave=valor")
    args = parser.parse_args()

    bridge = ZomboidBridge(args.lua_dir)
    print(f"Carpeta Lua : {bridge.lua_dir}")
    print(f"Sesion      : {bridge.session}")

    if args.cmd == "status":
        alive, ack = bridge.check_alive(timeout=args.timeout)
        if ack is None:
            print("Sin ZTC_ack.txt: el mod no ha escrito nada todavia.")
            return 2
        print(f"Ultimo ack  : boot={ack.boot} hb={ack.heartbeat} session={ack.session}")
        print("RESULTADO   : el mod RESPONDE" if alive else "RESULTADO   : el latido NO cambia (mod inactivo o servidor detenido)")
        return 0 if alive else 2

    catalog = _load_catalog(bridge)
    if catalog is None:
        return 2

    if args.cmd == "presets":
        _print_presets(catalog, bridge)
        return 0

    if args.cmd == "ping":
        preset, raw = "ping", {}
    elif args.cmd == "message":
        preset, raw = "message", {"text": args.text}
    else:
        preset, raw = args.preset, {}
        for pair in args.pairs:
            if "=" not in pair:
                print(f"Argumento invalido (usa clave=valor): {pair!r}")
                return 2
            key, value = pair.split("=", 1)
            raw[key] = value

    try:
        typed = catalog.validate(preset, raw)
    except ValidationError as exc:
        print(f"RECHAZADO   : {exc}")
        return 2
    return _run(bridge, preset, typed, args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
