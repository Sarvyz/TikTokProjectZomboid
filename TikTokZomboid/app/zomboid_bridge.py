"""Puente Python -> mod de Project Zomboid mediante archivos (Etapa 2).

Protocolo ZTC1 (texto, campos separados por tabulador):

  ZTC_commands.txt  (Python escribe, el mod lee)
      ZTC1
      session<TAB><id>
      cmd<TAB><seq><TAB><preset><TAB>clave=valor<TAB>clave=valor

  ZTC_manifest.txt  (el mod escribe el catalogo de presets; ver preset_catalog.py)
  ZTC_ack.txt       (el mod escribe, Python lee)
      ZTC1
      boot<TAB><id>
      session<TAB><id>
      hb<TAB><contador>
      last<TAB><seq>
      res<TAB><seq><TAB><estado><TAB><detalle>

Python escribe el archivo de ordenes de forma atomica (temporal + os.replace).
Las ordenes se retiran del archivo solo cuando el mod las confirma.
"""
from __future__ import annotations

import os
import re
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path

PROTOCOL = "ZTC1"
COMMANDS_FILE = "ZTC_commands.txt"
ACK_FILE = "ZTC_ack.txt"
MANIFEST_FILE = "ZTC_manifest.txt"
_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


def default_lua_dir() -> Path:
    return Path.home() / "Zomboid" / "Lua"


def _escape(value: object) -> str:
    """Convierte a ASCII y escapa los caracteres del protocolo.

    Limitacion de la Etapa 2: los caracteres no ASCII se eliminan (acentos
    incluidos tras normalizar). Se estudiara el soporte Unicode mas adelante.
    """
    if isinstance(value, bool):
        value = "true" if value else "false"
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
    out = []
    for ch in text:
        if ch in "%\t\r\n":
            out.append(f"%{ord(ch):02X}")
        elif ord(ch) < 32 or ord(ch) == 127:
            continue
        else:
            out.append(ch)
    return "".join(out)


@dataclass
class AckResult:
    seq: int
    status: str
    detail: str


@dataclass
class AckState:
    boot: str = ""
    session: str = ""
    heartbeat: int = -1
    last_seq: int = 0
    results: dict[int, AckResult] = field(default_factory=dict)


def parse_ack(text: str) -> AckState | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != PROTOCOL:
        return None  # vacio o escritura a medias
    ack = AckState()
    for line in lines[1:]:
        f = line.split("\t")
        try:
            if f[0] == "boot" and len(f) >= 2:
                ack.boot = f[1]
            elif f[0] == "session" and len(f) >= 2:
                ack.session = f[1]
            elif f[0] == "hb" and len(f) >= 2:
                ack.heartbeat = int(f[1])
            elif f[0] == "last" and len(f) >= 2:
                ack.last_seq = int(f[1])
            elif f[0] == "res" and len(f) >= 4:
                seq = int(f[1])
                ack.results[seq] = AckResult(seq, f[2], f[3])
        except ValueError:
            continue
    return ack


class ZomboidBridge:
    def __init__(self, lua_dir: str | Path | None = None) -> None:
        self.lua_dir = Path(lua_dir) if lua_dir else default_lua_dir()
        self.commands_path = self.lua_dir / COMMANDS_FILE
        self.ack_path = self.lua_dir / ACK_FILE
        self.manifest_path = self.lua_dir / MANIFEST_FILE
        self.session = uuid.uuid4().hex[:8]
        self._lock = threading.RLock()
        self._seq = 0
        self._pending: dict[int, tuple[str, dict[str, object]]] = {}

    # ------------------------------------------------------------------ envio
    def send(self, preset: str, args: dict[str, object] | None = None) -> int:
        if not _NAME_RE.match(preset):
            raise ValueError(f"Nombre de preset invalido: {preset!r}")
        args = args or {}
        for key in args:
            if not _NAME_RE.match(key):
                raise ValueError(f"Nombre de argumento invalido: {key!r}")
        with self._lock:
            self._seq += 1
            self._pending[self._seq] = (preset, dict(args))
            self._write_commands()
            return self._seq

    def acknowledge(self, seq: int) -> None:
        with self._lock:
            if self._pending.pop(seq, None) is not None:
                self._write_commands()

    def close(self) -> None:
        with self._lock:
            self._pending.clear()
            self._write_commands()

    def _build_text(self) -> str:
        lines = [PROTOCOL, f"session\t{self.session}"]
        for seq, (preset, args) in sorted(self._pending.items()):
            fields = ["cmd", str(seq), preset] + [f"{k}={_escape(v)}" for k, v in args.items()]
            lines.append("\t".join(fields))
        return "\n".join(lines) + "\n"

    def _write_commands(self) -> None:
        self.lua_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.commands_path.with_name(f"{self.commands_path.stem}.{threading.get_ident()}.tmp")
        payload = self._build_text()
        last_error: Exception | None = None
        for _ in range(25):  # en Windows el reemplazo o apertura falla si el juego tiene el archivo abierto
            try:
                with open(tmp, "w", encoding="ascii", newline="\n") as fh:
                    fh.write(payload)
                os.replace(tmp, self.commands_path)
                return
            except PermissionError as exc:
                last_error = exc
                time.sleep(0.05)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise OSError(f"No se pudo escribir {self.commands_path}: {last_error}")

    # ------------------------------------------------------------- confirmacion
    def read_ack(self) -> AckState | None:
        try:
            text = self.ack_path.read_text(encoding="ascii", errors="replace")
        except OSError:
            return None
        return parse_ack(text)

    def wait_for(self, seq: int, timeout: float = 10.0, interval: float = 0.2) -> AckResult | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ack = self.read_ack()
            if ack and ack.session == self.session and seq in ack.results:
                self.acknowledge(seq)
                return ack.results[seq]
            time.sleep(interval)
        return None

    def check_alive(self, timeout: float = 10.0, interval: float = 0.5) -> tuple[bool, AckState | None]:
        """El mod esta vivo si su contador de latido cambia durante la espera."""
        first = self.read_ack()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(interval)
            now = self.read_ack()
            if now is None:
                continue
            if first is None or now.heartbeat != first.heartbeat or now.boot != first.boot:
                return True, now
        return False, first
