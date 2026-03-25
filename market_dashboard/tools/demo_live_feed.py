from __future__ import annotations

import os
import random
import time
from datetime import datetime
from datetime import timedelta
from datetime import timezone

from market_dashboard.app.data_adapter import DatasetRegistry
from market_dashboard.app.data_adapter import build_bars
from market_dashboard.app.live_bridge import DashboardLiveFileWriter
from market_dashboard.app.live_bridge import DEFAULT_EVENT_PATH


def _pick_dataset() -> str:
    datasets = DatasetRegistry().list()

    for item in datasets:
        if item.source_kind == "nt-catalog":
            return item.dataset_id
    for item in datasets:
        if item.native_kind == "bars":
            return item.dataset_id
    return datasets[0].dataset_id


def _bootstrap_history(writer: DashboardLiveFileWriter, dataset_id: str, bootstrap_limit: int) -> float:
    bars = build_bars(dataset_id, interval="1min").tail(bootstrap_limit)
    if bars.empty:
        return 1.1000

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start = now - timedelta(minutes=len(bars) + 2)
    last_close = float(bars.iloc[-1]["close"])

    for offset, (_, row) in enumerate(bars.iterrows()):
        ts = start + timedelta(minutes=offset)
        writer.emit_bar(
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            volume=float(row.get("volume", 0.0)),
            time=ts,
        )
        last_close = float(row["close"])

    return last_close


def main() -> None:
    instrument_id = os.getenv("NT_DASHBOARD_DEMO_INSTRUMENT", "EURUSD.SIM")
    provider = os.getenv("NT_DASHBOARD_LIVE_PROVIDER", "nt-demo")
    event_path = os.getenv("NT_DASHBOARD_LIVE_EVENT_PATH", str(DEFAULT_EVENT_PATH))
    dataset_id = os.getenv("NT_DASHBOARD_DEMO_DATASET", _pick_dataset())
    bootstrap_limit = max(20, min(int(os.getenv("NT_DASHBOARD_DEMO_BOOTSTRAP", "180")), 1000))
    delay_secs = max(0.2, min(float(os.getenv("NT_DASHBOARD_DEMO_DELAY_SECS", "1.0")), 10.0))

    writer = DashboardLiveFileWriter(
        path=event_path,
        instrument_id=instrument_id,
        provider=provider,
    )
    writer.emit_status("starting", message=f"Bootstrapping demo feed from {dataset_id}.")
    last_price = _bootstrap_history(writer, dataset_id, bootstrap_limit=bootstrap_limit)
    writer.emit_status("started", message=f"Streaming demo feed from {dataset_id}.")

    rng = random.Random(42)
    tick_count = 0

    try:
        while True:
            tick_count += 1
            spread = max(last_price * 0.00008, 0.00002)
            drift = rng.normalvariate(0.0, spread * 0.35)
            mid = max(0.0001, last_price + drift)
            bid = mid - spread / 2.0
            ask = mid + spread / 2.0
            size = rng.uniform(0.5, 6.0)

            writer.emit_quote(
                bid=bid,
                ask=ask,
                bid_size=size,
                ask_size=size * rng.uniform(0.9, 1.1),
                time=datetime.now(timezone.utc),
            )

            if tick_count % 2 == 0:
                trade_price = max(0.0001, mid + rng.uniform(-spread / 4.0, spread / 4.0))
                writer.emit_trade(
                    price=trade_price,
                    amount=rng.uniform(0.2, 8.0),
                    side="BUY" if drift >= 0 else "SELL",
                    time=datetime.now(timezone.utc),
                )
                last_price = trade_price
            else:
                last_price = mid

            if tick_count % 30 == 0:
                writer.emit_instrument_status("TRADING", detail="demo feed heartbeat", time=datetime.now(timezone.utc))

            time.sleep(delay_secs)
    except KeyboardInterrupt:
        writer.emit_status("stopped", message="Demo feed stopped by user.")


if __name__ == "__main__":
    main()
