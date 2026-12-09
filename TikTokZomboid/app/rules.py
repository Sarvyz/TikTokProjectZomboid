"""Reglas: que evento de TikTok dispara que presets.

Un archivo rules.json contiene una lista de reglas independientes:

    {"id": "rosa", "enabled": true,
     "trigger": {"type": "gift", "gift": ["Rose"]},
     "actions": [{"preset": "remove_random_item", "args": {"quantity": 1}, "delay_s": 0}],
     "count_mode": "repeat", "count_max": 5, "cooldown_s": 0}

Tipos de disparador (se pueden anadir mas registrando uno en TRIGGERS):
    gift    gift (nombre/id o lista), min_coins, max_coins      (monedas de UNA unidad)
    likes   every (cada cuantos likes acumulados)
    follow  (sin parametros)
    share   (sin parametros)
    chat    contains (texto o lista de textos)

Una regla con errores no detiene a las demas: queda desactivada y se informa del problema.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .events import Event
from .preset_catalog import PresetCatalog, ValidationError

COUNT_MODES = ("once", "repeat", "scale")


def norm(value: Any) -> str:
    return str(value).strip().casefold()


# --------------------------------------------------------------------------- regalos
@dataclass
class GiftEntry:
    name: str
    id: int | None = None
    coins: int = 0
    aliases: list[str] = field(default_factory=list)

    def all_names(self) -> set[str]:
        names = {norm(self.name)} | {norm(a) for a in self.aliases}
        if self.id is not None:
            names.add(str(self.id))
        return names


class GiftCatalog:
    def __init__(self, entries: list[GiftEntry] | None = None) -> None:
        self.entries = entries or []
        self._index: dict[str, GiftEntry] = {}
        for e in self.entries:
            for key in e.all_names():
                self._index.setdefault(key, e)

    @classmethod
    def from_doc(cls, doc: dict) -> tuple["GiftCatalog", list[str]]:
        entries, issues = [], []
        for i, raw in enumerate(doc.get("gifts", []), start=1):
            if not isinstance(raw, dict) or not raw.get("name"):
                issues.append(f"gifts.json: el regalo #{i} no tiene 'name'")
                continue
            try:
                entries.append(GiftEntry(str(raw["name"]), raw.get("id"), int(raw.get("coins") or 0),
                                         [str(a) for a in raw.get("aliases", [])]))
            except (TypeError, ValueError):
                issues.append(f"gifts.json: valores invalidos en el regalo {raw.get('name')!r}")
        return cls(entries), issues

    def lookup(self, name: str, gift_id: int | None) -> GiftEntry | None:
        if gift_id is not None and str(gift_id) in self._index:
            return self._index[str(gift_id)]
        return self._index.get(norm(name)) if name else None

    def coins(self, ev: Event) -> int:
        """Monedas de referencia de UNA unidad: la del catalogo si existe, si no la que informa TikTok."""
        entry = self.lookup(ev.gift_name, ev.gift_id)
        if entry and entry.coins > 0:
            return entry.coins
        return ev.unit_coins


# --------------------------------------------------------------------------- disparadores
def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _check_gift(trig: dict) -> list[str]:
    problems = _unknown_keys(trig, {"type", "gift", "min_coins", "max_coins"})
    gift = trig.get("gift")
    if gift is not None and not isinstance(gift, (str, int, list)):
        problems.append("'gift' debe ser un nombre, un id o una lista")
    for key in ("min_coins", "max_coins"):
        if key in trig and not _is_number(trig[key]):
            problems.append(f"'{key}' debe ser un numero")
    if gift in (None, "", []) and "min_coins" not in trig and "max_coins" not in trig:
        problems.append("un disparador 'gift' necesita 'gift' o un rango de monedas (si no, se activaria con cualquier regalo)")
    return problems


def _check_likes(trig: dict) -> list[str]:
    problems = _unknown_keys(trig, {"type", "every"})
    every = trig.get("every")
    if not isinstance(every, int) or isinstance(every, bool) or every < 1:
        problems.append("'every' debe ser un entero >= 1")
    return problems


def _check_chat(trig: dict) -> list[str]:
    problems = _unknown_keys(trig, {"type", "contains"})
    contains = trig.get("contains")
    items = contains if isinstance(contains, list) else [contains]
    if not contains or not all(isinstance(x, str) and x.strip() for x in items):
        problems.append("'contains' debe ser un texto o lista de textos no vacios (evita activarse con cualquier mensaje)")
    return problems


def _unknown_keys(trig: dict, allowed: set[str]) -> list[str]:
    extra = sorted(set(trig) - allowed)
    return [f"parametros desconocidos en el disparador: {', '.join(extra)}"] if extra else []


def _match_gift(trig: dict, ev: Event, gifts: GiftCatalog) -> bool:
    if ev.kind != "gift":
        return False
    want = trig.get("gift")
    if want not in (None, "", []):
        wants = {norm(w) for w in (want if isinstance(want, list) else [want])}
        have = {norm(ev.gift_name)} if ev.gift_name else set()
        if ev.gift_id is not None:
            have.add(str(ev.gift_id))
        entry = gifts.lookup(ev.gift_name, ev.gift_id)
        if entry:
            have |= entry.all_names()
        if not wants & have:
            return False
    coins = gifts.coins(ev)
    if "min_coins" in trig and coins < trig["min_coins"]:
        return False
    if "max_coins" in trig and coins > trig["max_coins"]:
        return False
    return True


def _match_chat(trig: dict, ev: Event, gifts: GiftCatalog) -> bool:
    if ev.kind != "chat":
        return False
    contains = trig["contains"]
    return any(norm(c) in norm(ev.text) for c in (contains if isinstance(contains, list) else [contains]))


# nombre -> (validador de parametros, funcion de coincidencia). 'likes' lo gestiona el acumulador.
TRIGGERS: dict[str, tuple[Callable[[dict], list[str]], Callable[[dict, Event, GiftCatalog], bool] | None]] = {
    "gift": (_check_gift, _match_gift),
    "likes": (_check_likes, None),
    "follow": (lambda t: _unknown_keys(t, {"type"}), lambda t, ev, g: ev.kind == "follow"),
    "share": (lambda t: _unknown_keys(t, {"type"}), lambda t, ev, g: ev.kind == "share"),
    "chat": (_check_chat, _match_chat),
}


# --------------------------------------------------------------------------- reglas
@dataclass
class Action:
    preset: str
    args: dict = field(default_factory=dict)
    delay_s: float = 0.0


@dataclass
class Rule:
    id: str
    name: str = ""
    enabled: bool = True
    trigger: dict = field(default_factory=dict)
    actions: list[Action] = field(default_factory=list)
    count_mode: str = "once"
    count_arg: str | None = None
    count_max: int = 10
    cooldown_s: float = 0.0
    priority: int = 0
    stop: bool = False
    note: str = ""
    problems: list[str] = field(default_factory=list)          # errores de estructura
    catalog_problems: list[str] = field(default_factory=list)  # errores frente al catalogo de presets

    @property
    def active(self) -> bool:
        return self.enabled and not self.problems and not self.catalog_problems

    @property
    def kind(self) -> str:
        return str(self.trigger.get("type", ""))

    def to_dict(self) -> dict:
        d: dict[str, Any] = {
            "id": self.id, "name": self.name, "enabled": self.enabled, "trigger": self.trigger,
            "actions": [{"preset": a.preset, "args": a.args, **({"delay_s": a.delay_s} if a.delay_s else {})}
                        for a in self.actions],
        }
        if self.count_mode != "once":
            d["count_mode"] = self.count_mode
            d["count_max"] = self.count_max
            if self.count_arg:
                d["count_arg"] = self.count_arg
        for key in ("cooldown_s", "priority", "stop", "note"):
            value = getattr(self, key)
            if value:
                d[key] = value
        return d


def parse_rules(doc: dict) -> tuple[list[Rule], list[str]]:
    """Convierte rules.json en reglas. Devuelve (reglas, avisos generales)."""
    rules: list[Rule] = []
    notes: list[str] = []
    seen: set[str] = set()
    for i, raw in enumerate(doc.get("rules", []), start=1):
        rid = str(raw.get("id") or f"regla_{i}") if isinstance(raw, dict) else f"regla_{i}"
        rule = Rule(id=rid)
        if not isinstance(raw, dict):
            rule.problems.append("la regla debe ser un objeto JSON")
            rules.append(rule)
            continue
        if rid in seen:
            rule.problems.append(f"id duplicado: {rid!r}")
        seen.add(rid)
        rule.name = str(raw.get("name", ""))
        rule.enabled = bool(raw.get("enabled", True))
        rule.note = str(raw.get("note", ""))
        trig = raw.get("trigger")
        if not isinstance(trig, dict) or trig.get("type") not in TRIGGERS:
            bad = trig.get("type") if isinstance(trig, dict) else trig
            rule.problems.append(f"disparador invalido {bad!r} (tipos validos: {', '.join(TRIGGERS)})")
        else:
            rule.trigger = dict(trig)
            rule.problems.extend(TRIGGERS[trig["type"]][0](rule.trigger))
        acts = raw.get("actions")
        if not isinstance(acts, list) or not acts:
            rule.problems.append("'actions' debe ser una lista con al menos una accion")
        else:
            for j, a in enumerate(acts, start=1):
                if not isinstance(a, dict) or not isinstance(a.get("preset"), str):
                    rule.problems.append(f"accion {j}: falta 'preset'")
                    continue
                args = a.get("args", {})
                delay = a.get("delay_s", 0)
                if not isinstance(args, dict):
                    rule.problems.append(f"accion {j}: 'args' debe ser un objeto")
                    continue
                if not _is_number(delay) or delay < 0:
                    rule.problems.append(f"accion {j}: 'delay_s' debe ser un numero >= 0")
                    continue
                rule.actions.append(Action(a["preset"], dict(args), float(delay)))
        mode = raw.get("count_mode", "once")
        if mode not in COUNT_MODES:
            rule.problems.append(f"'count_mode' debe ser uno de: {', '.join(COUNT_MODES)}")
        else:
            rule.count_mode = mode
        rule.count_arg = raw.get("count_arg")
        cmax = raw.get("count_max", 10)
        if not isinstance(cmax, int) or isinstance(cmax, bool) or cmax < 1:
            rule.problems.append("'count_max' debe ser un entero >= 1")
        else:
            rule.count_max = cmax
        if rule.count_mode == "scale" and not rule.count_arg:
            rule.problems.append("count_mode 'scale' necesita 'count_arg' (el argumento a multiplicar)")
        if rule.count_mode != "once" and rule.kind in ("follow", "share", "chat", "likes"):
            notes.append(f"regla {rid!r}: count_mode solo tiene efecto con regalos")
        cd = raw.get("cooldown_s", 0)
        if not _is_number(cd) or cd < 0:
            rule.problems.append("'cooldown_s' debe ser un numero >= 0")
        else:
            rule.cooldown_s = float(cd)
        rule.priority = int(raw.get("priority", 0)) if _is_number(raw.get("priority", 0)) else 0
        rule.stop = bool(raw.get("stop", False))
        rules.append(rule)
    return rules, notes


def validate_against_catalog(rules: list[Rule], catalog: PresetCatalog | None) -> None:
    """Marca como invalidas las reglas cuyos presets o argumentos no existen en el mod."""
    for rule in rules:
        rule.catalog_problems = []
        if catalog is None:
            continue
        for j, act in enumerate(rule.actions, start=1):
            try:
                catalog.validate(act.preset, act.args)
            except ValidationError as exc:
                rule.catalog_problems.append(f"accion {j} ({act.preset}): {exc}")
                continue
            if rule.count_mode == "scale" and rule.count_arg:
                spec = catalog.presets[act.preset].arg(rule.count_arg)
                if spec is None or spec.type not in ("int", "float"):
                    rule.catalog_problems.append(
                        f"accion {j} ({act.preset}): count_arg {rule.count_arg!r} no es un argumento numerico del preset")


def rule_matches(rule: Rule, ev: Event, gifts: GiftCatalog) -> bool:
    entry = TRIGGERS.get(rule.kind)
    if not entry or entry[1] is None:
        return False
    return entry[1](rule.trigger, ev, gifts)
