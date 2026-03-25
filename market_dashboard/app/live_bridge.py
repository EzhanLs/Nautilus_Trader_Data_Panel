from __future__ import annotations

import json
import os
import queue
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from datetime import timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EVENT_PATH = ROOT / "runtime" / "live_bridge" / "events.jsonl"


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _clamp_int(raw: str | None, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(raw) if raw is not None else default
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _timestamp_from_value(value: Any) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)

    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)

    if isinstance(value, (int, float)):
        numeric = float(value)
        magnitude = abs(numeric)
        if magnitude >= 1e18:
            return datetime.fromtimestamp(numeric / 1_000_000_000.0, tz=timezone.utc)
        if magnitude >= 1e14:
            return datetime.fromtimestamp(numeric / 1_000_000_000.0, tz=timezone.utc)
        if magnitude >= 1e11:
            return datetime.fromtimestamp(numeric / 1_000.0, tz=timezone.utc)
        return datetime.fromtimestamp(numeric, tz=timezone.utc)

    text = str(value).strip()
    if not text:
        return datetime.now(timezone.utc)

    try:
        numeric = float(text)
    except ValueError:
        normalized = text.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return _timestamp_from_value(numeric)


def _event_timestamp(payload: dict[str, Any]) -> datetime:
    for key in ("time", "timestamp", "ts_event", "epoch_ms", "ts_init"):
        if key in payload and payload[key] not in (None, ""):
            return _timestamp_from_value(payload[key])
    return datetime.now(timezone.utc)


def _utc_iso(timestamp: datetime) -> str:
    return timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _epoch_ms(timestamp: datetime) -> int:
    return int(timestamp.timestamp() * 1000)


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_text(value: Any) -> str:
    return "" if value is None else str(value)


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return _utc_iso(value)
    if isinstance(value, Path):
        return str(value)
    return value


@dataclass(frozen=True)
class LiveBridgeSettings:
    enabled: bool
    provider: str
    symbol: str
    venue: str
    bar_type: str
    history_limit: int
    event_path: Path
    poll_interval_ms: int

    @property
    def instrument_id(self) -> str:
        return f"{self.symbol}.{self.venue}" if self.symbol and self.venue else ""

    @property
    def dataset_id(self) -> str:
        if not self.instrument_id:
            return "live_runtime_unconfigured"
        return f"live_{self.symbol.lower()}_{self.venue.lower()}"

    @classmethod
    def from_env(cls) -> "LiveBridgeSettings":
        provider = os.getenv("NT_DASHBOARD_LIVE_PROVIDER", "nt-file-bridge").strip().lower()
        symbol = os.getenv("NT_DASHBOARD_LIVE_SYMBOL", "").strip().upper()
        venue = os.getenv("NT_DASHBOARD_LIVE_VENUE", "").strip().upper()
        instrument_id = f"{symbol}.{venue}" if symbol and venue else ""
        bar_type = os.getenv(
            "NT_DASHBOARD_LIVE_BAR_TYPE",
            f"{instrument_id}-1-MINUTE-LAST-EXTERNAL" if instrument_id else "",
        ).strip()
        history_limit = _clamp_int(os.getenv("NT_DASHBOARD_LIVE_HISTORY_LIMIT"), 1200, 200, 5000)
        poll_interval_ms = _clamp_int(os.getenv("NT_DASHBOARD_LIVE_POLL_MS"), 300, 50, 2000)
        event_path = Path(os.getenv("NT_DASHBOARD_LIVE_EVENT_PATH", str(DEFAULT_EVENT_PATH))).expanduser()
        enabled = _env_flag("NT_DASHBOARD_LIVE_ENABLED", default=False)
        return cls(
            enabled=enabled,
            provider=provider,
            symbol=symbol,
            venue=venue,
            bar_type=bar_type,
            history_limit=history_limit,
            event_path=event_path,
            poll_interval_ms=poll_interval_ms,
        )


class DashboardLiveFileWriter:
    def __init__(
        self,
        path: Path | str | None = None,
        *,
        instrument_id: str = "",
        provider: str = "nt-runtime",
    ) -> None:
        self.path = Path(path or DEFAULT_EVENT_PATH).expanduser()
        self.instrument_id = instrument_id
        self.provider = provider
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, event_type: str, **payload: Any) -> None:
        if self.instrument_id and "instrument_id" not in payload:
            payload["instrument_id"] = self.instrument_id
        payload.setdefault("provider", self.provider)
        normalized_payload = {key: _json_safe(value) for key, value in payload.items()}
        record = {"type": event_type, "payload": normalized_payload}
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.write("\n")

    def emit_status(self, phase: str, *, error: str | None = None, message: str | None = None) -> None:
        payload: dict[str, Any] = {"phase": phase}
        if error:
            payload["error"] = error
        if message:
            payload["message"] = message
        self.emit("status", **payload)

    def emit_bar(
        self,
        *,
        open: float,
        high: float,
        low: float,
        close: float,
        volume: float = 0.0,
        time: str | int | float | datetime | None = None,
    ) -> None:
        self.emit("bar", open=open, high=high, low=low, close=close, volume=volume, time=time)

    def emit_quote(
        self,
        *,
        bid: float,
        ask: float,
        bid_size: float | None = None,
        ask_size: float | None = None,
        time: str | int | float | datetime | None = None,
    ) -> None:
        payload: dict[str, Any] = {"bid": bid, "ask": ask, "time": time}
        if bid_size is not None:
            payload["bid_size"] = bid_size
        if ask_size is not None:
            payload["ask_size"] = ask_size
        self.emit("quote", **payload)

    def emit_trade(
        self,
        *,
        price: float,
        amount: float = 0.0,
        side: str = "",
        time: str | int | float | datetime | None = None,
    ) -> None:
        self.emit("trade", price=price, amount=amount, side=side, time=time)

    def emit_instrument_status(
        self,
        action: str,
        *,
        detail: str | None = None,
        time: str | int | float | datetime | None = None,
    ) -> None:
        payload: dict[str, Any] = {"action": action, "time": time}
        if detail:
            payload["detail"] = detail
        self.emit("instrument_status", **payload)


class NautilusLiveBridge:
    def __init__(self, settings: LiveBridgeSettings | None = None) -> None:
        self.settings = settings or LiveBridgeSettings.from_env()
        self._phase = "disabled" if not self.settings.enabled else "pending"
        self._error: str | None = None
        self._messages_total = 0
        self._available = False
        self._bars: deque[dict[str, Any]] = deque(maxlen=self.settings.history_limit)
        self._preview: deque[dict[str, Any]] = deque(maxlen=20)
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()
        self._latest_quote: dict[str, Any] | None = None
        self._latest_trade: dict[str, Any] | None = None
        self._latest_instrument_status: dict[str, Any] | None = None
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._file_position = 0
        self._current_bucket_ms: int | None = None

    def start(self) -> None:
        if not self.settings.enabled:
            self._phase = "disabled"
            return

        self.settings.event_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings.event_path.touch(exist_ok=True)
        self._available = True
        self._phase = "waiting"
        self._error = None
        self._stop_event.clear()

        if self._thread and self._thread.is_alive():
            return

        self._thread = threading.Thread(
            target=self._run_reader,
            name="market-dashboard-live-bridge",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if not self.settings.enabled:
            self._phase = "disabled"
            return

        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._phase = "stopped"

    def is_available(self) -> bool:
        return self.settings.enabled and self._available and self._phase != "error"

    def status_payload(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self.settings.enabled,
                "available": self.is_available(),
                "provider": self.settings.provider,
                "dataset_id": self.settings.dataset_id,
                "instrument_id": self.settings.instrument_id,
                "venue": self.settings.venue,
                "bar_type": self.settings.bar_type,
                "event_path": str(self.settings.event_path),
                "phase": self._phase,
                "messages_total": self._messages_total,
                "error": self._error,
                "latest_quote": self._latest_quote,
                "latest_trade": self._latest_trade,
                "latest_instrument_status": self._latest_instrument_status,
            }

    def snapshot(self, limit: int = 240) -> dict[str, Any]:
        bars = self._bars_payload(limit=limit)
        lows = [item["low"] for item in bars]
        highs = [item["high"] for item in bars]
        volumes = [item["volume"] for item in bars]
        status = self.status_payload()
        return {
            "dataset": {
                "dataset_id": self.settings.dataset_id,
                "label": f"{status['instrument_id'] or 'NT Runtime'} Live",
                "native_kind": "bars",
                "source_kind": "nt-live",
                "instrument": status["instrument_id"],
                "venue": status["venue"],
                "description": f"Streaming events tailed from {self.settings.event_path}.",
                "rows": len(self._bars),
                "start_time": bars[0]["time"] if bars else None,
                "end_time": bars[-1]["time"] if bars else None,
            },
            "bars": bars,
            "preview": list(self._preview),
            "summary": {
                "native_rows": len(self._bars),
                "chart_rows": len(bars),
                "interval": "1min",
                "price_min": round(min(lows), 8) if lows else 0.0,
                "price_max": round(max(highs), 8) if highs else 0.0,
                "volume_sum": round(sum(volumes), 8) if volumes else 0.0,
            },
            "status": {
                "venue_status": self._phase,
                "market_status": self._phase,
                "replay_available": False,
                "live_available": self.is_available(),
                "connection_status": self._phase,
                "error": self._error,
            },
            "live": {
                "provider": self.settings.provider,
                "instrument_id": self.settings.instrument_id,
                "bar_type": self.settings.bar_type,
                "event_path": str(self.settings.event_path),
                "latest_quote": self._latest_quote,
                "latest_trade": self._latest_trade,
                "latest_instrument_status": self._latest_instrument_status,
            },
        }

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        item: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=64)
        with self._lock:
            self._subscribers.add(item)
        self._queue_event(item, {"type": "status", "payload": self.status_payload()})
        return item

    def unsubscribe(self, item: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(item)

    def _run_reader(self) -> None:
        poll_timeout = self.settings.poll_interval_ms / 1000.0
        while not self._stop_event.is_set():
            try:
                self._consume_new_lines()
            except Exception as exc:
                with self._lock:
                    self._phase = "error"
                    self._error = str(exc)
                self._fan_out({"type": "status", "payload": self.status_payload()})
            self._stop_event.wait(poll_timeout)

    def _consume_new_lines(self) -> None:
        path = self.settings.event_path
        if not path.exists():
            return

        size = path.stat().st_size
        if size < self._file_position:
            self._file_position = 0

        with path.open("r", encoding="utf-8") as handle:
            handle.seek(self._file_position)
            while not self._stop_event.is_set():
                line = handle.readline()
                if not line:
                    break
                self._file_position = handle.tell()
                self._handle_line(line)

    def _handle_line(self, raw_line: str) -> None:
        line = raw_line.strip()
        if not line:
            return

        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            with self._lock:
                self._error = f"Invalid JSON event ignored: {exc.msg}"
            return

        event_type = _as_text(event.get("type") or event.get("event_type")).strip().lower()
        payload = event.get("payload")
        if not isinstance(payload, dict):
            payload = {key: value for key, value in event.items() if key not in {"type", "event_type"}}
        if not event_type:
            return

        instrument_id = _as_text(payload.get("instrument_id"))
        if self.settings.instrument_id and instrument_id and instrument_id != self.settings.instrument_id:
            return

        self._messages_total += 1
        normalized = self._normalize_event(event_type, payload)
        if normalized is None:
            return

        self._phase = "streaming"
        self._error = None
        self._preview.appendleft({"type": event_type, **normalized})
        self._fan_out({"type": event_type, "payload": normalized})

    def _normalize_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        if event_type == "status":
            phase = _as_text(payload.get("phase")) or "streaming"
            normalized = {
                "phase": phase,
                "provider": _as_text(payload.get("provider") or self.settings.provider),
                "instrument_id": _as_text(payload.get("instrument_id") or self.settings.instrument_id),
            }
            if payload.get("message") is not None:
                normalized["message"] = _as_text(payload.get("message"))
            if payload.get("error") is not None:
                normalized["error"] = _as_text(payload.get("error"))
            self._phase = phase
            self._error = normalized.get("error")
            return normalized

        if event_type == "instrument_status":
            timestamp = _event_timestamp(payload)
            normalized = {
                "time": _utc_iso(timestamp),
                "epoch_ms": _epoch_ms(timestamp),
                "action": _as_text(payload.get("action") or payload.get("status") or "updated"),
                "detail": _as_text(payload.get("detail") or payload.get("message")),
                "instrument_id": _as_text(payload.get("instrument_id") or self.settings.instrument_id),
            }
            self._latest_instrument_status = normalized
            return normalized

        if event_type == "bar":
            normalized = self._normalize_bar(payload)
            self._upsert_bar(normalized)
            return normalized

        if event_type == "quote":
            normalized = self._normalize_quote(payload)
            self._latest_quote = normalized
            self._ingest_price_event(normalized["epoch_ms"], normalized["mid"], volume=0.0)
            return normalized

        if event_type == "trade":
            normalized = self._normalize_trade(payload)
            self._latest_trade = normalized
            self._ingest_price_event(normalized["epoch_ms"], normalized["price"], volume=normalized["amount"])
            return normalized

        return None

    def _normalize_bar(self, payload: dict[str, Any]) -> dict[str, Any]:
        timestamp = _event_timestamp(payload)
        return {
            "time": _utc_iso(timestamp),
            "epoch_ms": _epoch_ms(timestamp),
            "open": round(_as_float(payload.get("open")), 8),
            "high": round(_as_float(payload.get("high")), 8),
            "low": round(_as_float(payload.get("low")), 8),
            "close": round(_as_float(payload.get("close")), 8),
            "volume": round(_as_float(payload.get("volume")), 8),
        }

    def _normalize_quote(self, payload: dict[str, Any]) -> dict[str, Any]:
        timestamp = _event_timestamp(payload)
        bid = _as_float(payload.get("bid") or payload.get("bid_price"))
        ask = _as_float(payload.get("ask") or payload.get("ask_price"))
        return {
            "time": _utc_iso(timestamp),
            "epoch_ms": _epoch_ms(timestamp),
            "bid": round(bid, 8),
            "ask": round(ask, 8),
            "mid": round((bid + ask) / 2.0, 8),
            "bid_size": round(_as_float(payload.get("bid_size")), 8),
            "ask_size": round(_as_float(payload.get("ask_size")), 8),
            "instrument_id": _as_text(payload.get("instrument_id") or self.settings.instrument_id),
        }

    def _normalize_trade(self, payload: dict[str, Any]) -> dict[str, Any]:
        timestamp = _event_timestamp(payload)
        amount = payload.get("amount", payload.get("size", payload.get("quantity", 0.0)))
        return {
            "time": _utc_iso(timestamp),
            "epoch_ms": _epoch_ms(timestamp),
            "price": round(_as_float(payload.get("price")), 8),
            "amount": round(_as_float(amount), 8),
            "side": _as_text(payload.get("side") or payload.get("aggressor_side")),
            "instrument_id": _as_text(payload.get("instrument_id") or self.settings.instrument_id),
        }

    def _bars_payload(self, limit: int) -> list[dict[str, Any]]:
        with self._lock:
            if limit <= 0 or limit >= len(self._bars):
                return list(self._bars)
            return list(self._bars)[-limit:]

    def _upsert_bar(self, bar: dict[str, Any]) -> None:
        bucket_ms = bar["epoch_ms"] - (bar["epoch_ms"] % 60_000)
        with self._lock:
            if self._bars and self._bars[-1]["epoch_ms"] == bucket_ms:
                self._bars[-1] = {**bar, "epoch_ms": bucket_ms, "time": _utc_iso(_timestamp_from_value(bucket_ms))}
            else:
                self._bars.append({**bar, "epoch_ms": bucket_ms, "time": _utc_iso(_timestamp_from_value(bucket_ms))})
            self._current_bucket_ms = bucket_ms

    def _ingest_price_event(self, epoch_ms: int, price: float, *, volume: float) -> None:
        bucket_ms = epoch_ms - (epoch_ms % 60_000)
        bar: dict[str, Any]
        with self._lock:
            if self._bars and self._bars[-1]["epoch_ms"] == bucket_ms:
                bar = dict(self._bars[-1])
                bar["high"] = round(max(bar["high"], price), 8)
                bar["low"] = round(min(bar["low"], price), 8)
                bar["close"] = round(price, 8)
                bar["volume"] = round(bar["volume"] + volume, 8)
                self._bars[-1] = bar
            else:
                bar = {
                    "time": _utc_iso(_timestamp_from_value(bucket_ms)),
                    "epoch_ms": bucket_ms,
                    "open": round(price, 8),
                    "high": round(price, 8),
                    "low": round(price, 8),
                    "close": round(price, 8),
                    "volume": round(volume, 8),
                }
                self._bars.append(bar)
            self._current_bucket_ms = bucket_ms
        self._fan_out({"type": "bar", "payload": bar})

    def _fan_out(self, event: dict[str, Any]) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for item in subscribers:
            self._queue_event(item, event)

    @staticmethod
    def _queue_event(item: queue.Queue[dict[str, Any]], event: dict[str, Any]) -> None:
        try:
            item.put_nowait(event)
        except queue.Full:
            try:
                item.get_nowait()
            except queue.Empty:
                pass
            try:
                item.put_nowait(event)
            except queue.Full:
                return
