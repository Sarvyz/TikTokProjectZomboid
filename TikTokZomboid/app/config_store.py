"""Configuracion persistente en JSON (settings, reglas, regalos y estado).

Archivos (carpeta config/):
  settings.json  ajustes generales, limites de la cola y presupuestos
  rules.json     reglas: que evento dispara que presets
  gifts.json     catalogo de regalos con su coste de referencia en monedas
  state.json     estado entre ejecuciones (acumulador de likes); lo gestiona la app

Escritura atomica (archivo temporal + os.replace) y copia .bak de la version anterior,
para que un corte de luz o un cierre brusco no deje un JSON a medias.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_DIR = PROJECT_DIR / "config"
DEFAULT_LOGS_DIR = PROJECT_DIR / "logs"


class ConfigError(Exception):
    """Archivo de configuracion ilegible o invalido."""


DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "tiktok_username": "",
    "lua_dir": "",
    "pz_server_dir": r"C:\Program Files (x86)\Steam\steamapps\common\Project Zomboid Dedicated Server",
    "server_name": "ztc",
    "queue": {
        "max_size": 200,        # ordenes pendientes maximas; las que sobren se descartan
        "min_gap_s": 1.0,       # pausa minima entre dos ordenes enviadas al juego
        "ack_timeout_s": 15.0,  # espera maxima de la confirmacion del mod
        "dedupe_ttl_s": 120.0,  # tiempo durante el que se recuerdan los eventos ya vistos
        "max_defer_s": 30.0,    # tiempo maximo que una orden puede esperar por un presupuesto agotado
    },
    "preset_cooldowns_s": {"spawn_horde": 10, "kill_player": 30},
    "budgets": [
        {"name": "zombis", "presets": ["spawn_zombie", "spawn_horde", "spawn_runner"], "arg": "quantity", "max": 60, "window_s": 60},
    ],
    "likes": {"max_fires_per_batch": 10},
    "tiktok": {
        "streak_mode": "end",         # end = actua al terminar la racha con la cantidad final; incremental = por paso
        "reconnect": True,
        "offline_retry_s": 15.0,
        "reconnect_min_s": 5.0,
        "reconnect_max_s": 30.0,
    },
    "server": {
        "heap": "4g",
        "admin_password": "CambiaEstaClave123",
        "rcon_host": "127.0.0.1",
        "rcon_port": 27015,
        "rcon_password": "",
        "start_timeout_s": 180.0,
        "stop_timeout_s": 30.0,
        "show_console": False,
    },
    "donation_alerts": {
        "enabled": True,
        "min_coins": 1,
        "say_in_game": True,
        "sound_enabled": True,
        "sound_file": "",
        "sound_volume": 0.85,
        "template_single": "Muchas gracias {user} por {article} {gift}!",
        "template_multi": "Muchas gracias {user} por {count}x {gift}!",
    },
}

DEFAULT_RULES: dict[str, Any] = {
    "version": 1,
    "_help": (
        "Cada regla: trigger (gift|likes|follow|share|chat) -> actions (lista de presets con argumentos). "
        "count_mode para regalos en racha: once (una vez), repeat (repite N veces hasta count_max) o "
        "scale (multiplica el argumento count_arg por N hasta count_max). enabled=false desactiva la regla. "
        "Valida los cambios con: py -3.11 tools\\rules_cli.py validate"
    ),
    "rules": [
        {
            "id": "rosa_pierde_objeto", "name": "Rosa: pierde un objeto al azar", "enabled": True,
            "trigger": {"type": "gift", "gift": ["Rose"]},
            "actions": [{"preset": "remove_random_item", "args": {"quantity": 1}}],
            "count_mode": "repeat", "count_max": 5,
        },
        {
            "id": "dona_disparo", "name": "Dona: disparo cerca del jugador", "enabled": True,
            "trigger": {"type": "gift", "gift": ["Doughnut", "Donut", "Dona"]},
            "actions": [{"preset": "gunshot", "args": {}}],
        },
        {
            "id": "100_monedas_ropa", "name": "Regalo de 100-499 monedas: se quita la ropa", "enabled": True,
            "trigger": {"type": "gift", "min_coins": 100, "max_coins": 499},
            "actions": [{"preset": "remove_clothing", "args": {}}],
        },
        {
            "id": "500_monedas_inventario", "name": "Regalo de 500+ monedas: inventario vacio", "enabled": True,
            "trigger": {"type": "gift", "min_coins": 500},
            "actions": [{"preset": "clear_inventory", "args": {}}],
        },
        {
            "id": "likes_zombi", "name": "Cada 100 likes: aparece un zombi", "enabled": True,
            "trigger": {"type": "likes", "every": 100},
            "actions": [{"preset": "spawn_zombie", "args": {"quantity": 1}}],
        },
        {
            "id": "follow_hambre", "name": "Nuevo seguidor: sube el hambre", "enabled": True,
            "trigger": {"type": "follow"},
            "actions": [{"preset": "increase_hunger", "args": {"amount": 10}}],
        },
        {
            "id": "share_alarma", "name": "Compartir el LIVE: alarma de coche", "enabled": True,
            "trigger": {"type": "share"},
            "actions": [{"preset": "car_alarm", "args": {"radius": 60}}],
        },
        {
            "id": "chat_panico", "name": "Ejemplo desactivado: '!panico' en el chat", "enabled": False,
            "trigger": {"type": "chat", "contains": ["!panico"]},
            "actions": [{"preset": "increase_panic", "args": {"amount": 30}}],
            "cooldown_s": 20,
        },
        {
            "id": "ejemplo_corredores", "name": "Ejemplo desactivado: regalo de 50-99 monedas -> corredores", "enabled": False,
            "trigger": {"type": "gift", "min_coins": 50, "max_coins": 99},
            "actions": [{"preset": "spawn_runner", "args": {"quantity": 3}}],
        },
        {
            "id": "ejemplo_curar", "name": "Ejemplo desactivado: '!curar' en el chat", "enabled": False,
            "trigger": {"type": "chat", "contains": ["!curar"]},
            "actions": [{"preset": "heal_character", "args": {}}],
            "cooldown_s": 60,
        },
        {
            "id": "ejemplo_kit", "name": "Ejemplo desactivado: '!kit' en el chat -> fusil, municion y armadura", "enabled": False,
            "trigger": {"type": "chat", "contains": ["!kit"]},
            "actions": [{"preset": "give_loadout", "args": {"weapon": "Base.AssaultRifle", "ammo_count": 60}}],
            "cooldown_s": 120,
        },
        {
            "id": "ejemplo_alarma_casa", "name": "Ejemplo desactivado: '!alarma' en el chat -> alarma de la casa", "enabled": False,
            "trigger": {"type": "chat", "contains": ["!alarma"]},
            "actions": [{"preset": "house_alarm", "args": {"radius": 20}}],
            "cooldown_s": 30,
        },
        {
            "id": "ejemplo_matar_jugador", "name": "Ejemplo desactivado: regalo enorme -> muerte (exige confirm=true)", "enabled": False,
            "trigger": {"type": "gift", "min_coins": 5000},
            "actions": [{"preset": "kill_player", "args": {"confirm": True}}],
        },
    ],
}

DEFAULT_GIFTS: dict[str, Any] = {
    "version": 1,
    "_help": (
        "Coste de referencia en monedas de cada regalo. Las reglas con min_coins/max_coins usan este valor "
        "(si el regalo no esta aqui se usa el que informa TikTok). 'aliases' = otros nombres del mismo regalo "
        "(el nombre depende del idioma). Los valores de ejemplo son editables."
    ),
    "gifts": [
        {"name": "Rose", "id": None, "coins": 1, "aliases": []},
        {"name": "Heart Me", "id": None, "coins": 1, "aliases": []},
        {"name": "GG", "id": None, "coins": 1, "aliases": []},
        {"name": "Ice Cream Cone", "id": None, "coins": 1, "aliases": []},
        {"name": "TikTok", "id": None, "coins": 1, "aliases": []},
        {"name": "Finger Heart", "id": None, "coins": 5, "aliases": []},
        {"name": "Rosa", "id": None, "coins": 10, "aliases": []},
        {"name": "Perfume", "id": None, "coins": 20, "aliases": []},
        {"name": "Doughnut", "id": None, "coins": 30, "aliases": ["Donut", "Dona"]},
        {"name": "Paper Crane", "id": None, "coins": 99, "aliases": []},
        {"name": "Cap", "id": None, "coins": 99, "aliases": []},
        {"name": "Hat and Mustache", "id": None, "coins": 99, "aliases": []},
        {"name": "Confetti", "id": None, "coins": 100, "aliases": []},
        {"name": "Hand Heart", "id": None, "coins": 100, "aliases": ["Hand Hearts"]},
        {"name": "Sunglasses", "id": None, "coins": 199, "aliases": []},
        {"name": "Corgi", "id": None, "coins": 299, "aliases": []},
        {"name": "Money Gun", "id": None, "coins": 500, "aliases": []},
        {"name": "Swan", "id": None, "coins": 699, "aliases": ["Cisne"]},
        {"name": "Galaxy", "id": None, "coins": 1000, "aliases": []},
        {"name": "Lion", "id": None, "coins": 29999, "aliases": []},
        {"name": "TikTok Universe", "id": None, "coins": 44999, "aliases": []},
    ],
}

DEFAULT_STATE: dict[str, Any] = {"version": 1, "likes_total": 0, "likes_remainders": {}}


def deep_merge(base: dict, override: dict) -> dict:
    """Devuelve base con los valores de override encima (recursivo para diccionarios)."""
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_json(path: Path) -> Any:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise ConfigError(f"No se pudo leer {path}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"JSON invalido en {path} (linea {exc.lineno}, columna {exc.colno}): {exc.msg}") from exc


def save_json(path: Path, data: Any, backup: bool = True) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if backup and path.exists():
        try:
            shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
        except OSError:
            pass
    last: Exception | None = None
    for _ in range(20):  # en Windows el reemplazo falla si otro programa tiene el archivo abierto
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:
            last = exc
            time.sleep(0.05)
    raise ConfigError(f"No se pudo guardar {path}: {last}")


class ConfigStore:
    def __init__(self, config_dir: str | Path | None = None) -> None:
        self.dir = Path(config_dir) if config_dir else DEFAULT_CONFIG_DIR
        self.settings_path = self.dir / "settings.json"
        self.rules_path = self.dir / "rules.json"
        self.gifts_path = self.dir / "gifts.json"
        self.state_path = self.dir / "state.json"
        self.catalog_cache_path = self.dir / "presets_cache.json"

    def ensure_defaults(self) -> list[str]:
        """Crea los archivos que falten con sus valores por defecto. Devuelve los creados."""
        created = []
        for path, data in ((self.settings_path, DEFAULT_SETTINGS), (self.rules_path, DEFAULT_RULES),
                           (self.gifts_path, DEFAULT_GIFTS), (self.state_path, DEFAULT_STATE)):
            if not path.exists():
                save_json(path, data, backup=False)
                created.append(path.name)
        return created

    def load_settings(self) -> dict:
        try:
            doc = load_json(self.settings_path)
        except FileNotFoundError:
            return copy.deepcopy(DEFAULT_SETTINGS)
        if not isinstance(doc, dict):
            raise ConfigError(f"{self.settings_path} debe contener un objeto JSON")
        return deep_merge(DEFAULT_SETTINGS, doc)

    def save_settings(self, settings: dict) -> None:
        save_json(self.settings_path, settings)

    def load_rules_doc(self) -> dict:
        try:
            doc = load_json(self.rules_path)
        except FileNotFoundError:
            return copy.deepcopy(DEFAULT_RULES)
        if not isinstance(doc, dict) or not isinstance(doc.get("rules", []), list):
            raise ConfigError(f"{self.rules_path} debe ser un objeto con la lista 'rules'")
        return doc

    def save_rules_doc(self, doc: dict) -> None:
        save_json(self.rules_path, doc)

    def load_gifts_doc(self) -> dict:
        try:
            doc = load_json(self.gifts_path)
        except FileNotFoundError:
            return copy.deepcopy(DEFAULT_GIFTS)
        if not isinstance(doc, dict) or not isinstance(doc.get("gifts", []), list):
            raise ConfigError(f"{self.gifts_path} debe ser un objeto con la lista 'gifts'")
        return doc

    def save_gifts_doc(self, doc: dict) -> None:
        save_json(self.gifts_path, doc)

    def load_state(self) -> dict:
        try:
            doc = load_json(self.state_path)
        except FileNotFoundError:
            return copy.deepcopy(DEFAULT_STATE)
        except ConfigError:
            return copy.deepcopy(DEFAULT_STATE)   # el estado es prescindible: no bloquea el arranque
        return deep_merge(DEFAULT_STATE, doc) if isinstance(doc, dict) else copy.deepcopy(DEFAULT_STATE)

    def save_state(self, state: dict) -> None:
        save_json(self.state_path, state, backup=False)
