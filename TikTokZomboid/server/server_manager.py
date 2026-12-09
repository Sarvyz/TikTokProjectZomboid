"""Gestor del servidor dedicado local de Project Zomboid (Seccion 8.2).

Responsabilidades:
  * Arrancar el servidor dedicado lanzando directamente jre64\\bin\\java.exe con los
    mismos argumentos verificados en ZTC_StartServer.bat (sin ventana de consola si
    show_console=False, para integrarse limpiamente en la app Tkinter).
  * Leer la salida del servidor en un hilo, detectar '*** SERVER STARTED ****' y
    errores de arranque (p. ej. falta de memoria o puerto ocupado).
  * Apagar limpiamente enviando 'save' y 'quit' por la consola (stdin) o por RCON
    (protocolo Source RCON TCP, puerto 27015) antes de forzar el cierre.
  * Vigilar el latido del mod en ZTC_ack.txt sin bloquear la interfaz.
"""
from __future__ import annotations

import logging
import os
import socket
import struct
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from app.zomboid_bridge import AckState, ZomboidBridge

SERVER_STARTED_MARKER = "*** SERVER STARTED ****"

STATE_STOPPED = "stopped"
STATE_STARTING = "starting"
STATE_RUNNING = "running"
STATE_STOPPING = "stopping"
STATE_ERROR = "error"

# Tipos de paquete del protocolo Source RCON (Valve / Project Zomboid)
_RCON_AUTH = 3
_RCON_AUTH_RESPONSE = 2
_RCON_EXECCOMMAND = 2
_RCON_RESPONSE_VALUE = 0


class RconError(Exception):
    """Error de conexion o autenticacion RCON."""


class RconClient:
    """Cliente minimo del protocolo Source RCON (solo biblioteca estandar)."""

    def __init__(self, host: str = "127.0.0.1", port: int = 27015, password: str = "", timeout: float = 4.0) -> None:
        self.host = host
        self.port = int(port)
        self.password = password
        self.timeout = float(timeout)
        self._sock: socket.socket | None = None
        self._req_id = 0

    def __enter__(self) -> "RconClient":
        self.connect()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def _send_packet(self, req_id: int, ptype: int, body: str) -> None:
        assert self._sock is not None
        payload = body.encode("utf-8") + b"\x00\x00"
        packet = struct.pack("<iii", len(payload) + 8, req_id, ptype) + payload
        self._sock.sendall(packet)

    def _recv_exact(self, n: int) -> bytes:
        assert self._sock is not None
        chunks = bytearray()
        while len(chunks) < n:
            part = self._sock.recv(n - len(chunks))
            if not part:
                raise RconError("Conexion RCON cerrada por el servidor")
            chunks.extend(part)
        return bytes(chunks)

    def _recv_packet(self) -> tuple[int, int, str]:
        raw_len = self._recv_exact(4)
        (size,) = struct.unpack("<i", raw_len)
        if size < 10 or size > 65536:
            raise RconError(f"Tamano de paquete RCON invalido: {size}")
        data = self._recv_exact(size)
        req_id, ptype = struct.unpack("<ii", data[:8])
        body = data[8:-2].decode("utf-8", errors="replace")
        return req_id, ptype, body

    def connect(self) -> None:
        if not self.password:
            raise RconError("RCONPassword esta vacia (configura RCONPassword en ztc.ini o usa cierre por consola)")
        try:
            sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
            sock.settimeout(self.timeout)
            self._sock = sock
        except OSError as exc:
            raise RconError(f"No se pudo conectar a RCON {self.host}:{self.port}: {exc}") from exc

        auth_id = self._next_id()
        self._send_packet(auth_id, _RCON_AUTH, self.password)
        # Algunos servidores envian un RESPONSE_VALUE vacio antes de AUTH_RESPONSE
        for _ in range(3):
            rid, ptype, _ = self._recv_packet()
            if ptype == _RCON_AUTH_RESPONSE:
                if rid == -1 or rid != auth_id:
                    self.close()
                    raise RconError("Autenticacion RCON rechazada (clave incorrecta)")
                return
        self.close()
        raise RconError("El servidor no devolvio respuesta de autenticacion RCON")

    def command(self, text: str) -> str:
        if self._sock is None:
            raise RconError("Cliente RCON no conectado")
        req_id = self._next_id()
        self._send_packet(req_id, _RCON_EXECCOMMAND, text)
        rid, _, body = self._recv_packet()
        if rid != req_id:
            raise RconError(f"Respuesta RCON inesperada (id={rid}, esperado={req_id})")
        return body

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None


def probe_tcp_port(host: str, port: int, timeout: float = 0.5) -> bool:
    """Comprueba si un puerto TCP local esta aceptando conexiones (p. ej. RCON 27015)."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


class ModHeartbeatMonitor:
    """Rastrea sin bloquear si el mod Lua actualiza el latido de ZTC_ack.txt."""

    def __init__(self, bridge: ZomboidBridge, stale_after_s: float = 12.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.bridge = bridge
        self.stale_after_s = stale_after_s
        self._clock = clock
        self._last_boot: str = ""
        self._last_hb: int = -1
        self._last_change: float | None = None
        self._initial_seen = False

    def poll(self) -> dict[str, Any]:
        """Lee ZTC_ack.txt una vez y devuelve el estado actual del mod."""
        now = self._clock()
        ack: AckState | None = self.bridge.read_ack()
        if ack is None:
            return {"alive": False, "state": "no_ack", "boot": "", "heartbeat": -1, "age_s": None}

        if not self._initial_seen:
            self._initial_seen = True
            self._last_boot = ack.boot
            self._last_hb = ack.heartbeat
            # Aun no sabemos si es de un arranque viejo o actual hasta ver un cambio
            return {"alive": False, "state": "checking", "boot": ack.boot, "heartbeat": ack.heartbeat, "age_s": None}

        if ack.heartbeat != self._last_hb or ack.boot != self._last_boot:
            self._last_boot = ack.boot
            self._last_hb = ack.heartbeat
            self._last_change = now

        if self._last_change is None:
            return {"alive": False, "state": "stale", "boot": ack.boot, "heartbeat": ack.heartbeat, "age_s": None}

        age = max(0.0, now - self._last_change)
        alive = age <= self.stale_after_s
        return {
            "alive": alive,
            "state": "responding" if alive else "stale",
            "boot": ack.boot,
            "heartbeat": ack.heartbeat,
            "age_s": round(age, 1),
        }


@dataclass
class ServerConfig:
    pz_server_dir: str = r"C:\Program Files (x86)\Steam\steamapps\common\Project Zomboid Dedicated Server"
    server_name: str = "ztc"
    admin_password: str = "CambiaEstaClave123"
    heap: str = "4g"
    rcon_host: str = "127.0.0.1"
    rcon_port: int = 27015
    rcon_password: str = ""
    start_timeout_s: float = 180.0
    stop_timeout_s: float = 30.0
    show_console: bool = False

    @classmethod
    def from_settings(cls, settings: dict[str, Any]) -> "ServerConfig":
        srv = settings.get("server", {}) if isinstance(settings.get("server"), dict) else {}
        return cls(
            pz_server_dir=str(settings.get("pz_server_dir") or cls.pz_server_dir),
            server_name=str(settings.get("server_name") or cls.server_name),
            admin_password=str(srv.get("admin_password") or cls.admin_password),
            heap=str(srv.get("heap") or cls.heap),
            rcon_host=str(srv.get("rcon_host") or cls.rcon_host),
            rcon_port=int(srv.get("rcon_port") or cls.rcon_port),
            rcon_password=str(srv.get("rcon_password") or ""),
            start_timeout_s=float(srv.get("start_timeout_s", cls.start_timeout_s)),
            stop_timeout_s=float(srv.get("stop_timeout_s", cls.stop_timeout_s)),
            show_console=bool(srv.get("show_console", False)),
        )

    def build_command(self) -> tuple[list[str], Path]:
        """Construye el comando exacto de java.exe (equivalente a ZTC_StartServer.bat)."""
        server_dir = Path(self.pz_server_dir)
        java_exe = server_dir / "jre64" / "bin" / "java.exe"
        cmd = [
            str(java_exe),
            "-Djava.awt.headless=true",
            "-Dzomboid.steam=1",
            "-Dzomboid.znetlog=1",
            "-XX:+UseZGC",
            "-XX:-CreateCoredumpOnCrash",
            "-XX:-OmitStackTraceInFastThrow",
            f"-Xms{self.heap}",
            f"-Xmx{self.heap}",
            "-Djava.library.path=natives/;natives/win64/;.",
            "-cp",
            "java/;java/projectzomboid.jar",
            "zombie.network.GameServer",
            "-statistic",
            "0",
            "-servername",
            self.server_name,
            "-adminpassword",
            self.admin_password,
        ]
        return cmd, server_dir


_ERROR_PATTERNS = (
    ("OutOfMemoryError", "El servidor se quedo sin memoria RAM (reduce 'heap' en settings.json)"),
    ("Address already in use", "El puerto del servidor ya esta ocupado (hay otro servidor abierto?)"),
    ("BindException", "No se pudo abrir el puerto del servidor (ya esta en uso)"),
    ("Could not find or load main class", "No se encontro projectzomboid.jar en la carpeta del servidor"),
    ("Invalid maximum heap size", "Valor de memoria 'heap' invalido (usa ej. 4g o 6g)"),
)


class ServerManager:
    """Inicia, supervisa y detiene limpiamente el servidor dedicado de Project Zomboid."""

    def __init__(
        self,
        config: ServerConfig,
        bridge: ZomboidBridge | None = None,
        on_status: Callable[[dict[str, Any]], None] | None = None,
        on_log: Callable[[str], None] | None = None,
        command_override: list[str] | None = None,
        cwd_override: Path | None = None,
    ) -> None:
        self.config = config
        self._bridge = bridge
        self._hb = ModHeartbeatMonitor(bridge) if bridge is not None else None
        self._on_status = on_status
        self._on_log = on_log
        self._command_override = command_override
        self._cwd_override = cwd_override
        self.log = logging.getLogger("ztc.server")

        self._lock = threading.RLock()
        self._ready_event = threading.Event()
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._state = STATE_STOPPED
        self._detail = "Servidor detenido"
        self._last_error = ""
        self._started_at: float | None = None
        self._exit_code: int | None = None
        self._stopping = False
        self.output_lines: deque[str] = deque(maxlen=300)

    # ------------------------------------------------------------ estado
    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def status(self, include_mod: bool = True) -> dict[str, Any]:
        with self._lock:
            pid = self._proc.pid if self._proc is not None and self._proc.poll() is None else None
            snap: dict[str, Any] = {
                "state": self._state,
                "detail": self._detail,
                "last_error": self._last_error,
                "pid": pid,
                "server_name": self.config.server_name,
                "started_at": self._started_at,
                "exit_code": self._exit_code,
            }
        if include_mod and self._hb is not None:
            snap["mod"] = self._hb.poll()
        return snap

    def _set_status(self, state: str, detail: str, **extra: Any) -> None:
        with self._lock:
            self._state = state
            self._detail = detail
            for k, v in extra.items():
                setattr(self, f"_{k}", v)
            snap = self.status(include_mod=False)
        self.log.info("server [%s]: %s", state, detail)
        if self._on_status:
            try:
                self._on_status(snap)
            except Exception:
                self.log.exception("on_status de ServerManager fallo")

    # ------------------------------------------------------------ arranque
    def start(self) -> bool:
        """Arranca el servidor en segundo plano. Devuelve True si se lanzo el proceso."""
        with self._lock:
            if self.is_running():
                return True
            self._stopping = False
            self._ready_event.clear()
            self._exit_code = None
            self._last_error = ""
            self.output_lines.clear()

            if self._command_override is not None:
                cmd = list(self._command_override)
                cwd = self._cwd_override or Path.cwd()
            else:
                cmd, cwd = self.config.build_command()
                java_exe = Path(cmd[0])
                if not cwd.exists():
                    self._set_status(STATE_ERROR, f"No existe la carpeta del servidor: {cwd}", last_error=f"Ruta no encontrada: {cwd}")
                    return False
                if not java_exe.exists():
                    self._set_status(STATE_ERROR, f"No se encontro java.exe en {java_exe}", last_error=f"Falta {java_exe}")
                    return False

            creationflags = 0
            if os.name == "nt" and not self.config.show_console:
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            try:
                self._proc = subprocess.Popen(
                    cmd,
                    cwd=str(cwd),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=creationflags,
                )
            except OSError as exc:
                self._set_status(STATE_ERROR, f"No se pudo arrancar el servidor: {exc}", last_error=str(exc))
                return False

            self._started_at = time.time()
            self._set_status(STATE_STARTING, f"Iniciando servidor '{self.config.server_name}' (PID {self._proc.pid})...")
            self._reader_thread = threading.Thread(target=self._read_output, name="ztc-server-out", daemon=True)
            self._reader_thread.start()
            return True

    def wait_until_ready(self, timeout_s: float | None = None) -> bool:
        """Espera hasta ver '*** SERVER STARTED ****' o hasta que el proceso termine."""
        limit = self.config.start_timeout_s if timeout_s is None else float(timeout_s)
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if self._ready_event.wait(timeout=0.25):
                return self._state == STATE_RUNNING
            if not self.is_running():
                return False
        return self._state == STATE_RUNNING

    # ------------------------------------------------------------ comandos y parada
    def send_console_command(self, command: str) -> bool:
        """Envia una orden directa a la consola (stdin) del proceso del servidor."""
        with self._lock:
            proc = self._proc
            if proc is None or proc.poll() is not None or proc.stdin is None:
                return False
            try:
                proc.stdin.write(command.strip() + "\n")
                proc.stdin.flush()
                self.log.info("server stdin -> %s", command.strip())
                return True
            except OSError as exc:
                self.log.warning("no se pudo escribir en stdin del servidor: %s", exc)
                return False

    def send_rcon_command(self, command: str) -> str:
        """Envia un comando por RCON (requiere RCONPassword en ztc.ini)."""
        with RconClient(self.config.rcon_host, self.config.rcon_port, self.config.rcon_password) as client:
            return client.command(command)

    def stop(self, timeout_s: float | None = None) -> bool:
        """Apaga el servidor limpiamente (save + quit por consola o RCON). Devuelve True si se detuvo."""
        wait_limit = self.config.stop_timeout_s if timeout_s is None else float(timeout_s)
        with self._lock:
            proc = self._proc
            if proc is None or proc.poll() is not None:
                self._state = STATE_STOPPED
                self._detail = "Servidor detenido"
                return True
            self._stopping = True
            self._set_status(STATE_STOPPING, "Guardando mundo y cerrando servidor...")

        # 1) Intentar cierre limpio por consola directa (funciona incluso sin RCONPassword)
        sent = self.send_console_command("save")
        if sent:
            time.sleep(1.5)
            self.send_console_command("quit")
        elif self.config.rcon_password:
            # 2) Fallback por RCON si esta configurado
            try:
                with RconClient(self.config.rcon_host, self.config.rcon_port, self.config.rcon_password) as rc:
                    rc.command("save")
                    time.sleep(1.5)
                    rc.command("quit")
            except RconError as exc:
                self.log.warning("fallo cierre por RCON: %s", exc)

        # Esperar salida limpia
        try:
            proc.wait(timeout=wait_limit)
        except subprocess.TimeoutExpired:
            self.log.warning("el servidor no cerro tras %.0fs; enviando terminate()", wait_limit)
            try:
                proc.terminate()
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                self.log.warning("forzando kill() del servidor")
                proc.kill()
                proc.wait(timeout=5.0)

        reader = self._reader_thread
        if reader and reader.is_alive() and reader is not threading.current_thread():
            reader.join(timeout=3.0)
        return proc.poll() is not None

    # ------------------------------------------------------------ lector stdout
    def _read_output(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            for raw in proc.stdout:
                line = raw.rstrip("\r\n")
                self.output_lines.append(line)
                if self._on_log:
                    try:
                        self._on_log(line)
                    except Exception:
                        pass

                if SERVER_STARTED_MARKER in line and not self._stopping:
                    self._set_status(STATE_RUNNING, "Servidor listo (*** SERVER STARTED ****)")
                    self._ready_event.set()
                    continue

                for pattern, friendly in _ERROR_PATTERNS:
                    if pattern in line:
                        with self._lock:
                            self._last_error = friendly
                        self.log.error("error detectado en servidor: %s (%s)", friendly, line[:160])
                        break
        except Exception:
            self.log.exception("error leyendo la salida del servidor")
        finally:
            code = proc.wait()
            for stream in (proc.stdin, proc.stdout):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
            with self._lock:
                self._exit_code = code
                was_stopping = self._stopping
                last_err = self._last_error
                was_running = self._state == STATE_RUNNING
            self._ready_event.set()
            if was_stopping or code == 0:
                self._set_status(STATE_STOPPED, "Servidor detenido limpiamente", started_at=None)
            else:
                detail = last_err or (
                    f"El servidor se cerro inesperadamente (codigo {code})"
                    if was_running
                    else f"El servidor fallo al arrancar (codigo {code})"
                )
                self._set_status(STATE_ERROR, detail, last_error=detail, started_at=None)
