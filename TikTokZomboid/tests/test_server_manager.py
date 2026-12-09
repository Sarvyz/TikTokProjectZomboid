"""Pruebas unitarias para server/server_manager.py (ciclo de vida, latido del mod y RCON)."""
from __future__ import annotations

import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.zomboid_bridge import ZomboidBridge  # noqa: E402
from server.server_manager import (  # noqa: E402
    STATE_ERROR,
    STATE_RUNNING,
    STATE_STOPPED,
    ModHeartbeatMonitor,
    RconClient,
    RconError,
    ServerConfig,
    ServerManager,
)

# Subproceso Python minimo que imita la consola de Project Zomboid Dedicated Server
FAKE_SERVER_CODE = r"""
import sys, time
print("LOG  : General > Loading world...", flush=True)
time.sleep(0.05)
print("*** SERVER STARTED ****", flush=True)
saved = False
for line in sys.stdin:
    cmd = line.strip()
    if cmd == "save":
        saved = True
        print("World saved.", flush=True)
    elif cmd == "quit":
        print(f"Quit received (saved={saved}).", flush=True)
        sys.exit(0)
"""

FAKE_OOM_CODE = r"""
import sys
print("java.lang.OutOfMemoryError: Java heap space", flush=True)
sys.exit(1)
"""


class _FakeRconSocket:
    """Simula un servidor Source RCON en memoria (sin abrir puertos TCP)."""

    def __init__(self, password: str) -> None:
        self.password = password
        self.authed = False
        self._inbuf = bytearray()
        self._outbuf = bytearray()
        self.closed = False

    def settimeout(self, _: float) -> None:
        pass

    def close(self) -> None:
        self.closed = True

    def sendall(self, data: bytes) -> None:
        self._inbuf.extend(data)
        while len(self._inbuf) >= 4:
            (size,) = struct.unpack("<i", self._inbuf[:4])
            if len(self._inbuf) < 4 + size:
                break
            payload = bytes(self._inbuf[4 : 4 + size])
            del self._inbuf[: 4 + size]
            rid, ptype = struct.unpack("<ii", payload[:8])
            body = payload[8:-2].decode("utf-8", errors="replace")
            if ptype == 3:  # AUTH
                empty = b"\x00\x00"
                # Source RCON suele enviar primero RESPONSE_VALUE vacio y luego AUTH_RESPONSE
                self._outbuf.extend(struct.pack("<iii", len(empty) + 8, rid, 0) + empty)
                if body == self.password:
                    self.authed = True
                    self._outbuf.extend(struct.pack("<iii", len(empty) + 8, rid, 2) + empty)
                else:
                    self._outbuf.extend(struct.pack("<iii", len(empty) + 8, -1, 2) + empty)
            elif ptype == 2 and self.authed:  # EXECCOMMAND
                resp = f"ok:{body}".encode("utf-8") + b"\x00\x00"
                self._outbuf.extend(struct.pack("<iii", len(resp) + 8, rid, 0) + resp)

    def recv(self, n: int) -> bytes:
        chunk = bytes(self._outbuf[:n])
        del self._outbuf[:n]
        return chunk


class TestServerManager(unittest.TestCase):
    def test_start_ready_and_clean_stop(self) -> None:
        seen_states: list[str] = []
        mgr = ServerManager(
            ServerConfig(server_name="ztc_test", stop_timeout_s=5.0),
            on_status=lambda s: seen_states.append(s["state"]),
            command_override=[sys.executable, "-u", "-c", FAKE_SERVER_CODE],
        )
        self.assertTrue(mgr.start())
        self.assertTrue(mgr.wait_until_ready(timeout_s=5.0))
        self.assertEqual(mgr.status(include_mod=False)["state"], STATE_RUNNING)
        self.assertTrue(mgr.is_running())

        self.assertTrue(mgr.stop(timeout_s=5.0))
        self.assertFalse(mgr.is_running())
        self.assertEqual(mgr.status(include_mod=False)["state"], STATE_STOPPED)
        self.assertTrue(any("Quit received (saved=True)." in ln for ln in mgr.output_lines))
        self.assertIn(STATE_RUNNING, seen_states)

    def test_detects_oom_error_on_crash(self) -> None:
        mgr = ServerManager(
            ServerConfig(server_name="ztc_oom"),
            command_override=[sys.executable, "-u", "-c", FAKE_OOM_CODE],
        )
        self.assertTrue(mgr.start())
        self.assertFalse(mgr.wait_until_ready(timeout_s=5.0))
        time.sleep(0.1)
        st = mgr.status(include_mod=False)
        self.assertEqual(st["state"], STATE_ERROR)
        self.assertIn("RAM", st["last_error"])

    def test_mod_heartbeat_monitor(self) -> None:
        now = [100.0]
        with tempfile.TemporaryDirectory() as tmp:
            bridge = ZomboidBridge(tmp)
            mon = ModHeartbeatMonitor(bridge, stale_after_s=10.0, clock=lambda: now[0])

            self.assertEqual(mon.poll()["state"], "no_ack")

            bridge.ack_path.write_text("ZTC1\nboot\t111\nsession\t\nhb\t1\nlast\t0\n", encoding="ascii")
            self.assertEqual(mon.poll()["state"], "checking")

            now[0] += 2.0
            bridge.ack_path.write_text("ZTC1\nboot\t111\nsession\t\nhb\t2\nlast\t0\n", encoding="ascii")
            s = mon.poll()
            self.assertTrue(s["alive"])
            self.assertEqual(s["state"], "responding")

            now[0] += 15.0
            s2 = mon.poll()
            self.assertFalse(s2["alive"])
            self.assertEqual(s2["state"], "stale")

    def test_rcon_client_auth_and_command(self) -> None:
        from unittest.mock import patch

        with patch("server.server_manager.socket.create_connection", side_effect=lambda *a, **kw: _FakeRconSocket("secret123")):
            with RconClient("127.0.0.1", 27015, "secret123", timeout=2.0) as rc:
                self.assertEqual(rc.command("players"), "ok:players")
                self.assertEqual(rc.command("save"), "ok:save")

            with self.assertRaises(RconError):
                with RconClient("127.0.0.1", 27015, "wrong", timeout=2.0):
                    pass

            with self.assertRaises(RconError):
                with RconClient("127.0.0.1", 27015, "", timeout=2.0):
                    pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
