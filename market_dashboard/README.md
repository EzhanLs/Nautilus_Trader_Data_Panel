# NautilusTrader Market Dashboard

接口说明文档：

- [接口文档](D:/NautilusTrader/market_dashboard/docs/接口文档.md)

这个 dashboard 现在有两条数据链路：

- Historical mode: 读取仓库样例数据、synthetic 数据、以及本机已有的 NautilusTrader catalog。
- Live mode: 追尾一个 JSONL 事件文件，把 NautilusTrader 运行时输出的 `quote` / `trade` / `bar` / `status` 事件实时推到网页。

当前实现不再把 BitMEX 当默认来源，主线已经改成：

1. 先扫描本机可用的 NT catalog。
2. 如果 catalog 里有数据，就把它接入 dashboard 的历史模式。
3. 如果你开启 live bridge，dashboard 会同时提供实时模式，并从事件文件构建实时图表。

## Current capabilities

- Historical series view
  - repository sample data
  - synthetic data
  - local NT catalog datasets
- Candlestick + volume chart
- replay over WebSocket
- catalog discovery endpoint
- live snapshot + live WebSocket stream backed by file events

## Start the dashboard

```powershell
cd D:\NautilusTrader
.\market_dashboard\run.ps1
```

Open:

- [http://127.0.0.1:8050](http://127.0.0.1:8050)
- [http://127.0.0.1:8050/docs](http://127.0.0.1:8050/docs)

## Start live demo immediately

This is the fastest way to see the live mode without exchange credentials:

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_demo.ps1
```

The script will:

- enable dashboard live mode
- start a local demo event emitter in the background
- open the dashboard server on `127.0.0.1:8050`

## Start live Binance public data

If your machine can reach Binance public market data, you can stream public quotes/trades/bars:

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_binance.ps1
```

Optional before starting:

```powershell
$env:NT_DASHBOARD_BINANCE_ACCOUNT_TYPE = "futures"
$env:NT_DASHBOARD_LIVE_SYMBOL = "BTCUSDT-PERP"
```

## Probe local NT catalog

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_nt_catalog_probe.ps1
```

Probe output:

```text
D:\NautilusTrader\market_dashboard\runtime\catalog_probe\summary.json
```

重点看这两个字段：

- `catalog_status.catalog_count`
- `datasets`

如果 `catalog_count > 0` 且 `datasets` 非空，说明本机已经有可直接接入的 NT 历史数据。

## API surface

- `GET /api/status`
- `GET /api/catalogs`
- `GET /api/datasets`
- `GET /api/series/{dataset_id}?limit=240&interval=1min`
- `WS /ws/replay/{dataset_id}?limit=120&interval=1min&delay_ms=180`
- `GET /api/live/status`
- `GET /api/live/snapshot?limit=240`
- `WS /ws/live?limit=240`

## Enable live mode

Set these environment variables before running `run.ps1`:

```powershell
$env:NT_DASHBOARD_LIVE_ENABLED = "true"
$env:NT_DASHBOARD_LIVE_SYMBOL = "EURUSD"
$env:NT_DASHBOARD_LIVE_VENUE = "SIM"
$env:NT_DASHBOARD_LIVE_EVENT_PATH = "D:\NautilusTrader\market_dashboard\runtime\live_bridge\events.jsonl"
.\market_dashboard\run.ps1
```

Optional variables:

- `NT_DASHBOARD_LIVE_PROVIDER`
- `NT_DASHBOARD_LIVE_BAR_TYPE`
- `NT_DASHBOARD_LIVE_HISTORY_LIMIT`
- `NT_DASHBOARD_LIVE_POLL_MS`

When live mode is enabled, the backend tails `NT_DASHBOARD_LIVE_EVENT_PATH` and:

- forwards raw events to `/ws/live`
- maintains a rolling in-memory preview table
- derives 1-minute bars from quotes/trades when direct bar events are not provided
- uses direct `bar` events as authoritative updates when they exist

## Event file format

Write one JSON object per line:

```json
{"type":"status","payload":{"phase":"started","instrument_id":"EURUSD.SIM"}}
{"type":"quote","payload":{"instrument_id":"EURUSD.SIM","bid":1.0998,"ask":1.1002,"time":"2026-03-24T10:00:05Z"}}
{"type":"trade","payload":{"instrument_id":"EURUSD.SIM","price":1.1005,"amount":3.0,"side":"BUY","time":"2026-03-24T10:00:25Z"}}
{"type":"bar","payload":{"instrument_id":"EURUSD.SIM","open":1.1000,"high":1.1010,"low":1.0995,"close":1.1008,"volume":12.0,"time":"2026-03-24T10:01:00Z"}}
{"type":"instrument_status","payload":{"instrument_id":"EURUSD.SIM","action":"TRADING","detail":"market open","time":"2026-03-24T10:01:03Z"}}
```

Supported timestamp keys:

- `time`
- `timestamp`
- `ts_event`
- `epoch_ms`
- `ts_init`

## Emit events from your Nautilus runtime

You can reuse the helper writer shipped with the dashboard:

```python
from market_dashboard.app.live_bridge import DashboardLiveFileWriter

writer = DashboardLiveFileWriter(
    path=r"D:\NautilusTrader\market_dashboard\runtime\live_bridge\events.jsonl",
    instrument_id="EURUSD.SIM",
    provider="nt-runtime",
)

writer.emit_status("started")
writer.emit_quote(bid=1.0998, ask=1.1002)
writer.emit_trade(price=1.1005, amount=3.0, side="BUY")
writer.emit_bar(open=1.1000, high=1.1010, low=1.0995, close=1.1008, volume=12.0)
writer.emit_instrument_status("TRADING", detail="market open")
```

如果你自己的 strategy / actor 已经能拿到 `QuoteTick`、`TradeTick` 或聚合后的 bar，直接在对应回调里调用这个 writer 就可以了。

If you want a ready-made NautilusTrader bridge strategy, use:

- [nt_dashboard_bridge.py](D:/NautilusTrader/market_dashboard/tools/nt_dashboard_bridge.py)

It subscribes to quotes, trades, bars, and instrument status, then writes dashboard events automatically.

## Current limitations

- live mode 现在是 file bridge，不是直接附着到另一个 Python 进程里的 `TradingNode`
- 如果你要接真实运行时，需要在你的 NT runtime 内部主动写出事件
- dashboard 目前只在实时模式里维护 1-minute bars
- 生产环境如果写入频率很高，建议后续把 file bridge 升级成 Redis / message bus bridge
