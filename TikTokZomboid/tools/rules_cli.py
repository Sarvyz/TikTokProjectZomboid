r"""Revisa las reglas sin ejecutar nada.

    py -3.11 tools\rules_cli.py validate     # comprueba rules.json y gifts.json frente a los presets del mod
    py -3.11 tools\rules_cli.py list         # lista las reglas y si estan activas
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config_store import ConfigError, ConfigStore  # noqa: E402
from app.preset_catalog import CatalogProvider  # noqa: E402
from app.rules import GiftCatalog, Rule, parse_rules, validate_against_catalog  # noqa: E402
from app.zomboid_bridge import ZomboidBridge  # noqa: E402


def describe_trigger(t: dict) -> str:
    kind = t.get("type", "?")
    if kind == "gift":
        parts = []
        if t.get("gift"):
            parts.append("/".join(map(str, t["gift"] if isinstance(t["gift"], list) else [t["gift"]])))
        if "min_coins" in t or "max_coins" in t:
            parts.append(f"{t.get('min_coins', 0)}-{t.get('max_coins', '...')} monedas")
        return "regalo " + " ".join(parts)
    if kind == "likes":
        return f"cada {t.get('every', '?')} likes"
    if kind == "chat":
        return f"chat contiene {t.get('contains')}"
    return kind


def describe_actions(rule: Rule) -> str:
    out = []
    for a in rule.actions:
        args = " ".join(f"{k}={v}" for k, v in a.args.items())
        out.append(f"{a.preset}({args})" + (f"+{a.delay_s:g}s" if a.delay_s else ""))
    mode = "" if rule.count_mode == "once" else f"  [{rule.count_mode} hasta {rule.count_max}]"
    return ", ".join(out) + mode


def main() -> int:
    ap = argparse.ArgumentParser(description="Revision de reglas")
    ap.add_argument("command", choices=["validate", "list"])
    ap.add_argument("--config-dir")
    ap.add_argument("--lua-dir")
    args = ap.parse_args()

    store = ConfigStore(args.config_dir)
    store.ensure_defaults()
    bridge = ZomboidBridge(args.lua_dir or store.load_settings().get("lua_dir") or None)
    provider = CatalogProvider(bridge.manifest_path, store.catalog_cache_path)
    catalog = provider.get()
    try:
        rules, notes = parse_rules(store.load_rules_doc())
        _, gift_issues = GiftCatalog.from_doc(store.load_gifts_doc())
    except ConfigError as exc:
        print(f"ERROR: {exc}")
        return 1
    validate_against_catalog(rules, catalog)

    if catalog is None:
        print("AVISO: no hay catalogo de presets (arranca el servidor una vez); solo se valida la estructura.\n")
    else:
        print(f"Catalogo de presets: {len(catalog.presets)} (fuente: {provider.source})\n")

    bad = 0
    for r in rules:
        problems = r.problems + r.catalog_problems
        state = "ERROR" if problems else ("OFF  " if not r.enabled else "OK   ")
        bad += bool(problems)
        print(f"[{state}] {r.id:28s} {describe_trigger(r.trigger):34s} -> {describe_actions(r)}")
        for p in problems:
            print(f"          * {p}")
    for line in gift_issues + notes:
        print(f"AVISO: {line}")
    print(f"\n{len(rules)} reglas, {sum(r.active for r in rules)} activas, {bad} con errores.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
