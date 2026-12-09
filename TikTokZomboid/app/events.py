"""Evento normalizado: lo unico que el motor de reglas conoce de TikTok.

El modulo de TikTok (Etapa 5) traduce los eventos de la libreria a este formato; asi el motor no
depende de ninguna libreria concreta y se puede probar con eventos simulados.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

EVENT_KINDS = ("gift", "likes", "follow", "share", "chat")


@dataclass
class Event:
    kind: str                       # gift | likes | follow | share | chat
    user: str = ""
    event_id: str | None = None     # identificador unico del evento (si TikTok lo da)
    timestamp: float = field(default_factory=time.time)
    gift_name: str = ""
    gift_id: int | None = None
    unit_coins: int = 0             # monedas de UNA unidad del regalo segun TikTok
    count: int = 1                  # regalos: cantidad final (racha terminada); likes: incremento
    text: str = ""                  # chat

    def __post_init__(self) -> None:
        if self.kind not in EVENT_KINDS:
            raise ValueError(f"Tipo de evento desconocido: {self.kind!r} (validos: {', '.join(EVENT_KINDS)})")
        self.count = max(0, int(self.count))

    @classmethod
    def from_dict(cls, data: dict) -> "Event":
        allowed = {"kind", "user", "event_id", "timestamp", "gift_name", "gift_id", "unit_coins", "count", "text"}
        extra = set(data) - allowed
        if extra:
            raise ValueError(f"Campos desconocidos en el evento: {', '.join(sorted(extra))}")
        clean = dict(data)
        if clean.get("event_id") is not None:
            clean["event_id"] = str(clean["event_id"])
        return cls(**clean)

    def dedupe_key(self) -> str | None:
        """Clave para detectar duplicados. None = no se deduplica (p. ej. likes sin identificador)."""
        if self.event_id:
            return f"id:{self.kind}:{self.event_id}"
        if self.kind == "likes":
            return None
        return f"fp:{self.kind}|{self.user}|{self.gift_name}|{self.count}|{self.text}|{int(self.timestamp // 2)}"

    def describe(self) -> str:
        who = self.user or "?"
        if self.kind == "gift":
            gid = f", id={self.gift_id}" if self.gift_id is not None else ""
            return f"{who} envio {self.count}x {self.gift_name or '?'} ({self.unit_coins} monedas c/u{gid})"
        if self.kind == "likes":
            return f"{who} dio {self.count} likes"
        if self.kind == "follow":
            return f"{who} empezo a seguirte"
        if self.kind == "share":
            return f"{who} compartio el LIVE"
        return f"{who}: {self.text}"
