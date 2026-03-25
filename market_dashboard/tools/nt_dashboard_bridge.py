from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nautilus_trader.model.data import Bar
from nautilus_trader.model.data import BarType
from nautilus_trader.model.data import InstrumentStatus
from nautilus_trader.model.data import QuoteTick
from nautilus_trader.model.data import TradeTick
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy

from market_dashboard.app.live_bridge import DEFAULT_EVENT_PATH
from market_dashboard.app.live_bridge import DashboardLiveFileWriter


def _float_value(value: Any) -> float:
    return float(str(value))


def _text_value(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


@dataclass(frozen=True)
class DashboardBridgeConfig:
    instrument_id: str
    event_path: str | Path = DEFAULT_EVENT_PATH
    provider: str = "nt-runtime"
    bar_type: str | None = None
    subscribe_quotes: bool = True
    subscribe_trades: bool = True
    subscribe_bars: bool = True
    subscribe_instrument_status: bool = True


class DashboardBridgeStrategy(Strategy):
    def __init__(self, config: DashboardBridgeConfig) -> None:
        super().__init__()
        self.bridge_config = config
        self.instrument_id = InstrumentId.from_str(config.instrument_id)
        self.bar_type = BarType.from_str(config.bar_type) if config.bar_type else None
        self.writer = DashboardLiveFileWriter(
            path=config.event_path,
            instrument_id=config.instrument_id,
            provider=config.provider,
        )

    def on_start(self) -> None:
        self.writer.emit_status("started", message="Dashboard bridge connected.")
        self.subscribe_instrument(self.instrument_id)

        if self.bridge_config.subscribe_quotes:
            self.subscribe_quotes(self.instrument_id)
        if self.bridge_config.subscribe_trades:
            self.subscribe_trades(self.instrument_id)
        if self.bridge_config.subscribe_instrument_status:
            self.subscribe_instrument_status(self.instrument_id)
        if self.bridge_config.subscribe_bars and self.bar_type is not None:
            self.subscribe_bars(self.bar_type)

    def on_stop(self) -> None:
        self.writer.emit_status("stopped", message="Dashboard bridge stopped.")

    def on_fault(self) -> None:
        self.writer.emit_status("error", error="Dashboard bridge faulted.")

    def on_quote(self, quote: QuoteTick) -> None:
        self.writer.emit_quote(
            bid=_float_value(quote.bid_price),
            ask=_float_value(quote.ask_price),
            bid_size=_float_value(quote.bid_size),
            ask_size=_float_value(quote.ask_size),
            time=quote.ts_event,
        )

    def on_trade(self, trade: TradeTick) -> None:
        self.writer.emit_trade(
            price=_float_value(trade.price),
            amount=_float_value(trade.size),
            side=_text_value(trade.aggressor_side),
            time=trade.ts_event,
        )

    def on_bar(self, bar: Bar) -> None:
        self.writer.emit_bar(
            open=_float_value(bar.open),
            high=_float_value(bar.high),
            low=_float_value(bar.low),
            close=_float_value(bar.close),
            volume=_float_value(bar.volume),
            time=bar.ts_event,
        )

    def on_instrument_status(self, status: InstrumentStatus) -> None:
        detail = status.reason or status.trading_event or ""
        self.writer.emit_instrument_status(
            action=_text_value(status.action),
            detail=detail if detail else None,
            time=status.ts_event,
        )
