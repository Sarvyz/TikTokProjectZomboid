"""Gestor de eventos: reglas -> cola -> juego.

Flujo:
    handle_event(evento)            (se puede llamar desde cualquier hilo)
      1. descarta duplicados (por id del evento o huella, durante dedupe_ttl_s)
      2. busca las reglas que coinciden (likes: acumulador con resto persistente)
      3. convierte cada accion en una orden validada contra el catalogo del mod
      4. la mete en la cola (monton ordenado por 'no antes de')
    hilo de trabajo -> process_due()
      * respeta pausa minima entre ordenes, cooldown por preset y presupuestos (p. ej. maximo de zombis/minuto)
      * envia la orden al mod y espera su confirmacion
      * NO reintenta si no hay confirmacion: reenviar podria duplicar el efecto; la orden se retira del archivo

Todo lo que ocurre se anota en logs/events.log y se notifica a los 'listeners' (la interfaz grafica de la Etapa 6).
"""
from __future__ import annotations

import heapq
import itertools
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from .config_store import ConfigStore
from .events import Event
from .preset_catalog import PresetCatalog, ValidationError
from .rules import GiftCatalog, Rule, norm, parse_rules, rule_matches, validate_against_catalog


# Nombres bonitos y articulo en espanol para el mensaje de agradecimiento en el juego (solo ASCII)
_GIFT_ES: dict[str, tuple[str, str]] = {
    "rose": ("la", "Rosa"),
    "rosa": ("la", "Rosa"),
    "heart me": ("el", "Heart Me"),
    "doughnut": ("la", "Dona"),
    "donut": ("la", "Dona"),
    "dona": ("la", "Dona"),
    "perfume": ("el", "Perfume"),
    "paper crane": ("la", "Grulla de Papel"),
    "confetti": ("el", "Confetti"),
    "corgi": ("el", "Corgi"),
    "money gun": ("la", "Money Gun"),
    "swan": ("el", "Cisne"),
    "cisne": ("el", "Cisne"),
    "galaxy": ("la", "Galaxia"),
    "hand heart": ("el", "Hand Heart"),
    "finger heart": ("el", "Finger Heart"),
    "cap": ("la", "Gorra"),
    "sunglasses": ("las", "Gafas"),
    "ice cream cone": ("el", "Helado"),
    "lion": ("el", "Leon"),
    "tiktok universe": ("el", "Universo"),
}


def format_donation_thanks(ev: Event, cfg: dict) -> str:
    """Construye el mensaje de agradecimiento para el personaje (max 120 chars)."""
    who = (ev.user or "alguien").strip()
    key = norm(ev.gift_name)
    article, pretty = _GIFT_ES.get(key, ("el", ev.gift_name or "regalo"))
    if ev.count > 1:
        tpl = str(cfg.get("template_multi") or "Muchas gracias {user} por {count}x {gift}!")
    else:
        tpl = str(cfg.get("template_single") or "Muchas gracias {user} por {article} {gift}!")
    try:
        text = tpl.format(user=who, article=article, gift=pretty, count=ev.count)
    except Exception:
        text = f"Muchas gracias {who} por {article} {pretty}!"
    return text[:120]


@dataclass
class Job:
    rule_id: str
    preset: str
    args: dict
    not_before: float
    created: float
    source: str = ""
    waiting: str = ""          # motivo de la espera actual (para avisar una sola vez)


class EventManager:
    def __init__(self, store: ConfigStore, bridge: Any, catalog_provider: Any,
                 clock: Callable[[], float] = time.monotonic,
                 wallclock: Callable[[], float] = time.time) -> None:
        self.store = store
        self.bridge = bridge
        self._provider = catalog_provider
        self._clock = clock
        self._wall = wallclock
        self.log = logging.getLogger("ztc.manager")

        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._heap: list[tuple[float, int, Job]] = []
        self._order = itertools.count()
        self._paused = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        self._seen: dict[str, float] = {}
        self._rule_last: dict[str, float] = {}
        self._preset_last: dict[str, float] = {}
        self._next_slot = 0.0
        self._usage: dict[str, deque] = {}
        self._listeners: list[Callable[[dict], None]] = []
        self.history: deque[dict] = deque(maxlen=300)
        self.stats = {"likes": 0, "gifts": 0, "coins": 0, "follows": 0, "shares": 0, "chats": 0,
                      "executed": 0, "failed": 0, "dropped": 0, "duplicates": 0}
        self._gift_alert_seq = 0

        self.settings: dict = {}
        self.rules: list[Rule] = []
        self.gifts = GiftCatalog()
        self.issues: list[str] = []
        self._remainders: dict[str, int] = {}
        self._state_dirty = False
        self._state_saved_at = 0.0
        self.reload_config()

    # ------------------------------------------------------------ configuracion
    def reload_config(self) -> list[str]:
        """Relee settings/rules/gifts. Las reglas con errores quedan desactivadas (no detienen a las demas)."""
        with self._lock:
            self.settings = self.store.load_settings()
            rules, notes = parse_rules(self.store.load_rules_doc())
            gifts, gift_issues = GiftCatalog.from_doc(self.store.load_gifts_doc())
            validate_against_catalog(rules, self._provider.get())
            self.rules = sorted(rules, key=lambda r: -r.priority)
            self.gifts = gifts
            state = self.store.load_state()
            self.stats["likes"] = int(state.get("likes_total", 0))
            self._remainders = {k: int(v) for k, v in state.get("likes_remainders", {}).items()}
            self.issues = list(gift_issues) + notes
            for r in self.rules:
                for p in r.problems + r.catalog_problems:
                    self.issues.append(f"regla {r.id!r}: {p}")
            for line in self.issues:
                self.log.warning("config: %s", line)
            return list(self.issues)

    def _q(self, key: str) -> Any:
        return self.settings["queue"][key]

    def catalog(self) -> PresetCatalog | None:
        return self._provider.get()

    # ------------------------------------------------------------ observadores
    def add_listener(self, callback: Callable[[dict], None]) -> None:
        self._listeners.append(callback)

    def _emit(self, record: dict) -> None:
        record = {"t": self._wall(), **record}
        self.history.append(record)
        self.log.info("%s", {k: v for k, v in record.items() if k != "t"})
        for cb in list(self._listeners):
            try:
                cb(record)
            except Exception:  # un observador roto no debe afectar a la cola
                self.log.exception("listener fallo")

    # ------------------------------------------------------------ entrada de eventos
    def handle_event(self, ev: Event) -> list[str]:
        """Procesa un evento. Devuelve los ids de las reglas que se activaron."""
        with self._lock:
            now = self._clock()
            if self._is_duplicate(ev, now):
                self.stats["duplicates"] += 1
                self._emit({"type": "duplicate", "event": ev.describe()})
                return []
            self._count(ev)
            self._emit({"type": "event", "kind": ev.kind, "event": ev.describe()})
            fired: list[str] = []
            if ev.kind == "likes":
                return self._handle_likes(ev)
            if ev.kind == "gift":
                self._handle_donation_alert(ev, now)
            for rule in self.rules:
                if not rule.active or not rule_matches(rule, ev, self.gifts):
                    continue
                if self._fire(rule, ev):
                    fired.append(rule.id)
                if rule.stop:
                    break
            return fired

    def _is_duplicate(self, ev: Event, now: float) -> bool:
        ttl = float(self._q("dedupe_ttl_s"))
        for k in [k for k, exp in self._seen.items() if exp <= now]:
            del self._seen[k]
        key = ev.dedupe_key()
        if key is None:
            return False
        if key in self._seen:
            return True
        self._seen[key] = now + ttl
        return False

    def _handle_donation_alert(self, ev: Event, now: float) -> None:
        """Registra alerta sonora y encola el mensaje 'Muchas gracias...' en el juego."""
        cfg = self.settings.get("donation_alerts") or {}
        if not cfg.get("enabled", True):
            return
        total_coins = self.gifts.coins(ev) * max(1, ev.count)
        if total_coins < int(cfg.get("min_coins", 1)):
            return
        self._gift_alert_seq += 1
        if not cfg.get("say_in_game", True):
            return
        catalog = self.catalog()
        if catalog is None or "message" not in catalog.presets:
            return
        text = format_donation_thanks(ev, cfg)
        try:
            typed = catalog.validate("message", {"text": text})
        except ValidationError:
            return
        self._push(Job("donation_thanks", "message", typed, now, now, ev.describe()))

    def _count(self, ev: Event) -> None:
        if ev.kind == "gift":
            self.stats["gifts"] += ev.count
            self.stats["coins"] += ev.count * self.gifts.coins(ev)
        elif ev.kind == "follow":
            self.stats["follows"] += 1
        elif ev.kind == "share":
            self.stats["shares"] += 1
        elif ev.kind == "chat":
            self.stats["chats"] += 1

    # ------------------------------------------------------------ likes
    def _handle_likes(self, ev: Event) -> list[str]:
        added = ev.count
        self.stats["likes"] += added
        cap = int(self.settings["likes"]["max_fires_per_batch"])
        fired: list[str] = []
        for rule in self.rules:
            if not rule.active or rule.kind != "likes":
                continue
            every = int(rule.trigger["every"])
            acc = self._remainders.get(rule.id, 0) + added
            fires = min(acc // every, cap)
            self._remainders[rule.id] = acc - fires * every   # lo no disparado (resto o exceso sobre el tope) se conserva
            for _ in range(fires):
                if self._fire(rule, ev):
                    fired.append(rule.id)
        self._state_dirty = True
        self._save_state_if_due()
        return fired

    def likes_progress(self) -> dict[str, tuple[int, int]]:
        """rule_id -> (likes acumulados hacia el siguiente disparo, likes necesarios)."""
        with self._lock:
            return {r.id: (self._remainders.get(r.id, 0), int(r.trigger["every"]))
                    for r in self.rules if r.kind == "likes" and r.active}

    def _save_state_if_due(self, force: bool = False) -> None:
        if not self._state_dirty:
            return
        if not force and self._wall() - self._state_saved_at < 2.0:
            return
        try:
            self.store.save_state({"version": 1, "likes_total": self.stats["likes"],
                                   "likes_remainders": dict(self._remainders)})
            self._state_dirty = False
            self._state_saved_at = self._wall()
        except Exception:
            self.log.exception("no se pudo guardar el estado")

    # ------------------------------------------------------------ reglas -> ordenes
    def _fire(self, rule: Rule, ev: Event) -> bool:
        now = self._clock()
        last = self._rule_last.get(rule.id)
        if rule.cooldown_s > 0 and last is not None and now - last < rule.cooldown_s:
            self._emit({"type": "skipped", "rule": rule.id, "reason": "cooldown", "event": ev.describe()})
            return False
        catalog = self.catalog()
        if catalog is None:
            self._emit({"type": "rejected", "rule": rule.id, "reason": "catalogo de presets no disponible (arranca el servidor una vez)"})
            return False

        n = max(1, ev.count) if ev.kind == "gift" else 1
        reps, scale = 1, 1
        if rule.count_mode == "repeat":
            reps = min(n, rule.count_max)
        elif rule.count_mode == "scale":
            scale = min(n, rule.count_max)

        queued, t = 0, now
        for _ in range(reps):
            for act in rule.actions:
                t += act.delay_s
                try:
                    typed = catalog.validate(act.preset, act.args)
                    if scale > 1 and rule.count_arg in typed:
                        spec = catalog.presets[act.preset].arg(rule.count_arg)
                        value = typed[rule.count_arg] * scale
                        if spec is not None and spec.max is not None:
                            value = min(value, spec.max)
                        typed[rule.count_arg] = int(value) if spec is not None and spec.type == "int" else value
                        typed = catalog.validate(act.preset, typed)
                except ValidationError as exc:
                    self._emit({"type": "rejected", "rule": rule.id, "preset": act.preset, "reason": str(exc)})
                    continue
                if self._push(Job(rule.id, act.preset, typed, t, now, ev.describe())):
                    queued += 1
        if queued:
            self._rule_last[rule.id] = now
        return queued > 0

    def _push(self, job: Job) -> bool:
        with self._cond:
            if len(self._heap) >= int(self._q("max_size")):
                self.stats["dropped"] += 1
                self._emit({"type": "dropped", "rule": job.rule_id, "preset": job.preset, "reason": "cola llena"})
                return False
            heapq.heappush(self._heap, (job.not_before, next(self._order), job))
            self._emit({"type": "queued", "rule": job.rule_id, "preset": job.preset, "args": job.args,
                        "pending": len(self._heap)})
            self._cond.notify_all()
            return True

    # ------------------------------------------------------------ cola
    def pending(self) -> list[dict]:
        with self._lock:
            return [{"rule": j.rule_id, "preset": j.preset, "args": j.args, "in_s": round(max(0.0, nb - self._clock()), 1)}
                    for nb, _, j in sorted(self._heap)]

    def pause(self) -> None:
        with self._cond:
            self._paused = True

    def resume(self) -> None:
        with self._cond:
            self._paused = False
            self._cond.notify_all()

    def clear_queue(self) -> int:
        with self._cond:
            n = len(self._heap)
            self._heap.clear()
            return n

    def process_due(self, max_jobs: int | None = None) -> int:
        """Ejecuta las ordenes ya vencidas. Devuelve cuantas se enviaron al juego."""
        sent = 0
        while True:
            with self._lock:
                now = self._clock()
                if self._paused or not self._heap or self._heap[0][0] > now or now < self._next_slot:
                    break    # nada vencido, en pausa, o aun dentro de la pausa minima: no se toca la cola
                _, _, job = heapq.heappop(self._heap)
            if self._execute(job):
                sent += 1
            if max_jobs is not None and sent >= max_jobs:
                break
        return sent

    def _defer(self, job: Job, until: float, reason: str) -> None:
        job.not_before = until
        with self._cond:
            heapq.heappush(self._heap, (until, next(self._order), job))
        if job.waiting != reason:
            job.waiting = reason
            self._emit({"type": "deferred", "rule": job.rule_id, "preset": job.preset, "reason": reason,
                        "wait_s": round(max(0.0, until - self._clock()), 1)})

    def _execute(self, job: Job) -> bool:
        now = self._clock()
        catalog = self.catalog()
        if catalog is None:
            self.stats["dropped"] += 1
            self._emit({"type": "dropped", "rule": job.rule_id, "preset": job.preset, "reason": "sin catalogo de presets"})
            return False
        try:
            args = catalog.validate(job.preset, job.args)
        except ValidationError as exc:
            self.stats["dropped"] += 1
            self._emit({"type": "dropped", "rule": job.rule_id, "preset": job.preset, "reason": str(exc)})
            return False

        # 1) pausa minima global entre ordenes
        if now < self._next_slot:
            self._defer(job, self._next_slot, "pausa minima entre ordenes")
            return False
        # 2) cooldown del preset
        cd = float(self.settings.get("preset_cooldowns_s", {}).get(job.preset, 0))
        last = self._preset_last.get(job.preset)
        if cd > 0 and last is not None and now < last + cd:
            self._defer(job, last + cd, f"cooldown de {job.preset}")
            return False
        # 3) presupuestos (p. ej. maximo de zombis por ventana de tiempo)
        for budget in self.settings.get("budgets", []):
            if job.preset not in budget.get("presets", []) or budget.get("arg") not in args:
                continue
            window, cap = float(budget["window_s"]), float(budget["max"])
            used = self._usage.setdefault(budget["name"], deque())
            while used and used[0][0] <= now - window:
                used.popleft()
            remaining = cap - sum(a for _, a in used)
            if remaining < 1:
                free_at = used[0][0] + window if used else now + 1.0
                if free_at - job.created > float(self._q("max_defer_s")):
                    self.stats["dropped"] += 1
                    self._emit({"type": "dropped", "rule": job.rule_id, "preset": job.preset,
                                "reason": f"presupuesto '{budget['name']}' agotado (esperaria {free_at - now:.0f}s)"})
                    return False
                self._defer(job, free_at, f"presupuesto '{budget['name']}' agotado")
                return False
            if args[budget["arg"]] > remaining:
                self._emit({"type": "clamped", "rule": job.rule_id, "preset": job.preset, "arg": budget["arg"],
                            "from": args[budget["arg"]], "to": int(remaining)})
                args[budget["arg"]] = int(remaining)
            used.append((now, args[budget["arg"]]))

        # 4) enviar y esperar confirmacion
        started = self._clock()
        status, detail = "timeout", "sin confirmacion del mod (orden retirada, no se reintenta)"
        try:
            seq = self.bridge.send(job.preset, args)
            result = self.bridge.wait_for(seq, timeout=float(self._q("ack_timeout_s")))
            if result is None:
                self.bridge.acknowledge(seq)    # retirar del archivo: que no se ejecute tarde
            else:
                status, detail = result.status, result.detail
        except Exception as exc:
            status, detail = "error", f"fallo al enviar: {exc}"
            self.log.exception("fallo al enviar %s", job.preset)

        self._preset_last[job.preset] = now
        if job.rule_id != "donation_thanks":
            self._next_slot = self._clock() + float(self._q("min_gap_s"))
        ok = status == "ok"
        self.stats["executed" if ok else "failed"] += 1
        self._emit({"type": "result", "rule": job.rule_id, "preset": job.preset, "args": args,
                    "status": status, "detail": detail, "latency_s": round(self._clock() - started, 2),
                    "source": job.source})
        return ok

    # ------------------------------------------------------------ hilo de trabajo
    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="ztc-queue", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread:
            self._thread.join(timeout)
        with self._lock:
            self._save_state_if_due(force=True)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.process_due(max_jobs=1)
                self._save_state_if_due()
            except Exception:
                self.log.exception("error en el hilo de la cola")
            with self._cond:
                if self._stop.is_set():
                    break
                wait = 0.25
                if self._heap and not self._paused:
                    target = max(self._heap[0][0], self._next_slot)
                    wait = min(wait, max(0.01, target - self._clock()))
                self._cond.wait(timeout=wait)

    def drain(self, timeout_s: float = 30.0) -> bool:
        """Procesa la cola hasta vaciarla (usa el reloj real; pensado para herramientas y pruebas)."""
        end = time.monotonic() + timeout_s
        while True:
            self.process_due()
            with self._lock:
                if not self._heap:
                    return True
                wait = max(0.0, min(self._heap[0][0] - self._clock(), 0.2))
            if time.monotonic() > end:
                return False
            time.sleep(wait or 0.01)

    def status(self) -> dict:
        with self._lock:
            return {"paused": self._paused, "queue": len(self._heap), "stats": dict(self.stats),
                    "likes_progress": self.likes_progress(), "issues": list(self.issues),
                    "gift_alert_seq": self._gift_alert_seq}
