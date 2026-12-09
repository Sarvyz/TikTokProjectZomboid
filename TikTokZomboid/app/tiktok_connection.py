"""Conexion a TikTok LIVE aislada en un solo modulo (Etapa 5).

Responsabilidades:
  * Encapsular TikTokLive (verificado con TikTokLive==7.0.1) para que el resto de
    la aplicacion solo trabaje con objetos Event normalizados (app/events.py).
  * Gestionar rachas de regalos: por defecto ("end") espera a que termine la racha
    y emite un unico Event con la cantidad final; modo opcional "incremental".
  * Ejecutar el bucle asyncio en un hilo propio (seguro para Tkinter / CLI).
  * Reconectar automaticamente ante desconexiones o cuando el LIVE aun no ha empezado.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from .events import Event

STREAK_MODES = ("end", "incremental")

# Estados posibles de la conexion (pensados para CLI y la interfaz Tkinter)
STATE_DISCONNECTED = "disconnected"
STATE_CONNECTING = "connecting"
STATE_CONNECTED = "connected"
STATE_RECONNECTING = "reconnecting"
STATE_OFFLINE = "offline"
STATE_ERROR = "error"


def normalize_username(username: str) -> str:
    """Limpia espacios y '@' inicial del nombre de usuario de TikTok."""
    return username.strip().lstrip("@").strip()


def _extract_user(ev: Any) -> str:
    user = getattr(ev, "user", None)
    if user is None:
        return ""
    for attr in ("unique_id", "username", "nickname", "nick_name"):
        val = getattr(user, attr, None)
        if val:
            return str(val)
    uid = getattr(user, "id", None)
    return str(uid) if uid else ""


def _extract_msg_id(ev: Any) -> str | None:
    common = getattr(ev, "common", None)
    msg_id = getattr(common, "msg_id", None) if common is not None else None
    if msg_id:
        try:
            if int(msg_id) > 0:
                return str(msg_id)
        except (TypeError, ValueError):
            return str(msg_id)
    return None


class GiftStreakTracker:
    """Traduce eventos crudos de regalo (GiftEvent) a Event evitando duplicar rachas.

    Modos:
      * "end" (defecto): ignora los eventos intermedios mientras streaking=True y
        emite un solo Event con repeat_count final al terminar la racha.
      * "incremental": emite la diferencia (delta) cada vez que sube repeat_count
        durante la racha; limpia el estado cuando termina o expira por TTL.
    """

    def __init__(self, mode: str = "end", ttl_s: float = 120.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if mode not in STREAK_MODES:
            raise ValueError(f"streak_mode invalido: {mode!r} (validos: {', '.join(STREAK_MODES)})")
        self.mode = mode
        self.ttl_s = ttl_s
        self._clock = clock
        # clave de racha -> (ultimo repeat_count emitido, expiracion)
        self._progress: dict[str, tuple[int, float]] = {}

    def _cleanup(self, now: float) -> None:
        expired = [k for k, (_, exp) in self._progress.items() if exp <= now]
        for k in expired:
            del self._progress[k]

    def process(self, raw: Any, now_wall: float | None = None) -> Event | None:
        gift = getattr(raw, "gift", None)
        gift_name = ""
        gift_id: int | None = None
        unit_coins = 0
        streakable = False

        if gift is not None:
            gift_name = str(getattr(gift, "name", "") or getattr(gift, "gift_name", "") or "")
            gid = getattr(gift, "id", None)
            if gid is not None:
                try:
                    gift_id = int(gid)
                except (TypeError, ValueError):
                    gift_id = None
            try:
                unit_coins = max(0, int(getattr(gift, "diamond_count", 0) or 0))
            except (TypeError, ValueError):
                unit_coins = 0
            streakable = bool(getattr(gift, "streakable", False))

        if gift_id is None:
            raw_gid = getattr(raw, "gift_id", None)
            if raw_gid is not None:
                try:
                    gift_id = int(raw_gid)
                except (TypeError, ValueError):
                    gift_id = None

        try:
            repeat_count = max(1, int(getattr(raw, "repeat_count", 1) or 1))
        except (TypeError, ValueError):
            repeat_count = 1

        # En TikTokLive 7.0.1: GiftEvent.streaking == True mientras la racha sigue abierta.
        streaking_attr = getattr(raw, "streaking", None)
        if isinstance(streaking_attr, bool):
            streaking = streaking_attr
        else:
            repeat_end = bool(getattr(raw, "repeat_end", 0))
            streaking = streakable and not repeat_end

        user = _extract_user(raw)
        msg_id = _extract_msg_id(raw)
        group_id = getattr(raw, "group_id", None) or 0
        ts = now_wall if now_wall is not None else time.time()

        if self.mode == "end":
            if streaking:
                return None
            # Si hay msg_id lo usamos; si no, construimos un id estable con group_id + repeat_count
            event_id = msg_id
            if event_id is None and group_id:
                event_id = f"gift:{user}:{gift_id or gift_name}:{group_id}:{repeat_count}"
            return Event(
                kind="gift",
                user=user,
                event_id=event_id,
                timestamp=ts,
                gift_name=gift_name,
                gift_id=gift_id,
                unit_coins=unit_coins,
                count=repeat_count,
            )

        # Modo incremental
        now = self._clock()
        self._cleanup(now)
        key = f"{user}:{gift_id or gift_name}:{group_id}"
        prev_count, _ = self._progress.get(key, (0, 0.0))
        if repeat_count <= prev_count:
            if not streaking:
                self._progress.pop(key, None)
            return None
        delta = repeat_count - prev_count
        if streaking:
            self._progress[key] = (repeat_count, now + self.ttl_s)
        else:
            self._progress.pop(key, None)
        event_id = msg_id or (f"giftinc:{key}:{repeat_count}" if group_id else None)
        return Event(
            kind="gift",
            user=user,
            event_id=event_id,
            timestamp=ts,
            gift_name=gift_name,
            gift_id=gift_id,
            unit_coins=unit_coins,
            count=delta,
        )


def map_like_event(raw: Any, now_wall: float | None = None) -> tuple[Event | None, int | None]:
    """Traduce LikeEvent -> (Event | None, total_likes_sala | None)."""
    try:
        count = int(getattr(raw, "count", 0) or 0)
    except (TypeError, ValueError):
        count = 0
    total_raw = getattr(raw, "total", None)
    try:
        total = int(total_raw) if total_raw is not None and int(total_raw) > 0 else None
    except (TypeError, ValueError):
        total = None
    if count <= 0:
        return None, total
    ev = Event(
        kind="likes",
        user=_extract_user(raw),
        event_id=_extract_msg_id(raw),
        timestamp=now_wall if now_wall is not None else time.time(),
        count=count,
    )
    return ev, total


def map_follow_event(raw: Any, now_wall: float | None = None) -> Event:
    return Event(
        kind="follow",
        user=_extract_user(raw),
        event_id=_extract_msg_id(raw),
        timestamp=now_wall if now_wall is not None else time.time(),
    )


def map_share_event(raw: Any, now_wall: float | None = None) -> Event:
    return Event(
        kind="share",
        user=_extract_user(raw),
        event_id=_extract_msg_id(raw),
        timestamp=now_wall if now_wall is not None else time.time(),
    )


def map_comment_event(raw: Any, now_wall: float | None = None) -> Event | None:
    text = getattr(raw, "comment", None)
    if text is None:
        text = getattr(raw, "content", "")
    text = str(text or "").strip()
    if not text:
        return None
    return Event(
        kind="chat",
        user=_extract_user(raw),
        event_id=_extract_msg_id(raw),
        timestamp=now_wall if now_wall is not None else time.time(),
        text=text,
    )


def classify_error(exc: Exception) -> tuple[str, str, bool]:
    """Devuelve (estado, mensaje_legible, puede_reintentar) para un fallo de TikTokLive."""
    name = type(exc).__name__
    msg = str(exc).strip()
    if name == "UserOfflineError":
        return STATE_OFFLINE, "El usuario no esta en directo todavia (reintentando...)", True
    if name == "UserNotFoundError":
        return STATE_ERROR, "Usuario de TikTok no encontrado (revisa el nombre sin @)", False
    if name == "AgeRestrictedError":
        return STATE_ERROR, "El LIVE tiene restriccion de edad (+18) y requiere sesion", False
    if name == "SignatureRateLimitError":
        return STATE_RECONNECTING, "Limite temporal del servidor de firma de TikTokLive (esperando...)", True
    if name in ("SignAPIError", "UnexpectedSignatureError", "SignatureMissingTokensError"):
        return STATE_RECONNECTING, f"Error del servidor de firma de TikTokLive ({name}): {msg or 'sin detalle'}", True
    if name in ("WebcastBlockedError", "WebcastBlocked200Error"):
        return STATE_RECONNECTING, "TikTok bloqueo temporalmente la conexion (reintentando...)", True
    return STATE_RECONNECTING, f"{name}: {msg}" if msg else name, True


@dataclass
class TikTokConfig:
    username: str
    streak_mode: str = "end"
    reconnect: bool = True
    offline_retry_s: float = 15.0
    reconnect_min_s: float = 5.0
    reconnect_max_s: float = 30.0
    process_connect_events: bool = False  # evita disparar regalos viejos al entrar al LIVE


class TikTokConnection:
    """Gestiona la conexion a un LIVE de TikTok en un hilo asyncio en segundo plano."""

    def __init__(
        self,
        config: TikTokConfig,
        on_event: Callable[[Event], Any],
        on_status: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.config = config
        self.config.username = normalize_username(config.username)
        self._on_event = on_event
        self._on_status = on_status
        self._tracker = GiftStreakTracker(mode=config.streak_mode)
        self.log = logging.getLogger("ztc.tiktok")

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._active_client: Any = None
        self._active_task: asyncio.Task | None = None

        self._state = STATE_DISCONNECTED
        self._detail = ""
        self._room_id: int | None = None
        self._reconnect_attempt = 0
        self._room_likes_total = 0
        self._events_received = 0
        self._connected_since: float | None = None

    # ------------------------------------------------------------ estado
    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self._state,
                "username": self.config.username,
                "room_id": self._room_id,
                "detail": self._detail,
                "reconnect_attempt": self._reconnect_attempt,
                "room_likes_total": self._room_likes_total,
                "events_received": self._events_received,
                "connected_since": self._connected_since,
                "running": bool(self._thread and self._thread.is_alive()),
            }

    def _set_status(self, state: str, detail: str = "", **extra: Any) -> None:
        with self._lock:
            self._state = state
            self._detail = detail
            for key, value in extra.items():
                setattr(self, f"_{key}", value)
            snap = self.status()
        self.log.info("tiktok [%s] @%s: %s", state, self.config.username, detail or "-")
        if self._on_status:
            try:
                self._on_status(snap)
            except Exception:
                self.log.exception("on_status callback fallo")

    def _deliver(self, ev: Event | None) -> None:
        if ev is None:
            return
        with self._lock:
            self._events_received += 1
        try:
            self._on_event(ev)
        except Exception:
            self.log.exception("on_event fallo procesando %s", ev.kind)

    # ------------------------------------------------------------ ciclo de vida
    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            if not self.config.username:
                self._set_status(STATE_ERROR, "Falta configurar el usuario de TikTok")
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_thread, name="ztc-tiktok", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 6.0) -> None:
        self._stop_event.set()
        with self._lock:
            loop = self._loop
            task = self._active_task
            client = self._active_client
        if loop and loop.is_running():
            def _cancel() -> None:
                if client is not None:
                    try:
                        loop.create_task(client.disconnect(close_client=True))
                    except Exception:
                        pass
                if task is not None and not task.done():
                    task.cancel()
            try:
                loop.call_soon_threadsafe(_cancel)
            except RuntimeError:
                pass
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        with self._lock:
            self._loop = None
            self._active_client = None
            self._active_task = None
        if self._state != STATE_DISCONNECTED:
            self._set_status(STATE_DISCONNECTED, "Detenido por el usuario", room_id=None, connected_since=None)

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        with self._lock:
            self._loop = loop
        try:
            loop.run_until_complete(self._runner())
        except Exception as exc:
            self.log.exception("error inesperado en hilo de TikTok")
            self._set_status(STATE_ERROR, f"Error inesperado: {exc}")
        finally:
            try:
                pending = asyncio.all_tasks(loop)
                for t in pending:
                    t.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:
                pass
            loop.close()
            with self._lock:
                self._loop = None

    async def _sleep_interruptible(self, seconds: float) -> None:
        end = time.monotonic() + max(0.0, seconds)
        while not self._stop_event.is_set() and time.monotonic() < end:
            await asyncio.sleep(min(0.25, max(0.05, end - time.monotonic())))

    async def _runner(self) -> None:
        try:
            from TikTokLive import TikTokLiveClient
            from TikTokLive.events import (
                CommentEvent,
                ConnectEvent,
                DisconnectEvent,
                FollowEvent,
                GiftEvent,
                LikeEvent,
                LiveEndEvent,
                ShareEvent,
            )
        except ImportError as exc:
            self._set_status(
                STATE_ERROR,
                f"Falta instalar TikTokLive (py -3.11 -m pip install -r requirements.txt): {exc}",
            )
            return

        backoff = max(1.0, float(self.config.reconnect_min_s))
        attempt = 0

        while not self._stop_event.is_set():
            attempt += 1
            self._set_status(
                STATE_CONNECTING if attempt == 1 else STATE_RECONNECTING,
                f"Conectando a @{self.config.username}..." if attempt == 1 else f"Reconectando (intento #{attempt})...",
                reconnect_attempt=attempt,
            )
            client = TikTokLiveClient(unique_id=f"@{self.config.username}")
            live_ended = False

            @client.on(ConnectEvent)
            async def _on_connect(ev: Any) -> None:
                nonlocal backoff, attempt
                backoff = max(1.0, float(self.config.reconnect_min_s))
                attempt = 0
                room_id = getattr(ev, "room_id", None)
                self._set_status(
                    STATE_CONNECTED,
                    f"Conectado al LIVE (sala {room_id})" if room_id else "Conectado al LIVE",
                    room_id=room_id,
                    reconnect_attempt=0,
                    connected_since=time.time(),
                )

            @client.on(DisconnectEvent)
            async def _on_disconnect(ev: Any) -> None:
                if not self._stop_event.is_set():
                    self._set_status(
                        STATE_RECONNECTING if self.config.reconnect else STATE_DISCONNECTED,
                        "Desconectado del LIVE",
                        connected_since=None,
                    )

            @client.on(LiveEndEvent)
            async def _on_live_end(ev: Any) -> None:
                nonlocal live_ended
                live_ended = True
                self._set_status(STATE_OFFLINE, "El directo ha terminado", room_id=None, connected_since=None)

            @client.on(GiftEvent)
            async def _on_gift(ev: Any) -> None:
                self._deliver(self._tracker.process(ev))

            @client.on(LikeEvent)
            async def _on_like(ev: Any) -> None:
                mapped, total = map_like_event(ev)
                if total is not None:
                    with self._lock:
                        self._room_likes_total = max(self._room_likes_total, total)
                self._deliver(mapped)

            @client.on(FollowEvent)
            async def _on_follow(ev: Any) -> None:
                self._deliver(map_follow_event(ev))

            @client.on(ShareEvent)
            async def _on_share(ev: Any) -> None:
                self._deliver(map_share_event(ev))

            @client.on(CommentEvent)
            async def _on_comment(ev: Any) -> None:
                self._deliver(map_comment_event(ev))

            with self._lock:
                self._active_client = client

            retry_delay = backoff
            can_retry = self.config.reconnect

            try:
                task = await client.start(
                    process_connect_events=self.config.process_connect_events,
                    fetch_live_check=True,
                )
                with self._lock:
                    self._active_task = task
                await task
                if live_ended:
                    retry_delay = float(self.config.offline_retry_s)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                if self._stop_event.is_set():
                    break
                state, message, retryable = classify_error(exc)
                self._set_status(state, message, room_id=None, connected_since=None)
                if not retryable or not self.config.reconnect:
                    can_retry = False
                elif state == STATE_OFFLINE:
                    retry_delay = float(self.config.offline_retry_s)
                else:
                    retry_delay = backoff
                    backoff = min(float(self.config.reconnect_max_s), backoff * 1.8)
            finally:
                with self._lock:
                    self._active_task = None
                    self._active_client = None
                try:
                    await client.disconnect(close_client=True)
                except Exception:
                    pass

            if self._stop_event.is_set() or not can_retry:
                break
            await self._sleep_interruptible(retry_delay)
