from __future__ import annotations

import asyncio
import queue
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi import Query
from fastapi import WebSocket
from fastapi import WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from market_dashboard.app.data_adapter import DatasetRegistry
from market_dashboard.app.data_adapter import build_bars
from market_dashboard.app.data_adapter import dataset_meta
from market_dashboard.app.data_adapter import serialize_bars
from market_dashboard.app.data_adapter import series_payload
from market_dashboard.app.data_adapter import service_status
from market_dashboard.app.data_adapter import slice_frame
from market_dashboard.app.live_bridge import NautilusLiveBridge
from market_dashboard.app.nt_catalog import catalog_status_payload


APP_ROOT = Path(__file__).resolve().parents[1]
STATIC_ROOT = APP_ROOT / "static"
LIVE_BRIDGE = NautilusLiveBridge()


@asynccontextmanager
async def lifespan(_: FastAPI):
    LIVE_BRIDGE.start()
    yield
    LIVE_BRIDGE.stop()


app = FastAPI(
    title="NautilusTrader Market Dashboard",
    version="0.3.0",
    description="展示 NautilusTrader 历史数据与回放能力的 Web 看板。",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")


def _parse_int_query(websocket: WebSocket, name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = websocket.query_params.get(name)
    if raw is None or raw == "":
        return default

    value = int(raw)
    return max(minimum, min(value, maximum))


def _parse_interval_query(websocket: WebSocket, default: str = "1min") -> str:
    value = websocket.query_params.get("interval", default)
    return value or default


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_ROOT / "index.html")


@app.get("/api/status")
async def api_status() -> dict:
    payload = service_status()
    payload["live"] = LIVE_BRIDGE.status_payload()
    return payload


@app.get("/api/catalogs")
async def api_catalogs() -> dict:
    return catalog_status_payload()


@app.get("/api/datasets")
async def api_datasets() -> list[dict]:
    items = [dataset_meta(item) for item in DatasetRegistry().list()]
    live_status = LIVE_BRIDGE.status_payload()
    if live_status["enabled"] and live_status["available"]:
        items.append(
            {
                "dataset_id": live_status["dataset_id"],
                "label": f'{live_status["instrument_id"]} Live',
                "native_kind": "bars",
                "source_kind": "nt-live",
                "instrument": live_status["instrument_id"],
                "venue": live_status["venue"],
                "description": "NT runtime live bridge output.",
                "rows": 0,
                "start_time": None,
                "end_time": None,
            },
        )
    return items


@app.get("/api/series/{dataset_id}")
async def api_series(
    dataset_id: str,
    limit: int = Query(default=240, ge=20, le=2000),
    interval: str = Query(default="1min"),
) -> dict:
    return series_payload(dataset_id=dataset_id, limit=limit, interval=interval)


@app.get("/api/live/status")
async def api_live_status() -> dict:
    return LIVE_BRIDGE.status_payload()


@app.get("/api/live/snapshot")
async def api_live_snapshot(limit: int = Query(default=240, ge=20, le=2000)) -> dict:
    return LIVE_BRIDGE.snapshot(limit=limit)


@app.websocket("/ws/replay/{dataset_id}")
async def ws_replay(websocket: WebSocket, dataset_id: str) -> None:
    await websocket.accept()

    try:
        limit = _parse_int_query(websocket, "limit", 120, minimum=20, maximum=1200)
        delay_ms = _parse_int_query(websocket, "delay_ms", 180, minimum=30, maximum=3000)
        interval = _parse_interval_query(websocket)
        bars = slice_frame(build_bars(dataset_id, interval=interval), limit=limit)
        serialized = serialize_bars(bars)
    except Exception as exc:
        await websocket.send_json(
            {
                "type": "status",
                "payload": {
                    "phase": "error",
                    "dataset_id": dataset_id,
                    "message": str(exc),
                },
            },
        )
        await websocket.close(code=1008)
        return

    await websocket.send_json(
        {
            "type": "status",
            "payload": {
                "phase": "started",
                "dataset_id": dataset_id,
                "rows": len(serialized),
                "delay_ms": delay_ms,
            },
        },
    )

    try:
        for bar in serialized:
            await websocket.send_json({"type": "bar", "payload": bar})
            await asyncio.sleep(delay_ms / 1000.0)

        await websocket.send_json(
            {
                "type": "status",
                "payload": {
                    "phase": "completed",
                    "dataset_id": dataset_id,
                    "rows": len(serialized),
                },
            },
        )
    except WebSocketDisconnect:
        return


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket) -> None:
    await websocket.accept()
    limit = _parse_int_query(websocket, "limit", 240, minimum=20, maximum=2000)
    subscription = LIVE_BRIDGE.subscribe()

    await websocket.send_json({"type": "snapshot", "payload": LIVE_BRIDGE.snapshot(limit=limit)})
    await websocket.send_json({"type": "status", "payload": LIVE_BRIDGE.status_payload()})

    try:
        while True:
            try:
                event = await asyncio.to_thread(subscription.get, True, 1.0)
            except queue.Empty:
                continue
            await websocket.send_json(event)
    except WebSocketDisconnect:
        LIVE_BRIDGE.unsubscribe(subscription)
        return
