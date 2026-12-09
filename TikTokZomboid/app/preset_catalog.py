"""Catalogo de presets publicado por el mod (ZTC_manifest.txt) y validacion de argumentos.

El mod es la unica fuente de verdad: si anades un preset en Lua, aparece aqui
automaticamente la proxima vez que arranque el servidor.

Formato del manifiesto (campos separados por tabulador, texto escapado con %XX):
    ZTC1
    boot<TAB><id>
    version<TAB><texto>
    preset<TAB><nombre><TAB><server|client><TAB><descripcion><TAB><ejemplo>
    arg<TAB><preset><TAB><nombre><TAB><tipo><TAB><defecto><TAB><min><TAB><max><TAB><descripcion>
"""
from __future__ import annotations

import re
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

PROTOCOL = "ZTC1"
_PCT_RE = re.compile(r"%([0-9A-Fa-f]{2})")


def _unescape(text: str) -> str:
    return _PCT_RE.sub(lambda m: chr(int(m.group(1), 16)), text)


def _num(text: str) -> float | None:
    if text == "":
        return None
    try:
        return float(text)
    except ValueError:
        return None


class ValidationError(ValueError):
    """Orden rechazada antes de enviarla al juego."""


@dataclass(frozen=True)
class ArgSpec:
    name: str
    type: str                      # int | float | bool | string
    default: str | None            # None = obligatorio
    min: float | None
    max: float | None
    description: str

    @property
    def required(self) -> bool:
        return self.default is None


@dataclass
class PresetSpec:
    name: str
    where: str                     # server | client
    description: str
    example: str
    args: list[ArgSpec] = field(default_factory=list)

    def arg(self, name: str) -> ArgSpec | None:
        return next((a for a in self.args if a.name == name), None)


def _coerce(spec: ArgSpec, value: object) -> object:
    label = f"'{spec.name}'"
    if spec.type in ("int", "float"):
        if isinstance(value, bool):
            raise ValidationError(f"{label} debe ser numerico")
        try:
            num = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ValidationError(f"{label} debe ser numerico (recibido {value!r})") from None
        if num != num:
            raise ValidationError(f"{label} no es un numero valido")
        if spec.type == "int":
            if num != int(num):
                raise ValidationError(f"{label} debe ser entero (recibido {value!r})")
            result: object = int(num)
        else:
            result = num
        if spec.min is not None and num < spec.min:
            raise ValidationError(f"{label} = {value} es menor que el minimo {spec.min:g}")
        if spec.max is not None and num > spec.max:
            raise ValidationError(f"{label} = {value} supera el maximo {spec.max:g}")
        return result
    if spec.type == "bool":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("true", "1", "yes", "si"):
            return True
        if text in ("false", "0", "no"):
            return False
        raise ValidationError(f"{label} debe ser true/false (recibido {value!r})")
    text = str(value)
    if spec.max is not None and len(text) > spec.max:
        raise ValidationError(f"{label} supera {spec.max:g} caracteres")
    return text


class PresetCatalog:
    def __init__(self, presets: dict[str, PresetSpec], boot: str = "", version: str = "") -> None:
        self.presets = presets
        self.boot = boot
        self.version = version

    # ------------------------------------------------------------------ carga
    @classmethod
    def parse(cls, text: str) -> "PresetCatalog | None":
        lines = text.splitlines()
        if not lines or lines[0].strip() != PROTOCOL:
            return None
        presets: dict[str, PresetSpec] = {}
        boot = version = ""
        for line in lines[1:]:
            f = line.split("\t")
            if f[0] == "boot" and len(f) >= 2:
                boot = f[1]
            elif f[0] == "version" and len(f) >= 2:
                version = f[1]
            elif f[0] == "preset" and len(f) >= 5:
                presets[f[1]] = PresetSpec(f[1], f[2], _unescape(f[3]), _unescape(f[4]))
            elif f[0] == "arg" and len(f) >= 8 and f[1] in presets:
                default = _unescape(f[4])
                presets[f[1]].args.append(ArgSpec(
                    name=f[2], type=f[3],
                    default=default if default != "" else None,
                    min=_num(f[5]), max=_num(f[6]),
                    description=_unescape(f[7]),
                ))
        return cls(presets, boot, version)

    @classmethod
    def load(cls, path: str | Path) -> "PresetCatalog | None":
        try:
            text = Path(path).read_text(encoding="ascii", errors="replace")
        except OSError:
            return None
        return cls.parse(text)

    # ------------------------------------------------------------- validacion
    def validate(self, preset: str, args: dict[str, object] | None = None) -> dict[str, object]:
        """Devuelve los argumentos tipados (con los valores por defecto aplicados).

        Lanza ValidationError si el preset no existe, falta un argumento obligatorio,
        sobra un argumento o algun valor esta fuera de rango. Solo se aceptan presets
        publicados por el mod.
        """
        spec = self.presets.get(preset)
        if spec is None:
            raise ValidationError(f"Preset desconocido: {preset!r}")
        args = dict(args or {})
        known = {a.name for a in spec.args}
        extra = sorted(set(args) - known)
        if extra:
            raise ValidationError(f"Argumentos desconocidos para {preset}: {', '.join(extra)}")
        out: dict[str, object] = {}
        for a in spec.args:
            if a.name in args and args[a.name] != "":
                out[a.name] = _coerce(a, args[a.name])
            elif a.default is None:
                raise ValidationError(f"Falta el argumento obligatorio '{a.name}' de {preset}")
            else:
                out[a.name] = _coerce(a, a.default)
        return out


    # ------------------------------------------------------------------ cache JSON
    def to_json(self) -> dict:
        return {"boot": self.boot, "version": self.version,
                "presets": {n: asdict(p) for n, p in self.presets.items()}}

    @classmethod
    def from_json(cls, doc: dict) -> "PresetCatalog":
        presets: dict[str, PresetSpec] = {}
        for name, p in (doc.get("presets") or {}).items():
            args = [ArgSpec(a["name"], a["type"], a.get("default"), a.get("min"), a.get("max"), a.get("description", ""))
                    for a in p.get("args", [])]
            presets[name] = PresetSpec(p["name"], p["where"], p.get("description", ""), p.get("example", ""), args)
        return cls(presets, doc.get("boot", ""), doc.get("version", ""))


class CatalogProvider:
    """Entrega el catalogo de presets mas reciente.

    Lee ZTC_manifest.txt (lo escribe el mod al arrancar el servidor) y lo copia a una cache JSON.
    Si el manifiesto no esta disponible usa la cache, para poder validar reglas sin el juego abierto.
    """

    def __init__(self, manifest_path: str | Path, cache_path: str | Path | None = None) -> None:
        self.manifest_path = Path(manifest_path)
        self.cache_path = Path(cache_path) if cache_path else None
        self._catalog: PresetCatalog | None = None
        self._mtime: float | None = None
        self.source = "ninguno"      # juego | cache | ninguno

    def get(self) -> PresetCatalog | None:
        try:
            mtime = self.manifest_path.stat().st_mtime
        except OSError:
            mtime = None
        if mtime is not None and mtime != self._mtime:
            fresh = PresetCatalog.load(self.manifest_path)
            if fresh is not None and fresh.presets:
                self._catalog, self._mtime, self.source = fresh, mtime, "juego"
                self._write_cache(fresh)
        if self._catalog is None and self.cache_path and self.cache_path.exists():
            try:
                self._catalog = PresetCatalog.from_json(json.loads(self.cache_path.read_text(encoding="utf-8")))
                self.source = "cache"
            except (OSError, ValueError, KeyError):
                pass
        return self._catalog

    def _write_cache(self, catalog: PresetCatalog) -> None:
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(catalog.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.cache_path)
        except OSError:
            pass
