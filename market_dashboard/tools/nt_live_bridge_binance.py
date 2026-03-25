from __future__ import annotations

import os

from nautilus_trader.adapters.binance import BINANCE
from nautilus_trader.adapters.binance import BinanceAccountType
from nautilus_trader.adapters.binance import BinanceDataClientConfig
from nautilus_trader.adapters.binance import BinanceLiveDataClientFactory
from nautilus_trader.config import InstrumentProviderConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.config import TradingNodeConfig
from nautilus_trader.live.node import TradingNode
from nautilus_trader.model.data import BarType
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.identifiers import TraderId

from market_dashboard.app.live_bridge import DEFAULT_EVENT_PATH
from market_dashboard.app.live_bridge import DashboardLiveFileWriter
from market_dashboard.tools.nt_dashboard_bridge import DashboardBridgeConfig
from market_dashboard.tools.nt_dashboard_bridge import DashboardBridgeStrategy


def _account_type_from_env() -> BinanceAccountType:
    raw = os.getenv("NT_DASHBOARD_BINANCE_ACCOUNT_TYPE", "futures").strip().lower()
    if raw in {"spot", "cash"}:
        return BinanceAccountType.SPOT
    return BinanceAccountType.USDT_FUTURES


def main() -> None:
    account_type = _account_type_from_env()
    default_symbol = "BTCUSDT" if account_type == BinanceAccountType.SPOT else "BTCUSDT-PERP"
    symbol = os.getenv("NT_DASHBOARD_BINANCE_SYMBOL", os.getenv("NT_DASHBOARD_LIVE_SYMBOL", default_symbol)).strip().upper()
    venue = BINANCE
    if "." in symbol:
        symbol = default_symbol
    instrument_id = InstrumentId.from_str(f"{symbol}.{venue}")
    bar_type = os.getenv(
        "NT_DASHBOARD_LIVE_BAR_TYPE",
        f"{instrument_id}-1-MINUTE-LAST-EXTERNAL",
    ).strip()
    event_path = os.getenv("NT_DASHBOARD_LIVE_EVENT_PATH", str(DEFAULT_EVENT_PATH))

    os.environ.setdefault("NT_DASHBOARD_LIVE_ENABLED", "true")
    os.environ.setdefault("NT_DASHBOARD_LIVE_PROVIDER", "binance-public")
    os.environ.setdefault("NT_DASHBOARD_LIVE_SYMBOL", symbol)
    os.environ.setdefault("NT_DASHBOARD_LIVE_VENUE", venue)
    os.environ.setdefault("NT_DASHBOARD_LIVE_BAR_TYPE", bar_type)
    os.environ.setdefault("NT_DASHBOARD_LIVE_EVENT_PATH", event_path)
    writer = DashboardLiveFileWriter(
        path=event_path,
        instrument_id=str(instrument_id),
        provider=os.environ["NT_DASHBOARD_LIVE_PROVIDER"],
    )
    writer.emit_status("starting", message="Connecting NautilusTrader Binance public data bridge.")

    config_node = TradingNodeConfig(
        trader_id=TraderId("DASHBRIDGE-001"),
        logging=LoggingConfig(log_level="INFO", use_pyo3=True),
        data_clients={
            BINANCE: BinanceDataClientConfig(
                api_key=None,
                api_secret=None,
                account_type=account_type,
                instrument_provider=InstrumentProviderConfig(load_ids=frozenset([instrument_id])),
            ),
        },
        timeout_connection=20.0,
        timeout_disconnection=10.0,
        timeout_post_stop=2.0,
    )

    node = TradingNode(config=config_node)
    node.trader.add_strategy(
        DashboardBridgeStrategy(
            DashboardBridgeConfig(
                instrument_id=str(instrument_id),
                event_path=event_path,
                provider=os.environ["NT_DASHBOARD_LIVE_PROVIDER"],
                bar_type=str(BarType.from_str(bar_type)),
            ),
        ),
    )
    node.add_data_client_factory(BINANCE, BinanceLiveDataClientFactory)
    node.build()

    try:
        node.run()
    except Exception as exc:
        writer.emit_status("error", error=str(exc))
        raise
    finally:
        node.dispose()


if __name__ == "__main__":
    main()
