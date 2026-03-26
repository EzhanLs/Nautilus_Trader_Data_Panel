# NautilusTrader Market Dashboard

## 架构设计

### 技术选型理由

- 后端使用 `FastAPI`
  - 目标是快速提供只读查询接口、WebSocket 实时推送和 Swagger 文档，`FastAPI` 在这类轻量服务场景下实现成本低、调试成本低。
  - 当前项目主要承担“展示层 + 适配层”职责，不承担撮合、风控和交易执行，因此没有必要引入更重的后端框架。
- 前端使用原生 `HTML + CSS + JavaScript + Canvas`
  - 这是一个演示型 dashboard，页面结构固定、交互有限，直接使用原生前端可以减少打包链路和构建复杂度。
  - 图表使用 `Canvas` 而不是 DOM/SVG，原因是实时模式下需要频繁重绘 K 线和成交量柱，Canvas 在连续批量绘制时更适合这种场景。
- 实时桥接使用 `events.jsonl` 文件流
  - NautilusTrader runtime 与 dashboard 进程解耦，避免把 NT runtime 直接嵌入 Web 服务进程，降低演示时的耦合和排障复杂度。
  - 这个边界对接成本低，便于 demo feed、Binance bridge、真实 NT runtime 复用同一种事件格式。

### 前端渲染策略

- 当前页面采用“后端返回静态壳页面，前端接管渲染”的 CSR 方案：
  - `GET /` 返回静态 `index.html`
  - 首屏通过 `/api/status`、`/api/datasets`、`/api/series/*` 或 `/api/live/snapshot` 拉取初始化数据
  - 历史回放通过 `/ws/replay/*` 推送增量 bar
  - 实时模式通过 `/ws/live` 推送 `snapshot / status / quote / trade / bar / instrument_status`
- 图表渲染使用双 `canvas`
  - 上层 price canvas 绘制 K 线
  - 下层 volume canvas 绘制成交量
- 高频实时场景下，前端采用“按帧合并 + 限频刷新”策略：
  - bar 事件先进入内存队列，再由 `requestAnimationFrame` 批量落到图表
  - 实时指标和事件表单独做批量提交，避免每条消息都直接改 DOM
  - 实时模式限制绘制频率并限制本地缓存 bar 数量，避免长时间运行后画布和内存持续膨胀

### 数据流转方案

#### 历史数据链路

1. 前端调用 `GET /api/datasets` 获取可选数据集。
2. 前端调用 `GET /api/series/{dataset_id}` 获取聚合后的图表数据和预览数据。
3. 后端从仓库样例、synthetic 数据或本地 NT Catalog 读取原始数据。
4. 后端统一整理成 dashboard 所需的 `bars / preview / summary / status` 结构。
5. 前端根据 API 响应渲染状态卡片、K 线图和明细表。

#### 实时数据链路

1. NT runtime、Binance bridge 或 demo emitter 持续写入 `runtime/live_bridge/events.jsonl`。
2. `NautilusLiveBridge` 追尾读取 JSONL 事件文件，并维护最近快照。
3. 后端通过 `/api/live/snapshot` 提供初始化快照，通过 `/ws/live` 推送增量事件。
4. 前端先加载 snapshot，再订阅 WebSocket。
5. 前端把 bar 事件合并到图表缓冲区，把 quote/trade/status 事件合并到事件表和指标区，最终按帧刷新页面。

## 运行指南

### 环境依赖

- 建议直接使用当前项目已经配置好的 NautilusTrader Python 解释器。
- 如果在新机器上初始化，至少需要：
  - 可用的 Python 3 环境
  - `market_dashboard/requirements.txt` 中的依赖
  - 若要运行 Binance 实时桥接，还需要可用的 `nautilus_trader` 环境与外网访问能力
- 当前 dashboard 代码实际依赖如下：
  - Web 服务：`fastapi`、`uvicorn[standard]`
  - HTTP / 测试客户端：`httpx`
  - 数据处理：`numpy`、`pandas`
  - Catalog parquet 读取：`pyarrow`

### 新机器初始化

如果没有现成的 NautilusTrader Python 环境，可按下面步骤准备一个最小可运行环境：

```powershell
cd D:\NautilusTrader
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r .\market_dashboard\requirements.txt
$env:NT_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe)
```

说明：

- 历史模式和本地 demo 实时模式，按上面的最小依赖通常即可运行。
- 如果要读取真实 NT Catalog、运行 `run_live_binance.ps1` 或接入真实 NT runtime，推荐直接复用 NautilusTrader 自己的 Python 环境。

### Docker 配置

- `market_dashboard` 本身没有 Docker 依赖，也没有专门的 dashboard 容器编排文件。
- 当前演示和开发默认直接在本机 Python 环境运行。
- 仓库中的 `NautilusTrader_main/nautilus_trader/.docker/` 属于上游 NautilusTrader 工程，不是当前 dashboard 的启动前置条件。

### NautilusTrader 依赖说明

- 本项目核心交付为 `market_dashboard/`，`NautilusTrader` 属于上游依赖，不建议默认将整个 `NautilusTrader_main/` 源码目录随本项目一起提交。
- 推荐做法是：
  - 复用已有的 NautilusTrader Python 环境
  - 或在文档中明确依赖来源、版本和解释器路径
  - 而不是把整个上游框架代码直接 vendoring 到当前交付里
- 以下能力依赖可用的 NautilusTrader 环境：
  - 读取真实 NT Catalog
  - 运行 Binance 实时桥接
  - 接入真实 NT runtime 输出
- 以下能力通常不依赖完整的 NautilusTrader 源码目录一起提交：
  - dashboard 前端页面与 FastAPI 服务本身
  - 历史样例数据展示
  - 本地 demo 实时演示
- 如果必须固定上游版本，建议在 README 中注明对应仓库地址与 commit，或使用子模块 / 独立 fork，而不是把整份上游源码混入当前业务提交。

### 一键启动脚本

- 历史模式：

```powershell
cd D:\NautilusTrader
.\market_dashboard\run.ps1
```

- 本地实时 demo：

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_demo.ps1
```

- Binance 公共行情：

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_binance.ps1
```

### 解释器解析顺序

启动脚本会优先通过 `Resolve-NTPython.ps1` 查找解释器，顺序如下：

1. `NT_PYTHON`
2. `NautilusTrader_main\nautilus_trader\.venv\Scripts\python.exe`
3. 本机现有 `NautilusTrader` conda 环境
4. 系统默认 `python`

如果需要手工指定：

```powershell
$env:NT_PYTHON = "D:\your_python_path\python.exe"
.\market_dashboard\run_live_demo.ps1
```

## 您先看这里

如果只是想把项目跑起来看效果，直接执行：

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_demo.ps1
```

然后打开：

- [http://127.0.0.1:8050](http://127.0.0.1:8050)

这个脚本会自动：

- 启动本地演示数据流
- 启动 dashboard Web 服务

结论先说清楚：

- 在这台已经配好环境的机器上，通常只需要运行这一个脚本
- 不需要 Docker
- 不需要再额外手动启动别的服务

如果是在另一台全新机器上打开项目，则还需要先准备 Python 和依赖环境；但即使如此，仍然不需要 Docker。

## 这是什么项目

这是一个基于 `FastAPI + WebSocket` 的行情展示面板，用来演示两类能力：

- 历史模式：读取仓库样例数据、合成数据，以及本机已有的 NautilusTrader Catalog
- 实时模式：通过文件事件桥接，接收 NautilusTrader runtime 输出的实时事件，并在网页上持续刷新

接口说明见：

- [接口文档](./docs/接口文档.md)

## 项目定位

这个项目不是交易系统本体，而是一个演示型 dashboard。

它的作用是把 NautilusTrader 里的数据能力展示出来，包括：

- 历史数据浏览
- K 线和成交量图
- WebSocket 回放
- 本地 Catalog 自动探测
- NT runtime 到前端页面的实时桥接

## 面试演示怎么启动

如果只是想最快看到效果，优先用这一条：

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_demo.ps1
```

然后打开：

- [http://127.0.0.1:8050](http://127.0.0.1:8050)

这条脚本会自动完成两件事：

- 启动本地演示数据流
- 启动 dashboard Web 服务

面试时通常只需要这一个脚本，不需要再手动启动别的服务。

## 需不需要 Docker

不需要。

当前这个项目没有依赖 Docker，也没有要求先起容器。  
脚本直接在本机 Python 环境里启动：

- `run.ps1`
- `run_live_demo.ps1`
- `run_live_binance.ps1`

所以如果您只是打开项目、运行演示，只要本机有可用的 Python 环境和依赖，就不需要打开 Docker。

## 您需要做什么

分两种情况：

1. 如果您在当前这台已经准备好的机器上演示

那基本只需要：

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_demo.ps1
```

然后打开浏览器即可。

2. 如果您在另一台全新的机器上演示

那不能只靠“双击脚本”就保证成功，还需要先满足运行环境：

- 有 Python
- 能找到 NautilusTrader 对应解释器
- 已安装 `market_dashboard/requirements.txt` 里的依赖
- 如果要跑真实 NT / Binance 演示，还要有对应网络或运行环境

也就是说：

- 在当前这套环境里，您基本只要运行脚本
- 在全新机器里，仍然需要先配 Python 环境
- 两种情况下都不需要 Docker

## 三种启动方式

### 1. 历史模式

```powershell
cd D:\NautilusTrader
.\market_dashboard\run.ps1
```

用途：

- 查看历史样例数据
- 查看合成数据
- 自动读取本机已有 NT Catalog
- 支持历史回放

适合：

- 演示界面结构
- 演示历史数据能力
- 不依赖外网

### 2. 本地实时演示模式

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_demo.ps1
```

用途：

- 启动本地模拟实时流
- 演示实时模式界面
- 演示 WebSocket 推送和动态图表

适合：

- 面试现场快速展示
- 不想依赖交易所网络
- 不想依赖真实账户或真实 NT 节点

说明：

- 这不是交易所真实行情
- 也不是 Docker 服务
- 它会自动启动一个本地 demo emitter，并把事件写到 `runtime/live_bridge/events.jsonl`

### 3. Binance 公共行情模式

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_live_binance.ps1
```

用途：

- 通过 NautilusTrader 桥接 Binance 公共行情
- 演示真实外部市场数据接入

适合：

- 想展示真实市场行情接入能力

注意：

- 机器必须能访问 Binance 公共接口
- 如果网络不通，页面能打开，但可能不会有实时数据

可选环境变量：

```powershell
$env:NT_DASHBOARD_BINANCE_ACCOUNT_TYPE = "futures"
$env:NT_DASHBOARD_BINANCE_SYMBOL = "BTCUSDT-PERP"
```

## 默认访问地址

默认端口是 `8050`：

- [http://127.0.0.1:8050](http://127.0.0.1:8050)
- [http://127.0.0.1:8050/docs](http://127.0.0.1:8050/docs)

如果端口被占用，可以改：

```powershell
$env:NT_DASHBOARD_PORT = "8051"
.\market_dashboard\run_live_demo.ps1
```

## Python 解释器如何解析

脚本会优先通过 [Resolve-NTPython.ps1](./Resolve-NTPython.ps1) 查找解释器，顺序大致是：

1. `NT_PYTHON`
2. `NautilusTrader_main\nautilus_trader\.venv\Scripts\python.exe`
3. 本机已有的 `NautilusTrader` conda 环境
4. 系统默认 `python`

如果脚本找不到解释器，可以手动指定：

```powershell
$env:NT_PYTHON = "D:\your_python_path\python.exe"
.\market_dashboard\run_live_demo.ps1
```

## 历史数据来源

历史模式会自动聚合以下数据源：

- 仓库内置样例
- 合成样例
- 本机已存在的 NT Catalog

如果想先确认本机有没有可读的 NT Catalog，可以运行：

```powershell
cd D:\NautilusTrader
.\market_dashboard\run_nt_catalog_probe.ps1
```

输出文件在：

```text
D:\NautilusTrader\market_dashboard\runtime\catalog_probe\summary.json
```

重点看：

- `catalog_status.catalog_count`
- `datasets`

如果 `catalog_count > 0` 且 `datasets` 非空，说明本机已经存在可以直接接入的 NT 历史数据。

## 实时模式如何工作

实时模式当前采用文件事件桥：

1. NT runtime 或桥接脚本持续写入 `events.jsonl`
2. 后端持续追尾这个文件
3. 后端把事件转成 snapshot 和 WebSocket 推送
4. 前端实时刷新图表和事件表

当前支持的事件类型：

- `status`
- `quote`
- `trade`
- `bar`
- `instrument_status`

## 事件文件格式

每行一个 JSON：

```json
{"type":"status","payload":{"phase":"started","instrument_id":"EURUSD.SIM"}}
{"type":"quote","payload":{"instrument_id":"EURUSD.SIM","bid":1.0998,"ask":1.1002,"time":"2026-03-24T10:00:05Z"}}
{"type":"trade","payload":{"instrument_id":"EURUSD.SIM","price":1.1005,"amount":3.0,"side":"BUY","time":"2026-03-24T10:00:25Z"}}
{"type":"bar","payload":{"instrument_id":"EURUSD.SIM","open":1.1000,"high":1.1010,"low":1.0995,"close":1.1008,"volume":12.0,"time":"2026-03-24T10:01:00Z"}}
{"type":"instrument_status","payload":{"instrument_id":"EURUSD.SIM","action":"TRADING","detail":"market open","time":"2026-03-24T10:01:03Z"}}
```

支持的时间字段：

- `time`
- `timestamp`
- `ts_event`
- `epoch_ms`
- `ts_init`

## 如果需要从 NT runtime 写事件

可以直接复用：

- [live_bridge.py](./app/live_bridge.py)

示例：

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

如果需要直接复用现成的 NT bridge strategy，可看：

- [nt_dashboard_bridge.py](./tools/nt_dashboard_bridge.py)

## API 一览

- `GET /api/status`
- `GET /api/catalogs`
- `GET /api/datasets`
- `GET /api/series/{dataset_id}?limit=240&interval=1min`
- `WS /ws/replay/{dataset_id}?limit=120&interval=1min&delay_ms=180`
- `GET /api/live/status`
- `GET /api/live/snapshot?limit=240`
- `WS /ws/live?limit=240`

## 当前限制

- 当前 live 模式是 file bridge，不是直接附着到另一个 Python 进程内的 `TradingNode`
- 如果要接真实 NT runtime，需要在对应的 runtime 内主动写事件
- dashboard 当前在实时模式里主要维护 1 分钟 bars
- 如果生产环境写入频率非常高，后续更适合升级为 Redis 或消息总线桥接
