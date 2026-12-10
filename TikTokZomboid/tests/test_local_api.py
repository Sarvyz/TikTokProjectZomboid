"""Pruebas unitarias de AppController y el enrutador HTTP de app/local_api.py."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.controller import AppController  # noqa: E402
from app.local_api import dispatch_request  # noqa: E402
from app.zomboid_bridge import AckResult  # noqa: E402

SAMPLE_MANIFEST = """ZTC1
boot\t123456
version\t0.4.2-etapa4c
preset\tspawn_zombie\tserver\tGenera zombis cerca del jugador.\tspawn_zombie quantity=3 radius=20
arg\tspawn_zombie\tquantity\tint\t1\t1\t50\tCantidad de zombis.
arg\tspawn_zombie\tradius\tint\t20\t5\t60\tRadio en casillas.
preset\tmessage\tclient\tMuestra un mensaje.\tmessage text=Hola
arg\tmessage\ttext\tstring\t\t\t120\tTexto a mostrar.
"""


class TestLocalApi(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.cfg_dir = base / "config"
        self.lua_dir = base / "lua"
        self.lua_dir.mkdir(parents=True)
        (self.lua_dir / "ZTC_manifest.txt").write_text(SAMPLE_MANIFEST, encoding="ascii")
        self.ctrl = AppController(config_dir=str(self.cfg_dir), lua_dir=str(self.lua_dir))

    def tearDown(self) -> None:
        self.ctrl.shutdown_sync()
        self._tmp.cleanup()

    def test_health_status_and_presets(self) -> None:
        code, body = dispatch_request(self.ctrl, "GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])

        code, presets = dispatch_request(self.ctrl, "GET", "/api/presets")
        self.assertEqual(code, 200)
        self.assertEqual(len(presets["presets"]), 2)
        names = [p["name"] for p in presets["presets"]]
        self.assertEqual(names, ["message", "spawn_zombie"])

        code, status = dispatch_request(self.ctrl, "GET", "/api/status")
        self.assertEqual(code, 200)
        self.assertEqual(status["catalog_info"]["count"], 2)
        self.assertIn("server", status)
        self.assertIn("tiktok", status)
        self.assertIn("manager", status)

    def test_rules_gifts_and_settings_crud(self) -> None:
        new_rules = [
            {
                "id": "likes_test",
                "name": "Likes -> Zombi",
                "enabled": True,
                "trigger": {"type": "likes", "every": 50},
                "actions": [{"preset": "spawn_zombie", "args": {"quantity": 2}}],
            }
        ]
        code, res = dispatch_request(self.ctrl, "PUT", "/api/rules", {"rules": new_rules})
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(res["active"], 1)
        self.assertEqual(res["issues"], [])

        code, fetched = dispatch_request(self.ctrl, "GET", "/api/rules")
        self.assertEqual(code, 200)
        self.assertEqual(len(fetched["rules"]), 1)
        self.assertTrue(fetched["rules"][0]["active"])

        code, gres = dispatch_request(
            self.ctrl, "PUT", "/api/gifts", {"gifts": [{"name": "Rose", "coins": 1, "aliases": ["Rosa"]}]}
        )
        self.assertEqual(code, 200)
        self.assertEqual(gres["count"], 1)

        code, settings = dispatch_request(self.ctrl, "GET", "/api/settings")
        self.assertEqual(code, 200)
        settings["tiktok_username"] = "mi_canal"
        code, sres = dispatch_request(self.ctrl, "PUT", "/api/settings", settings)
        self.assertEqual(code, 200)
        self.assertEqual(sres["settings"]["tiktok_username"], "mi_canal")

    def test_preset_test_validation_and_execution(self) -> None:
        # Rechaza argumento fuera de rango antes de tocar el juego
        code, bad = dispatch_request(
            self.ctrl, "POST", "/api/presets/test", {"preset": "spawn_zombie", "args": {"quantity": 999}}
        )
        self.assertEqual(code, 200)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["status"], "rejected")

        # Simula respuesta inmediata del mod
        self.ctrl.bridge.send = lambda preset, args: 1  # type: ignore[method-assign]
        self.ctrl.bridge.wait_for = lambda seq, timeout=15.0: AckResult(seq, "ok", "spawned_2_of_2")  # type: ignore[method-assign]
        code, good = dispatch_request(
            self.ctrl, "POST", "/api/presets/test", {"preset": "spawn_zombie", "args": {"quantity": 2}}
        )
        self.assertEqual(code, 200)
        self.assertTrue(good["ok"])
        self.assertEqual(good["detail"], "spawned_2_of_2")

    def test_queue_controls_and_404(self) -> None:
        code, p = dispatch_request(self.ctrl, "POST", "/api/queue/pause")
        self.assertEqual((code, p["paused"]), (200, True))
        code, r = dispatch_request(self.ctrl, "POST", "/api/queue/resume")
        self.assertEqual((code, r["paused"]), (200, False))
        code, c = dispatch_request(self.ctrl, "POST", "/api/queue/clear")
        self.assertEqual((code, c["cleared"]), (200, 0))
        code, nf = dispatch_request(self.ctrl, "GET", "/api/no-existe")
        self.assertEqual(code, 404)
        self.assertFalse(nf["ok"])

    def test_donation_thanks_message_and_alert_seq(self) -> None:
        from app.events import Event

        before = self.ctrl.manager.status()["gift_alert_seq"]
        ev = Event(kind="gift", user="carlos", event_id="g1", gift_name="Swan", unit_coins=699, count=1)
        self.ctrl.manager.handle_event(ev)
        after = self.ctrl.manager.status()["gift_alert_seq"]
        self.assertEqual(after, before + 1)
        pending = self.ctrl.manager.pending()
        msgs = [j for j in pending if j["preset"] == "message"]
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["args"]["text"], "Muchas gracias carlos por el Cisne!")

        ev2 = Event(kind="gift", user="ana", event_id="g2", gift_name="Rose", unit_coins=1, count=3)
        self.ctrl.manager.handle_event(ev2)
        msgs2 = [j for j in self.ctrl.manager.pending() if j["preset"] == "message"]
        self.assertTrue(any(m["args"]["text"] == "Muchas gracias ana por 3x Rosa!" for m in msgs2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
