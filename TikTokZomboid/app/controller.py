"""Controlador central de la aplicacion (orquesta servidor, mod, cola y TikTok LIVE).

Pensado para ser usado tanto desde la API local (para la interfaz C# WPF) como
desde futuras herramientas CLI, manteniendo toda la logica de negocio en Python.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from server.server_manager import (
    STATE_RUNNING as SRV_RUNNING,
    STATE_STOPPED as SRV_STOPPED,
    ServerConfig,
    ServerManager,
)

from .config_store import ConfigError, ConfigStore
from .event_manager import EventManager
from .preset_catalog import CatalogProvider, PresetCatalog, ValidationError
from .rules import GiftCatalog, parse_rules, validate_against_catalog
from .tiktok_connection import (
    STATE_DISCONNECTED as TK_DISCONNECTED,
    TikTokConfig,
    TikTokConnection,
    normalize_username,
)
from .zomboid_bridge import ZomboidBridge


class AppController:
    """Fachada thread-safe de todo TikTok Zomboid Controller."""

    def __init__(self, config_dir: str | None = None, lua_dir: str | None = None) -> None:
        self.log = logging.getLogger("ztc.controller")
        self.store = ConfigStore(config_dir)
        self.store.ensure_defaults()
        self._lua_dir_override = lua_dir

        settings = self.store.load_settings()
        effective_lua = lua_dir or settings.get("lua_dir") or None
        self.bridge = ZomboidBridge(effective_lua)
        self.provider = CatalogProvider(self.bridge.manifest_path, self.store.catalog_cache_path)
        self.manager = EventManager(self.store, self.bridge, self.provider)
        self.server = ServerManager(ServerConfig.from_settings(settings), bridge=self.bridge)

        self._lock = threading.RLock()
        self._tiktok: TikTokConnection | None = None
        self._system_busy = False
        self._system_message = "Listo"
        self._orchestrator_thread: threading.Thread | None = None

    # ------------------------------------------------------------ estado global
    def status(self) -> dict[str, Any]:
        with self._lock:
            tk_status = (
                self._tiktok.status()
                if self._tiktok is not None
                else {
                    "state": TK_DISCONNECTED,
                    "username": normalize_username(str(self.manager.settings.get("tiktok_username", ""))),
                    "room_id": None,
                    "detail": "Desconectado",
                    "reconnect_attempt": 0,
                    "room_likes_total": 0,
                    "events_received": 0,
                    "connected_since": None,
                    "running": False,
                }
            )
            busy = self._system_busy
            sys_msg = self._system_message

        srv_status = self.server.status(include_mod=True)
        mgr_status = self.manager.status()
        catalog = self.provider.get()
        history = list(self.manager.history)[-100:]
        pending = self.manager.pending()

        return {
            "system": {"busy": busy, "message": sys_msg},
            "server": srv_status,
            "mod": srv_status.get("mod", {"alive": False, "state": "unknown", "boot": "", "heartbeat": -1, "age_s": None}),
            "tiktok": tk_status,
            "manager": mgr_status,
            "pending": pending,
            "history": history,
            "catalog_info": {
                "count": len(catalog.presets) if catalog else 0,
                "source": self.provider.source,
                "version": catalog.version if catalog else "",
            },
        }

    def server_logs(self, limit: int = 120) -> list[str]:
        lines = list(self.server.output_lines)
        return lines[-max(1, min(limit, 300)) :]

    # ------------------------------------------------------------ servidor dedicado
    def start_server(self) -> tuple[bool, str]:
        self._refresh_server_config()
        if self.server.is_running():
            return True, "El servidor ya esta en marcha"
        ok = self.server.start()
        st = self.server.status(include_mod=False)
        return ok, st["detail"]

    def stop_server(self) -> tuple[bool, str]:
        if not self.server.is_running():
            return True, "El servidor ya estaba detenido"
        ok = self.server.stop()
        return ok, "Servidor detenido limpiamente" if ok else "No se pudo detener el servidor"

    def _refresh_server_config(self) -> None:
        settings = self.store.load_settings()
        self.server.config = ServerConfig.from_settings(settings)

    # ------------------------------------------------------------ TikTok LIVE
    def start_tiktok(self, username: str | None = None) -> tuple[bool, str]:
        settings = self.store.load_settings()
        user = normalize_username(username if username is not None else str(settings.get("tiktok_username", "")))
        if not user:
            return False, "Falta indicar el usuario de TikTok"

        # Guardar el usuario actualizado en settings.json para comodidad del usuario
        if user != normalize_username(str(settings.get("tiktok_username", ""))):
            settings["tiktok_username"] = user
            self.store.save_settings(settings)
            self.manager.reload_config()

        tk_cfg = settings.get("tiktok", {})
        cfg = TikTokConfig(
            username=user,
            streak_mode=str(tk_cfg.get("streak_mode", "end")),
            reconnect=bool(tk_cfg.get("reconnect", True)),
            offline_retry_s=float(tk_cfg.get("offline_retry_s", 15.0)),
            reconnect_min_s=float(tk_cfg.get("reconnect_min_s", 5.0)),
            reconnect_max_s=float(tk_cfg.get("reconnect_max_s", 30.0)),
        )
        with self._lock:
            if self._tiktok is not None:
                self._tiktok.stop(timeout=4.0)
            self.manager.start()
            self._tiktok = TikTokConnection(cfg, on_event=self.manager.handle_event)
            self._tiktok.start()
        return True, f"Conectando a @{user}..."

    def stop_tiktok(self) -> tuple[bool, str]:
        with self._lock:
            tk = self._tiktok
            self._tiktok = None
        if tk is not None:
            tk.stop(timeout=5.0)
        return True, "TikTok desconectado"

    # ------------------------------------------------------------ iniciar / detener todo
    def start_all(self, start_server: bool = True, start_tiktok: bool = True, username: str | None = None) -> tuple[bool, str]:
        """Inicia todo el sistema en un hilo de coordinacion (no bloquea la llamada HTTP)."""
        with self._lock:
            if self._system_busy:
                return False, "Ya hay una operacion de inicio/detencion en curso"
            self._system_busy = True
            self._system_message = "Iniciando sistema..."

        def _worker() -> None:
            try:
                self.manager.start()
                if start_server and not self.server.is_running():
                    with self._lock:
                        self._system_message = "Arrancando servidor de Project Zomboid..."
                    ok, msg = self.start_server()
                    if not ok:
                        with self._lock:
                            self._system_message = f"Error al arrancar servidor: {msg}"
                        return
                    with self._lock:
                        self._system_message = "Esperando a que el servidor termine de cargar..."
                    ready = self.server.wait_until_ready()
                    if not ready:
                        st = self.server.status(include_mod=False)
                        with self._lock:
                            self._system_message = f"El servidor no llego a estar listo: {st['detail']}"
                        return

                if start_tiktok:
                    with self._lock:
                        self._system_message = "Conectando a TikTok LIVE..."
                    ok_tk, msg_tk = self.start_tiktok(username=username)
                    with self._lock:
                        self._system_message = "Sistema activo" if ok_tk else f"Servidor listo; TikTok: {msg_tk}"
                else:
                    with self._lock:
                        self._system_message = "Servidor y cola activos"
            except Exception as exc:
                self.log.exception("error en start_all")
                with self._lock:
                    self._system_message = f"Error inesperado: {exc}"
            finally:
                with self._lock:
                    self._system_busy = False

        t = threading.Thread(target=_worker, name="ztc-start-all", daemon=True)
        self._orchestrator_thread = t
        t.start()
        return True, "Iniciando sistema en segundo plano..."

    def stop_all(self, stop_server: bool = True) -> tuple[bool, str]:
        """Detiene TikTok, cola y (opcionalmente) el servidor limpiamente en segundo plano."""
        with self._lock:
            if self._system_busy:
                return False, "Ya hay una operacion de inicio/detencion en curso"
            self._system_busy = True
            self._system_message = "Deteniendo sistema..."

        def _worker() -> None:
            try:
                with self._lock:
                    self._system_message = "Desconectando TikTok LIVE..."
                self.stop_tiktok()
                self.manager.stop(timeout=4.0)
                try:
                    self.bridge.close()
                except OSError:
                    pass
                if stop_server and self.server.is_running():
                    with self._lock:
                        self._system_message = "Guardando mundo y cerrando servidor..."
                    self.stop_server()
                with self._lock:
                    self._system_message = "Sistema detenido"
            except Exception as exc:
                self.log.exception("error en stop_all")
                with self._lock:
                    self._system_message = f"Error al detener: {exc}"
            finally:
                with self._lock:
                    self._system_busy = False

        t = threading.Thread(target=_worker, name="ztc-stop-all", daemon=True)
        self._orchestrator_thread = t
        t.start()
        return True, "Deteniendo sistema..."

    def shutdown_sync(self) -> None:
        """Apagado sincrono al cerrar el proceso backend."""
        self.stop_tiktok()
        self.manager.stop(timeout=4.0)
        try:
            self.bridge.close()
        except OSError:
            pass
        if self.server.is_running():
            self.stop_server()

    # ------------------------------------------------------------ presets
    def get_presets(self) -> dict[str, Any]:
        catalog: PresetCatalog | None = self.provider.get()
        if catalog is None:
            return {"source": self.provider.source, "version": "", "boot": "", "presets": []}
        items = []
        for spec in sorted(catalog.presets.values(), key=lambda p: p.name):
            items.append(
                {
                    "name": spec.name,
                    "where": spec.where,
                    "description": spec.description,
                    "example": spec.example,
                    "args": [
                        {
                            "name": a.name,
                            "type": a.type,
                            "default": a.default,
                            "required": a.required,
                            "min": a.min,
                            "max": a.max,
                            "description": a.description,
                        }
                        for a in spec.args
                    ],
                }
            )
        return {"source": self.provider.source, "version": catalog.version, "boot": catalog.boot, "presets": items}

    def test_preset(self, preset: str, args: dict[str, Any] | None = None, timeout_s: float = 15.0) -> dict[str, Any]:
        catalog = self.provider.get()
        if catalog is None:
            return {"ok": False, "status": "error", "detail": "Catalogo de presets no disponible (arranca el servidor una vez)"}
        try:
            typed = catalog.validate(preset, args or {})
        except ValidationError as exc:
            return {"ok": False, "status": "rejected", "detail": str(exc)}

        started = time.monotonic()
        try:
            seq = self.bridge.send(preset, typed)
            result = self.bridge.wait_for(seq, timeout=timeout_s)
            if result is None:
                self.bridge.acknowledge(seq)
                return {
                    "ok": False,
                    "status": "timeout",
                    "detail": "Sin confirmacion del mod (comprueba que el servidor y tu partida estan abiertos)",
                    "latency_s": round(time.monotonic() - started, 2),
                }
            return {
                "ok": result.status == "ok",
                "status": result.status,
                "detail": result.detail,
                "args": typed,
                "latency_s": round(time.monotonic() - started, 2),
            }
        except Exception as exc:
            self.log.exception("test_preset fallo para %s", preset)
            return {"ok": False, "status": "error", "detail": str(exc)}

    # ------------------------------------------------------------ reglas / regalos / ajustes
    def get_rules(self) -> dict[str, Any]:
        doc = self.store.load_rules_doc()
        rules, notes = parse_rules(doc)
        catalog = self.provider.get()
        validate_against_catalog(rules, catalog)
        enriched = []
        for r in rules:
            item = r.to_dict()
            item["active"] = r.active
            item["problems"] = r.problems + r.catalog_problems
            enriched.append(item)
        return {"version": doc.get("version", 1), "rules": enriched, "notes": notes}

    def save_rules(self, rules_list: list[dict[str, Any]]) -> dict[str, Any]:
        if not isinstance(rules_list, list):
            raise ConfigError("'rules' debe ser una lista")
        existing = self.store.load_rules_doc()
        doc = {"version": existing.get("version", 1), "rules": rules_list}
        if "_help" in existing:
            doc["_help"] = existing["_help"]
        # Validar antes y despues de guardar
        parsed, notes = parse_rules(doc)
        validate_against_catalog(parsed, self.provider.get())
        self.store.save_rules_doc(doc)
        issues = self.manager.reload_config()
        return {
            "ok": True,
            "count": len(parsed),
            "active": sum(1 for r in parsed if r.active),
            "issues": issues,
            "notes": notes,
        }

    def get_gifts(self) -> dict[str, Any]:
        doc = self.store.load_gifts_doc()
        _, issues = GiftCatalog.from_doc(doc)
        return {"version": doc.get("version", 1), "gifts": doc.get("gifts", []), "issues": issues}

    def save_gifts(self, gifts_list: list[dict[str, Any]]) -> dict[str, Any]:
        if not isinstance(gifts_list, list):
            raise ConfigError("'gifts' debe ser una lista")
        existing = self.store.load_gifts_doc()
        doc = {"version": existing.get("version", 1), "gifts": gifts_list}
        if "_help" in existing:
            doc["_help"] = existing["_help"]
        _, gift_issues = GiftCatalog.from_doc(doc)
        self.store.save_gifts_doc(doc)
        self.manager.reload_config()
        return {"ok": True, "count": len(gifts_list), "issues": gift_issues}

    def get_settings(self) -> dict[str, Any]:
        return self.store.load_settings()

    def save_settings(self, new_settings: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(new_settings, dict):
            raise ConfigError("settings debe ser un objeto JSON")
        self.store.save_settings(new_settings)
        self._refresh_server_config()
        issues = self.manager.reload_config()
        return {"ok": True, "issues": issues, "settings": self.store.load_settings()}
