"""Pruebas unitarias para app/tiktok_connection.py (sin necesitar internet ni LIVE real)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.tiktok_connection import (  # noqa: E402
    STATE_ERROR,
    STATE_OFFLINE,
    STATE_RECONNECTING,
    GiftStreakTracker,
    classify_error,
    map_comment_event,
    map_follow_event,
    map_like_event,
    map_share_event,
    normalize_username,
)


def _make_user(unique_id: str = "juan123", nickname: str = "Juan") -> SimpleNamespace:
    return SimpleNamespace(unique_id=unique_id, nickname=nickname, id=999)


def _make_common(msg_id: int = 0) -> SimpleNamespace:
    return SimpleNamespace(msg_id=msg_id)


def _make_gift(
    name: str = "Rose",
    gift_id: int = 5655,
    diamond_count: int = 1,
    streakable: bool = True,
    repeat_count: int = 1,
    streaking: bool = False,
    group_id: int = 1001,
    msg_id: int = 0,
    user: str = "ana",
) -> SimpleNamespace:
    gift = SimpleNamespace(name=name, id=gift_id, diamond_count=diamond_count, streakable=streakable)
    return SimpleNamespace(
        user=_make_user(user),
        common=_make_common(msg_id),
        gift=gift,
        gift_id=gift_id,
        repeat_count=repeat_count,
        streaking=streaking,
        repeat_end=0 if streaking else 1,
        group_id=group_id,
    )


class TestTikTokMapping(unittest.TestCase):
    def test_normalize_username(self) -> None:
        self.assertEqual(normalize_username("  @mi_usuario  "), "mi_usuario")
        self.assertEqual(normalize_username("@@sarvyz"), "sarvyz")

    def test_gift_streak_end_mode_ignores_intermediate(self) -> None:
        tracker = GiftStreakTracker(mode="end")
        self.assertIsNone(tracker.process(_make_gift(repeat_count=1, streaking=True, msg_id=10)))
        self.assertIsNone(tracker.process(_make_gift(repeat_count=2, streaking=True, msg_id=11)))
        self.assertIsNone(tracker.process(_make_gift(repeat_count=3, streaking=True, msg_id=12)))
        ev = tracker.process(_make_gift(repeat_count=3, streaking=False, msg_id=13))
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev.kind, "gift")
        self.assertEqual(ev.user, "ana")
        self.assertEqual(ev.gift_name, "Rose")
        self.assertEqual(ev.gift_id, 5655)
        self.assertEqual(ev.unit_coins, 1)
        self.assertEqual(ev.count, 3)
        self.assertEqual(ev.event_id, "13")

    def test_gift_non_streakable_fires_immediately(self) -> None:
        tracker = GiftStreakTracker(mode="end")
        ev = tracker.process(_make_gift(name="Lion", gift_id=99, diamond_count=29999, streakable=False, repeat_count=1, streaking=False))
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev.unit_coins, 29999)
        self.assertEqual(ev.count, 1)

    def test_gift_streak_incremental_mode_computes_deltas(self) -> None:
        now = [100.0]
        tracker = GiftStreakTracker(mode="incremental", clock=lambda: now[0])
        ev1 = tracker.process(_make_gift(repeat_count=1, streaking=True))
        ev2 = tracker.process(_make_gift(repeat_count=4, streaking=True))
        ev_dup = tracker.process(_make_gift(repeat_count=4, streaking=True))
        ev3 = tracker.process(_make_gift(repeat_count=5, streaking=False))
        self.assertEqual(ev1.count if ev1 else 0, 1)
        self.assertEqual(ev2.count if ev2 else 0, 3)
        self.assertIsNone(ev_dup)
        self.assertEqual(ev3.count if ev3 else 0, 1)

    def test_like_event(self) -> None:
        raw = SimpleNamespace(user=_make_user("pepe"), common=_make_common(77), count=15, total=1200)
        ev, total = map_like_event(raw)
        self.assertEqual(total, 1200)
        self.assertIsNotNone(ev)
        assert ev is not None
        self.assertEqual(ev.kind, "likes")
        self.assertEqual(ev.count, 15)
        self.assertEqual(ev.event_id, "77")

        empty = SimpleNamespace(user=_make_user("pepe"), common=_make_common(78), count=0, total=1200)
        ev_none, total2 = map_like_event(empty)
        self.assertIsNone(ev_none)
        self.assertEqual(total2, 1200)

    def test_follow_share_comment(self) -> None:
        f = map_follow_event(SimpleNamespace(user=_make_user("u1"), common=_make_common(1)))
        s = map_share_event(SimpleNamespace(user=_make_user("u2"), common=_make_common(2)))
        c = map_comment_event(SimpleNamespace(user=_make_user("u3"), common=_make_common(3), comment="  !panico  "))
        self.assertEqual((f.kind, f.user, f.event_id), ("follow", "u1", "1"))
        self.assertEqual((s.kind, s.user, s.event_id), ("share", "u2", "2"))
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual((c.kind, c.user, c.text, c.event_id), ("chat", "u3", "!panico", "3"))
        self.assertIsNone(map_comment_event(SimpleNamespace(user=_make_user("u3"), common=_make_common(4), comment="   ")))

    def test_classify_errors(self) -> None:
        class UserOfflineError(Exception):
            pass

        class UserNotFoundError(Exception):
            pass

        class SignAPIError(Exception):
            pass

        st, _, retry = classify_error(UserOfflineError("offline"))
        self.assertEqual((st, retry), (STATE_OFFLINE, True))
        st2, _, retry2 = classify_error(UserNotFoundError("not found"))
        self.assertEqual((st2, retry2), (STATE_ERROR, False))
        st3, _, retry3 = classify_error(SignAPIError("503"))
        self.assertEqual((st3, retry3), (STATE_RECONNECTING, True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
