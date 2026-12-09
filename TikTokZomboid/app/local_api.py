"""API HTTP+JSON local para conectar la interfaz C# WPF con el motor Python.

Usa solo la biblioteca estandar (ThreadingHTTPServer) para mantener CPU/RAM minimos.
Por defecto escucha en 127.0.0.1:8765 (con --host 0.0.0.0 puede usarse desde otra PC en LAN).
"""
from __future__ import annotations

import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .config_store import ConfigError
from .controller import AppController


def dispatch_request(
    controller: AppController,
    method: str,
    raw_path: str,
    body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Enrutador puro (facil de probar con unit tests sin abrir sockets)."""
    parsed = urlparse(raw_path)
    path = parsed.path.rstrip("/") or "/"
    qs = parse_qs(parsed.query)
    data = body if isinstance(body, dict) else {}

    try:
        if method == "GET":
            if path == "/api/health":
                return 200, {"ok": True, "service": "tiktok-zomboid-controller"}
            if path == "/api/status":
                return 200, controller.status()
            if path == "/api/presets":
                return 200, controller.get_presets()
            if path == "/api/rules":
                return 200, controller.get_rules()
            if path == "/api/gifts":
                return 200, controller.get_gifts()
            if path == "/api/settings":
                return 200, controller.get_settings()
            if path == "/api/server/logs":
                limit = int(qs.get("limit", ["120"])[0])
                return 200, {"lines": controller.server_logs(limit=limit)}
            return 404, {"ok": False, "error": f"Ruta no encontrada: {path}"}

        if method == "POST":
            if path == "/api/system/start":
                ok, msg = controller.start_all(
                    start_server=bool(data.get("start_server", True)),
                    start_tiktok=bool(data.get("start_tiktok", True)),
                    username=data.get("username"),
                )
                return (200 if ok else 409), {"ok": ok, "message": msg}
            if path == "/api/system/stop":
                ok, msg = controller.stop_all(stop_server=bool(data.get("stop_server", True)))
                return (200 if ok else 409), {"ok": ok, "message": msg}
            if path == "/api/server/start":
                ok, msg = controller.start_server()
                return (200 if ok else 400), {"ok": ok, "message": msg}
            if path == "/api/server/stop":
                ok, msg = controller.stop_server()
                return (200 if ok else 400), {"ok": ok, "message": msg}
            if path == "/api/tiktok/start":
                ok, msg = controller.start_tiktok(username=data.get("username"))
                return (200 if ok else 400), {"ok": ok, "message": msg}
            if path == "/api/tiktok/stop":
                ok, msg = controller.stop_tiktok()
                return 200, {"ok": ok, "message": msg}
            if path == "/api/queue/pause":
                controller.manager.pause()
                return 200, {"ok": True, "paused": True}
            if path == "/api/queue/resume":
                controller.manager.resume()
                return 200, {"ok": True, "paused": False}
            if path == "/api/queue/clear":
                cleared = controller.manager.clear_queue()
                return 200, {"ok": True, "cleared": cleared}
            if path == "/api/presets/test":
                preset = str(data.get("preset") or "")
                args = data.get("args") or {}
                if not preset or not isinstance(args, dict):
                    return 400, {"ok": False, "detail": "Falta 'preset' o 'args' invalido"}
                res = controller.test_preset(preset, args)
                return 200, res
            if path == "/api/config/reload":
                issues = controller.manager.reload_config()
                return 200, {"ok": True, "issues": issues}
            return 404, {"ok": False, "error": f"Ruta no encontrada: {path}"}

        if method == "PUT":
            if path == "/api/rules":
                rules_list = data.get("rules")
                if not isinstance(rules_list, list):
                    return 400, {"ok": False, "error": "Se esperaba {'rules': [...]}"}
                return 200, controller.save_rules(rules_list)
            if path == "/api/gifts":
                gifts_list = data.get("gifts")
                if not isinstance(gifts_list, list):
                    return 400, {"ok": False, "error": "Se esperaba {'gifts': [...]}"}
                return 200, controller.save_gifts(gifts_list)
            if path == "/api/settings":
                return 200, controller.save_settings(data)
            return 404, {"ok": False, "error": f"Ruta no encontrada: {path}"}

        return 405, {"ok": False, "error": f"Metodo no permitido: {method}"}
    except ConfigError as exc:
        return 400, {"ok": False, "error": str(exc)}
    except (ValueError, TypeError) as exc:
        return 400, {"ok": False, "error": str(exc)}
    except Exception as exc:
        logging.getLogger("ztc.api").exception("error procesando %s %s", method, path)
        return 500, {"ok": False, "error": f"Error interno: {exc}"}


def create_http_server(controller: AppController, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    log = logging.getLogger("ztc.api")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            log.debug("http %s - " + format, self.address_string(), *args)

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict[str, Any] | None:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            if length > 2_000_000:
                raise ValueError("Cuerpo JSON demasiado grande")
            raw = self.rfile.read(length)
            obj = json.loads(raw.decode("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError("El cuerpo debe ser un objeto JSON")
            return obj

        def _handle(self, method: str) -> None:
            try:
                body = self._read_json_body() if method in ("POST", "PUT") else None
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"JSON invalido: {exc}"})
                return
            code, payload = dispatch_request(controller, method, self.path, body)
            self._send_json(code, payload)

        def do_GET(self) -> None:
            self._handle("GET")

        def do_POST(self) -> None:
            self._handle("POST")

        def do_PUT(self) -> None:
            self._handle("PUT")

    server = ThreadingHTTPServer((host, int(port)), Handler)
    server.daemon_threads = True
    return server
