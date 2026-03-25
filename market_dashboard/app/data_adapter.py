from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from market_dashboard.app.nt_catalog import catalog_status_payload
from market_dashboard.app.nt_catalog import discover_catalog_datasets
from market_dashboard.app.nt_catalog import load_catalog_frame


ROOT = Path(__file__).resolve().parents[2]
NT_ROOT = ROOT / "NautilusTrader_main" / "nautilus_trader"
TEST_DATA_ROOT = NT_ROOT / "tests" / "test_data"


@dataclass(frozen=True)
class DatasetDefinition:
    dataset_id: str
    label: str
    native_kind: str
    source_kind: str
    instrument: str
    venue: str
    description: str
    path: Path | None = None
    catalog_path: Path | None = None


class DatasetRegistry:
    def __init__(self) -> None:
        self._datasets = {
            "eurusd_futures_1m": DatasetDefinition(
                dataset_id="eurusd_futures_1m",
                label="EUR/USD 期货 1 分钟 / K 线",
                native_kind="bars",
                source_kind="repository-sample",
                instrument="6EH4.XCME",
                venue="XCME",
                description="仓库内置的 CME EUR/USD 期货 1 分钟 bars 样例。",
                path=TEST_DATA_ROOT / "xcme" / "6EH4.XCME_1min_bars_20240101_20240131.csv.gz",
            ),
            "audusd_truefx_quotes": DatasetDefinition(
                dataset_id="audusd_truefx_quotes",
                label="AUD/USD TrueFX / Quotes",
                native_kind="quotes",
                source_kind="repository-sample",
                instrument="AUD/USD.TRUEFX",
                venue="TRUEFX",
                description="仓库内置的 AUD/USD quote ticks 样例。",
                path=TEST_DATA_ROOT / "truefx" / "audusd-ticks.csv",
            ),
            "synthetic_eurusd_quickstart": DatasetDefinition(
                dataset_id="synthetic_eurusd_quickstart",
                label="Synthetic EUR/USD / Quickstart",
                native_kind="bars",
                source_kind="synthetic",
                instrument="EUR/USD.SIM",
                venue="SIM",
                description="quickstart 风格的 synthetic 1 分钟 bars。",
                path=None,
            ),
        }

        for dataset in discover_catalog_datasets():
            self._datasets[dataset.dataset_id] = DatasetDefinition(
                dataset_id=dataset.dataset_id,
                label=dataset.label,
                native_kind=dataset.native_kind,
                source_kind="nt-catalog",
                instrument=dataset.instrument,
                venue=dataset.venue,
                description=dataset.description,
                catalog_path=dataset.catalog_path,
            )

    def list(self) -> list[DatasetDefinition]:
        return list(self._datasets.values())

    def get(self, dataset_id: str) -> DatasetDefinition:
        try:
            return self._datasets[dataset_id]
        except KeyError as exc:
            raise KeyError(f"Unknown dataset_id={dataset_id!r}") from exc


def _utc_index(values: pd.Series | pd.Index, unit: str | None = None) -> pd.DatetimeIndex:
    if unit is not None:
        return pd.to_datetime(values, unit=unit, utc=True)
    return pd.to_datetime(values, utc=True, format="mixed")


@lru_cache(maxsize=32)
def load_native_frame(dataset_id: str) -> pd.DataFrame:
    definition = DatasetRegistry().get(dataset_id)

    if dataset_id == "synthetic_eurusd_quickstart":
        rng = np.random.default_rng(42)
        count = 1_200
        price = 1.10 + np.cumsum(rng.normal(0, 0.0002, count))
        spread = np.abs(rng.normal(0, 0.0003, count))
        volume = rng.integers(80, 540, count)
        frame = pd.DataFrame(
            {
                "open": price,
                "high": price + spread,
                "low": price - spread,
                "close": price + rng.normal(0, 0.00005, count),
                "volume": volume,
            },
            index=pd.date_range("2024-01-01", periods=count, freq="1min", tz="UTC"),
        )
        frame["high"] = frame[["open", "high", "close"]].max(axis=1)
        frame["low"] = frame[["open", "low", "close"]].min(axis=1)
        frame.index.name = "timestamp"
        return frame

    if definition.source_kind == "nt-catalog":
        if definition.catalog_path is None:
            raise FileNotFoundError(f"Catalog path not found for dataset: {dataset_id}")
        return load_catalog_frame(
            catalog_path=definition.catalog_path,
            native_kind=definition.native_kind,
            instrument_id=definition.instrument,
        )

    if definition.path is None or not definition.path.exists():
        raise FileNotFoundError(f"Dataset path not found: {definition.path}")

    if definition.native_kind == "bars":
        frame = pd.read_csv(definition.path)
        if "timestamp_utc" not in frame.columns:
            frame = pd.read_csv(definition.path, sep=";", decimal=".")
        frame = frame.rename(columns={"timestamp_utc": "timestamp"})
        frame["timestamp"] = _utc_index(frame["timestamp"])
        frame = frame.set_index("timestamp").sort_index()
        return frame[["open", "high", "low", "close", "volume"]]

    if definition.native_kind == "quotes":
        frame = pd.read_csv(definition.path)
        frame["timestamp"] = _utc_index(frame["timestamp"])
        frame = frame.set_index("timestamp").sort_index()
        frame["mid"] = (frame["bid"] + frame["ask"]) / 2.0
        frame["spread"] = frame["ask"] - frame["bid"]
        return frame[["bid", "ask", "mid", "spread"]]

    if definition.native_kind == "trades":
        frame = pd.read_csv(definition.path)
        frame["timestamp"] = _utc_index(frame["timestamp"], unit="us")
        frame = frame.set_index("timestamp").sort_index()
        return frame[["price", "amount", "side"]]

    raise ValueError(f"Unsupported native kind: {definition.native_kind}")


def _normalize_interval(interval: str) -> str:
    mapping = {
        "1m": "1min",
        "1min": "1min",
        "5m": "5min",
        "5min": "5min",
        "15m": "15min",
        "15min": "15min",
        "1h": "1h",
        "1d": "1d",
    }
    if interval not in mapping:
        raise ValueError(f"Unsupported interval: {interval}")
    return mapping[interval]


def build_bars(dataset_id: str, interval: str = "1min") -> pd.DataFrame:
    interval = _normalize_interval(interval)
    definition = DatasetRegistry().get(dataset_id)
    frame = load_native_frame(dataset_id)

    if definition.native_kind == "bars":
        bars = frame.copy()
        bars.index.name = "timestamp"
        return bars

    if definition.native_kind == "quotes":
        ohlc = frame["mid"].resample(interval).ohlc().dropna()
        volume = frame["spread"].resample(interval).sum().fillna(0.0)
        bars = ohlc.join(volume.rename("volume"))
        bars.index.name = "timestamp"
        return bars

    if definition.native_kind == "trades":
        ohlc = frame["price"].resample(interval).ohlc().dropna()
        volume = frame["amount"].resample(interval).sum().fillna(0.0)
        bars = ohlc.join(volume.rename("volume"))
        bars.index.name = "timestamp"
        return bars

    raise ValueError(f"Unsupported native kind: {definition.native_kind}")


def slice_frame(frame: pd.DataFrame, limit: int) -> pd.DataFrame:
    limit = max(10, min(limit, 2_000))
    if len(frame) <= limit:
        return frame.copy()
    return frame.iloc[-limit:].copy()


def serialize_bars(frame: pd.DataFrame) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for timestamp, row in frame.iterrows():
        payload.append(
            {
                "time": timestamp.isoformat(),
                "epoch_ms": int(timestamp.timestamp() * 1000),
                "open": round(float(row["open"]), 8),
                "high": round(float(row["high"]), 8),
                "low": round(float(row["low"]), 8),
                "close": round(float(row["close"]), 8),
                "volume": round(float(row.get("volume", 0.0)), 8),
            },
        )
    return payload


def serialize_preview(dataset_id: str, limit: int = 16) -> list[dict[str, Any]]:
    definition = DatasetRegistry().get(dataset_id)
    frame = load_native_frame(dataset_id).head(limit)
    preview: list[dict[str, Any]] = []

    for timestamp, row in frame.iterrows():
        item: dict[str, Any] = {"time": timestamp.isoformat()}
        if definition.native_kind == "bars":
            item.update(
                open=round(float(row["open"]), 8),
                high=round(float(row["high"]), 8),
                low=round(float(row["low"]), 8),
                close=round(float(row["close"]), 8),
                volume=round(float(row["volume"]), 8),
            )
        elif definition.native_kind == "quotes":
            item.update(
                bid=round(float(row["bid"]), 8),
                ask=round(float(row["ask"]), 8),
                mid=round(float(row["mid"]), 8),
                spread=round(float(row["spread"]), 8),
            )
        elif definition.native_kind == "trades":
            item.update(
                price=round(float(row["price"]), 8),
                amount=round(float(row["amount"]), 8),
                side=str(row["side"]),
            )
        preview.append(item)

    return preview


def dataset_meta(definition: DatasetDefinition) -> dict[str, Any]:
    native = load_native_frame(definition.dataset_id)
    start_time = native.index.min().isoformat() if not native.empty else None
    end_time = native.index.max().isoformat() if not native.empty else None
    return {
        "dataset_id": definition.dataset_id,
        "label": definition.label,
        "native_kind": definition.native_kind,
        "source_kind": definition.source_kind,
        "instrument": definition.instrument,
        "venue": definition.venue,
        "description": definition.description,
        "rows": int(len(native)),
        "start_time": start_time,
        "end_time": end_time,
    }


def service_status() -> dict[str, Any]:
    registry = DatasetRegistry()
    datasets = registry.list()
    catalog_status = catalog_status_payload()
    default_dataset = next(
        (item.dataset_id for item in datasets if item.source_kind == "nt-catalog"),
        datasets[0].dataset_id,
    )
    return {
        "service_status": "ready",
        "engine_status": "catalog-adapter",
        "feed_mode": "historical-api-with-replay-and-nt-catalog",
        "default_dataset": default_dataset,
        "dataset_count": len(datasets),
        "available_native_kinds": sorted({item.native_kind for item in datasets}),
        "available_source_kinds": sorted({item.source_kind for item in datasets}),
        "nt_root": str(NT_ROOT),
        "catalogs": catalog_status,
    }


def series_payload(dataset_id: str, limit: int = 240, interval: str = "1min") -> dict[str, Any]:
    definition = DatasetRegistry().get(dataset_id)
    native = load_native_frame(dataset_id)
    bars = slice_frame(build_bars(dataset_id, interval=interval), limit=limit)

    price_min = float(bars["low"].min()) if not bars.empty else 0.0
    price_max = float(bars["high"].max()) if not bars.empty else 0.0
    volume_sum = float(bars["volume"].sum()) if "volume" in bars else 0.0

    return {
        "dataset": dataset_meta(definition),
        "bars": serialize_bars(bars),
        "preview": serialize_preview(dataset_id),
        "summary": {
            "native_rows": int(len(native)),
            "chart_rows": int(len(bars)),
            "interval": _normalize_interval(interval),
            "price_min": round(price_min, 8),
            "price_max": round(price_max, 8),
            "volume_sum": round(volume_sum, 8),
        },
        "status": {
            "venue_status": "nt-catalog-ready" if definition.source_kind == "nt-catalog" else "sample-ready",
            "market_status": "historical",
            "replay_available": True,
        },
    }
