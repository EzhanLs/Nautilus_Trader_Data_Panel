from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
FIXED_SCALAR = 10_000_000_000_000_000.0

CATALOG_KIND_ALIASES: dict[str, str] = {
    "bars": "bars",
    "bar": "bars",
    "quotes": "quotes",
    "quote": "quotes",
    "quote_tick": "quotes",
    "quote_ticks": "quotes",
    "trades": "trades",
    "trade": "trades",
    "trade_tick": "trades",
    "trade_ticks": "trades",
}

INSTRUMENT_KIND_NAMES = {
    "instrument",
    "instruments",
    "currency_pair",
    "equity",
    "future",
    "futures_contract",
    "option_contract",
    "crypto_perpetual",
    "crypto_future",
}


def _float_value(value: Any) -> float:
    return float(str(value))


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def _ns_to_timestamp(value: int) -> Any:
    import pandas as pd

    return pd.to_datetime(value, unit="ns", utc=True)


def _slug(value: str) -> str:
    sanitized = value.lower()
    for old, new in {
        "/": "_",
        "\\": "_",
        ".": "_",
        ":": "_",
        "-": "_",
        " ": "_",
        "@": "_",
    }.items():
        sanitized = sanitized.replace(old, new)
    while "__" in sanitized:
        sanitized = sanitized.replace("__", "_")
    return sanitized.strip("_")


def _decode_fixed_bytes(value: bytes | bytearray | memoryview | None) -> float:
    if value is None:
        return 0.0
    raw = int.from_bytes(bytes(value), byteorder="little", signed=True)
    return raw / FIXED_SCALAR


def _catalog_kind_directories(native_kind: str) -> tuple[str, ...]:
    mapping = {
        "bars": ("bars", "bar"),
        "quotes": ("quotes", "quote", "quote_tick", "quote_ticks"),
        "trades": ("trades", "trade", "trade_tick", "trade_ticks"),
    }
    try:
        return mapping[native_kind]
    except KeyError as exc:
        raise ValueError(f"Unsupported native kind: {native_kind}") from exc


def _catalog_data_files(catalog_path: Path, native_kind: str, instrument_id: str) -> list[Path]:
    catalog_path = Path(catalog_path)
    data_dir = catalog_path / "data"
    files: list[Path] = []
    for kind_name in _catalog_kind_directories(native_kind):
        instrument_dir = data_dir / kind_name / instrument_id
        if not instrument_dir.exists():
            continue
        files.extend(sorted(instrument_dir.glob("*.parquet")))
    return files


def _catalog_roots() -> list[Path]:
    roots: list[Path] = [
        ROOT / "catalog",
        ROOT / "data",
        ROOT / "market_dashboard" / "runtime",
        ROOT / "NautilusTrader_main" / "nautilus_trader" / "catalog",
        ROOT / "NautilusTrader_main" / "nautilus_trader" / "examples",
    ]

    env_root = os.getenv("NT_DASHBOARD_CATALOG_ROOT")
    if env_root:
        roots.insert(0, Path(env_root).expanduser())

    nautilus_path = os.getenv("NAUTILUS_PATH")
    if nautilus_path:
        base = Path(nautilus_path).expanduser()
        roots.extend([base, base / "catalog"])

    unique: list[Path] = []
    seen: set[Path] = set()
    for item in roots:
        resolved = item.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(resolved)
    return unique


def _walk_dirs(root: Path, *, max_depth: int) -> list[Path]:
    if not root.exists() or not root.is_dir():
        return []
    results = [root]
    frontier = [(root, 0)]
    while frontier:
        current, depth = frontier.pop(0)
        if depth >= max_depth:
            continue
        try:
            children = [item for item in current.iterdir() if item.is_dir()]
        except OSError:
            continue
        for child in children:
            results.append(child)
            frontier.append((child, depth + 1))
    return results


def _is_catalog_dir(path: Path) -> bool:
    data_dir = path / "data"
    if not data_dir.exists() or not data_dir.is_dir():
        return False
    try:
        child_names = {item.name for item in data_dir.iterdir() if item.is_dir()}
    except OSError:
        return False
    if not child_names:
        return False
    if any(name in child_names for name in ("bars", "quotes", "trades", "instruments")):
        return True
    return any(name in CATALOG_KIND_ALIASES or name in INSTRUMENT_KIND_NAMES for name in child_names)


def discover_catalog_paths() -> tuple[Path, ...]:
    found: list[Path] = []
    seen: set[Path] = set()
    for root in _catalog_roots():
        for path in _walk_dirs(root, max_depth=8):
            if "nt_probe" in path.parts:
                continue
            if not _is_catalog_dir(path):
                continue
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            found.append(resolved)
    return tuple(sorted(found))


def _open_catalog(path: Path) -> Any:
    try:
        from nautilus_trader.core.nautilus_pyo3 import ParquetDataCatalogV2

        return ParquetDataCatalogV2(str(path))
    except Exception:
        from nautilus_trader.persistence.catalog import ParquetDataCatalog

        return ParquetDataCatalog(path)


def _load_catalog_frame_arrow(catalog_path: Path, native_kind: str, instrument_id: str) -> Any:
    import pandas as pd
    import pyarrow.parquet as pq

    files = _catalog_data_files(catalog_path, native_kind, instrument_id)
    if not files:
        if native_kind == "bars":
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        if native_kind == "quotes":
            return pd.DataFrame(columns=["bid", "ask", "mid", "spread", "bid_size", "ask_size"])
        if native_kind == "trades":
            return pd.DataFrame(columns=["price", "amount", "side"])
        raise ValueError(f"Unsupported native kind: {native_kind}")

    frames: list[pd.DataFrame] = []
    for file_path in files:
        frame = pq.read_table(file_path).to_pandas()
        frames.append(frame)

    frame = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]

    if native_kind == "quotes":
        frame["timestamp"] = pd.to_datetime(frame["ts_event"], unit="ns", utc=True)
        frame["bid"] = frame["bid_price"].map(_decode_fixed_bytes)
        frame["ask"] = frame["ask_price"].map(_decode_fixed_bytes)
        frame["bid_size"] = frame["bid_size"].map(_decode_fixed_bytes)
        frame["ask_size"] = frame["ask_size"].map(_decode_fixed_bytes)
        frame["mid"] = (frame["bid"] + frame["ask"]) / 2.0
        frame["spread"] = frame["ask"] - frame["bid"]
        return frame.set_index("timestamp").sort_index()[
            ["bid", "ask", "mid", "spread", "bid_size", "ask_size"]
        ]

    if native_kind == "bars":
        frame["timestamp"] = pd.to_datetime(frame["ts_event"], unit="ns", utc=True)
        for column in ("open", "high", "low", "close", "volume"):
            frame[column] = frame[column].map(_decode_fixed_bytes)
        return frame.set_index("timestamp").sort_index()[["open", "high", "low", "close", "volume"]]

    if native_kind == "trades":
        frame["timestamp"] = pd.to_datetime(frame["ts_event"], unit="ns", utc=True)
        frame["price"] = frame["price"].map(_decode_fixed_bytes)
        size_column = "size" if "size" in frame.columns else "quantity"
        frame["amount"] = frame[size_column].map(_decode_fixed_bytes)
        if "aggressor_side" in frame.columns:
            frame["side"] = frame["aggressor_side"].astype(str)
        else:
            frame["side"] = ""
        return frame.set_index("timestamp").sort_index()[["price", "amount", "side"]]

    raise ValueError(f"Unsupported native kind: {native_kind}")


def _query_kind(catalog: Any, native_kind: str, instrument_id: str) -> list[Any]:
    if hasattr(catalog, "query_bars") and native_kind == "bars":
        return list(catalog.query_bars([instrument_id]))
    if hasattr(catalog, "query_quote_ticks") and native_kind == "quotes":
        return list(catalog.query_quote_ticks([instrument_id]))
    if hasattr(catalog, "query_trade_ticks") and native_kind == "trades":
        return list(catalog.query_trade_ticks([instrument_id]))
    if native_kind == "bars":
        return list(catalog.bars(instrument_ids=[instrument_id]))
    if native_kind == "quotes":
        return list(catalog.quote_ticks(instrument_ids=[instrument_id]))
    if native_kind == "trades":
        return list(catalog.trade_ticks(instrument_ids=[instrument_id]))
    raise ValueError(f"Unsupported native kind: {native_kind}")


def _query_first_last(catalog: Any, native_kind: str, instrument_id: str) -> tuple[int | None, int | None]:
    if hasattr(catalog, "query_first_timestamp") and hasattr(catalog, "query_last_timestamp"):
        first = catalog.query_first_timestamp(native_kind, instrument_id)
        last = catalog.query_last_timestamp(native_kind, instrument_id)
        return first, last

    items = _query_kind(catalog, native_kind, instrument_id)
    if not items:
        return None, None
    return int(items[0].ts_event), int(items[-1].ts_event)


def load_catalog_frame(catalog_path: Path, native_kind: str, instrument_id: str) -> Any:
    import pandas as pd

    try:
        catalog = _open_catalog(catalog_path)
        items = _query_kind(catalog, native_kind, instrument_id)
    except ModuleNotFoundError:
        return _load_catalog_frame_arrow(catalog_path, native_kind, instrument_id)

    if native_kind == "bars":
        rows = [
            {
                "timestamp": _ns_to_timestamp(item.ts_event),
                "open": round(_float_value(item.open), 8),
                "high": round(_float_value(item.high), 8),
                "low": round(_float_value(item.low), 8),
                "close": round(_float_value(item.close), 8),
                "volume": round(_float_value(item.volume), 8),
            }
            for item in items
        ]
        frame = pd.DataFrame(rows)
        if frame.empty:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        return frame.set_index("timestamp").sort_index()

    if native_kind == "quotes":
        rows = [
            {
                "timestamp": _ns_to_timestamp(item.ts_event),
                "bid": round(_float_value(item.bid_price), 8),
                "ask": round(_float_value(item.ask_price), 8),
                "mid": round((_float_value(item.bid_price) + _float_value(item.ask_price)) / 2.0, 8),
                "spread": round(_float_value(item.ask_price) - _float_value(item.bid_price), 8),
            }
            for item in items
        ]
        frame = pd.DataFrame(rows)
        if frame.empty:
            return pd.DataFrame(columns=["bid", "ask", "mid", "spread"])
        return frame.set_index("timestamp").sort_index()

    if native_kind == "trades":
        rows = [
            {
                "timestamp": _ns_to_timestamp(item.ts_event),
                "price": round(_float_value(item.price), 8),
                "amount": round(_float_value(item.size), 8),
                "side": _safe_text(item.aggressor_side),
            }
            for item in items
        ]
        frame = pd.DataFrame(rows)
        if frame.empty:
            return pd.DataFrame(columns=["price", "amount", "side"])
        return frame.set_index("timestamp").sort_index()

    raise ValueError(f"Unsupported native kind: {native_kind}")


@dataclass(frozen=True)
class CatalogDataset:
    dataset_id: str
    label: str
    native_kind: str
    instrument: str
    venue: str
    description: str
    catalog_path: Path
    start_ns: int | None
    end_ns: int | None


def _fallback_catalog_datasets(catalog_path: Path) -> list[CatalogDataset]:
    data_dir = catalog_path / "data"
    if not data_dir.exists():
        return []

    datasets: list[CatalogDataset] = []
    for kind_dir in data_dir.iterdir():
        if not kind_dir.is_dir():
            continue
        native_kind = CATALOG_KIND_ALIASES.get(kind_dir.name)
        if native_kind is None:
            continue
        for instrument_dir in kind_dir.iterdir():
            if not instrument_dir.is_dir():
                continue
            instrument_id = instrument_dir.name
            venue = instrument_id.rsplit(".", 1)[-1] if "." in instrument_id else "UNKNOWN"
            datasets.append(
                CatalogDataset(
                    dataset_id=f"nt_catalog_{_slug(catalog_path.name)}_{_slug(instrument_id)}_{native_kind}",
                    label=f"{instrument_id} NT Catalog {native_kind.title()}",
                    native_kind=native_kind,
                    instrument=instrument_id,
                    venue=venue,
                    description=f"Local NautilusTrader catalog data from {catalog_path}",
                    catalog_path=catalog_path,
                    start_ns=None,
                    end_ns=None,
                ),
            )
    return datasets


def discover_catalog_datasets() -> list[CatalogDataset]:
    datasets: list[CatalogDataset] = []
    for catalog_path in discover_catalog_paths():
        try:
            catalog = _open_catalog(catalog_path)
            instruments = [str(getattr(item, "id", item)) for item in catalog.instruments()]
        except Exception:
            datasets.extend(_fallback_catalog_datasets(catalog_path))
            continue

        for instrument_id in instruments:
            venue = instrument_id.rsplit(".", 1)[-1] if "." in instrument_id else "UNKNOWN"
            for native_kind, label_suffix in (
                ("bars", "NT Catalog Bars"),
                ("quotes", "NT Catalog Quotes"),
                ("trades", "NT Catalog Trades"),
            ):
                try:
                    start_ns, end_ns = _query_first_last(catalog, native_kind, instrument_id)
                except Exception:
                    continue
                if start_ns is None:
                    continue
                catalog_name = catalog_path.name
                datasets.append(
                    CatalogDataset(
                        dataset_id=f"nt_catalog_{_slug(catalog_name)}_{_slug(instrument_id)}_{native_kind}",
                        label=f"{instrument_id} {label_suffix}",
                        native_kind=native_kind,
                        instrument=instrument_id,
                        venue=venue,
                        description=f"本地 NautilusTrader catalog 数据，来源目录 {catalog_path}",
                        catalog_path=catalog_path,
                        start_ns=start_ns,
                        end_ns=end_ns,
                    ),
                )
    return datasets


def catalog_status_payload() -> dict[str, Any]:
    catalogs = []
    for path in discover_catalog_paths():
        catalogs.append(
            {
                "path": str(path),
                "name": path.name,
            },
        )
    return {
        "catalog_count": len(catalogs),
        "catalogs": catalogs,
    }
