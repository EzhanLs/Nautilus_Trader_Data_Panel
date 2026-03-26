const state = {
  datasets: [],
  selectedDataset: null,
  interval: "1min",
  limit: 240,
  replayDelayMs: 180,
  viewMode: "sample",
  liveAvailable: false,
  liveEnabled: false,
  candles: [],
  previewRows: [],
  pendingPreviewRows: [],
  replaySocket: null,
  liveSocket: null,
  replayActive: false,
  liveConnected: false,
  closeState: null,
  replayRowsTotal: 0,
  replayRowsReceived: 0,
  liveMessagesTotal: 0,
  pendingBars: [],
  viewStart: 0,
  drawFrameId: 0,
  drawTimerId: 0,
  lastDrawAt: 0,
  chartSummaryDirty: false,
  liveUiFrameId: 0,
  liveUiTimerId: 0,
  lastLiveUiAt: 0,
  liveMetricsDirty: false,
  latestLivePhaseText: null,
};

const canvasCache = new WeakMap();
const MAX_DEVICE_PIXEL_RATIO = 2;
const LIVE_CHART_MIN_INTERVAL_MS = 33;
const LIVE_UI_MIN_INTERVAL_MS = 80;
const LIVE_CANDLE_BUFFER_MIN = 2000;
const LIVE_CANDLE_BUFFER_MULTIPLIER = 8;

const priceCanvas = document.getElementById("priceCanvas");
const volumeCanvas = document.getElementById("volumeCanvas");
const viewModeSelect = document.getElementById("viewModeSelect");
const datasetSelect = document.getElementById("datasetSelect");
const intervalSelect = document.getElementById("intervalSelect");
const limitInput = document.getElementById("limitInput");
const replaySpeedSelect = document.getElementById("replaySpeedSelect");
const speedControlLabel = document.getElementById("speedControlLabel");
const loadButton = document.getElementById("loadButton");
const replayButton = document.getElementById("replayButton");
const stopButton = document.getElementById("stopButton");
const interactionHint = document.getElementById("interactionHint");
const modeSummaryTag = document.getElementById("modeSummaryTag");
const modeSummaryTitle = document.getElementById("modeSummaryTitle");
const modeSummaryText = document.getElementById("modeSummaryText");

function withDevicePixels(canvas) {
  const ratio = Math.min(window.devicePixelRatio || 1, MAX_DEVICE_PIXEL_RATIO);
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(1, Math.floor(rect.width));
  const height = Math.max(1, Math.floor(rect.height));
  const pixelWidth = Math.max(1, Math.floor(width * ratio));
  const pixelHeight = Math.max(1, Math.floor(height * ratio));
  const cached = canvasCache.get(canvas);

  if (
    !cached ||
    cached.pixelWidth !== pixelWidth ||
    cached.pixelHeight !== pixelHeight ||
    cached.ratio !== ratio
  ) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    canvasCache.set(canvas, { ctx, width, height, pixelWidth, pixelHeight, ratio });
    return { ctx, width, height };
  }

  return { ctx: cached.ctx, width, height };
}

function clamp(value, minimum, maximum) {
  return Math.max(minimum, Math.min(maximum, value));
}

function formatCompact(value, digits = 2) {
  return Number(value).toLocaleString(undefined, {
    maximumFractionDigits: digits,
  });
}

function setText(id, value) {
  document.getElementById(id).textContent = value;
}

function translateNativeKind(value) {
  const mapping = {
    bars: "K 线",
    quotes: "报价",
    trades: "成交",
  };
  return mapping[value] || value;
}

function translateSourceKind(value) {
  const mapping = {
    "repository-sample": "仓库样例",
    synthetic: "合成数据",
    "nt-catalog": "本地 NT Catalog",
    "nt-live": "NT 实时流",
  };
  return mapping[value] || value;
}

function translateServiceStatus(value) {
  const mapping = {
    ready: "就绪",
  };
  return mapping[value] || value;
}

function translateFeedMode(value) {
  const mapping = {
    "historical-api-with-replay": "历史查询 + WebSocket 回放",
    "historical-api-with-replay-and-nt-catalog": "历史查询 + 回放 + NT Catalog",
  };
  return mapping[value] || value;
}

function translateEngineStatus(value) {
  const mapping = {
    "adapter-only": "适配器模式",
    "catalog-adapter": "Catalog 适配器",
  };
  return mapping[value] || value;
}

function translateStreamState(value) {
  const mapping = {
    idle: "空闲",
    historical: "历史数据",
    live: "实时数据",
    running: "运行中",
    streaming: "流式推送中",
    connecting: "连接中",
    starting: "启动中",
    waiting: "等待数据",
    pending: "准备中",
    subscribed: "已订阅",
    started: "已开始",
    completed: "已完成",
    closed: "已关闭",
    stopped: "已停止",
    disabled: "未启用",
    error: "连接异常",
    "sample-ready": "样例数据就绪",
    "nt-catalog-ready": "NT Catalog 就绪",
  };
  return mapping[value] || value;
}

function translateEventType(value) {
  const mapping = {
    status: "状态",
    quote: "报价",
    trade: "成交",
    bar: "K 线",
    instrument_status: "标的状态",
    snapshot: "快照",
  };
  return mapping[value] || value;
}

function translateProvider(value) {
  const mapping = {
    "nt-runtime": "NT 运行时",
    "nt-file-bridge": "NT 文件桥",
    "demo-live-feed": "本地演示流",
    "binance-bridge": "Binance 桥接",
  };
  return mapping[value] || value;
}

function translateSide(value) {
  const raw = String(value || "").toLowerCase();
  const mapping = {
    buy: "买",
    sell: "卖",
    buyer: "买方",
    seller: "卖方",
    bid: "买盘",
    ask: "卖盘",
  };
  return mapping[raw] || value;
}

function translatePreviewColumn(value) {
  const mapping = {
    type: "事件类型",
    time: "时间",
    epoch_ms: "时间戳(ms)",
    instrument_id: "标的",
    provider: "来源",
    phase: "阶段",
    message: "消息",
    error: "错误",
    bid: "买价",
    ask: "卖价",
    mid: "中间价",
    spread: "价差",
    bid_size: "买量",
    ask_size: "卖量",
    price: "成交价",
    amount: "成交量",
    side: "方向",
    open: "开",
    high: "高",
    low: "低",
    close: "收",
    volume: "量",
    action: "动作",
    detail: "详情",
    connection_status: "连接状态",
    market_status: "市场状态",
  };
  return mapping[value] || value;
}

function translateDatasetLabel(value) {
  if (!value) {
    return "-";
  }

  const directMapping = {
    "EUR/USD æœŸè´§ 1 åˆ†é’Ÿ / K çº¿": "EUR/USD 期货 1 分钟",
    "AUD/USD TrueFX / Quotes": "AUD/USD TrueFX 报价",
    "Synthetic EUR/USD / Quickstart": "EUR/USD 合成样例",
  };

  if (directMapping[value]) {
    return directMapping[value];
  }

  return String(value)
    .replace(/ NT Catalog Bars$/u, " NT Catalog K线")
    .replace(/ NT Catalog Quotes$/u, " NT Catalog 报价")
    .replace(/ NT Catalog Trades$/u, " NT Catalog 成交")
    .replace(/ Live$/u, " 实时流");
}

function translateDatasetDescription(value) {
  if (!value) {
    return "";
  }

  const directMapping = {
    "ä»“åº“å†…ç½®çš„ CME EUR/USD æœŸè´§ 1 åˆ†é’Ÿ bars æ ·ä¾‹ã€‚": "仓库内置的 CME EUR/USD 期货 1 分钟 K 线样例。",
    "ä»“åº“å†…ç½®çš„ AUD/USD quote ticks æ ·ä¾‹ã€‚": "仓库内置的 AUD/USD 报价逐笔样例。",
    "quickstart é£Žæ ¼çš„ synthetic 1 åˆ†é’Ÿ barsã€‚": "Quickstart 风格的 EUR/USD 合成 1 分钟 K 线。",
  };

  if (directMapping[value]) {
    return directMapping[value];
  }

  return String(value)
    .replace(/^Local NautilusTrader catalog data from /u, "本地 NautilusTrader Catalog 数据，来源目录 ")
    .replace(/^NT runtime live bridge output\.$/u, "来自 NT 运行时实时桥接的输出。")
    .replace(/^Streaming events tailed from /u, "从事件文件持续追尾读取的实时流：")
    .replace(/^æœ¬åœ° NautilusTrader catalog æ•°æ®ï¼Œæ¥æºç›®å½• /u, "本地 NautilusTrader Catalog 数据，来源目录 ");
}

function translateVenueValue(value) {
  const raw = String(value || "").toUpperCase();
  const mapping = {
    SIM: "SIM（模拟环境）",
    BINANCE: "BINANCE（币安）",
    TRUEFX: "TRUEFX（报价源）",
    XCME: "XCME（芝商所代码）",
  };
  return mapping[raw] || value || "-";
}

function describeInstrument(instrument, venue) {
  if (!instrument) {
    return "这里显示当前数据对应的完整识别码。";
  }

  if (instrument.includes(".")) {
    const parts = instrument.split(".");
    const suffix = parts[parts.length - 1];
    if (suffix === "SIM" || String(venue || "").toUpperCase() === "SIM") {
      return `格式是“品种.场所代码”；这里的 ${suffix} 表示模拟环境。`;
    }
    return `格式是“品种.场所代码”；最后一段 ${suffix} 表示所属交易场所或环境。`;
  }

  return "这是当前数据的标的代码。";
}

function describeVenue(venue) {
  const raw = String(venue || "").toUpperCase();
  if (!raw) {
    return "这里显示交易所名称或运行环境代码。";
  }
  if (raw === "SIM") {
    return "SIM 表示模拟环境，用来演示或回测，不是真实交易所。";
  }
  if (raw === "BINANCE") {
    return "BINANCE 表示这份数据来自币安相关市场。";
  }
  if (raw === "TRUEFX") {
    return "TRUEFX 表示这份数据来自外汇报价源 TrueFX。";
  }
  if (raw === "XCME") {
    return "XCME 是 CME 相关市场代码，用于标识期货交易场所。";
  }
  return `${raw} 是当前数据使用的交易场所或环境代码。`;
}

function describeSource(dataset) {
  const source = translateSourceKind(dataset.source_kind);
  const native = translateNativeKind(dataset.native_kind);

  if (dataset.source_kind === "repository-sample") {
    return `当前使用仓库内置样例，原始数据类型是${native}。`;
  }
  if (dataset.source_kind === "synthetic") {
    return `当前使用本地生成的合成数据，原始数据类型是${native}。`;
  }
  if (dataset.source_kind === "nt-catalog") {
    return `当前读取本地 NT Catalog，原始数据类型是${native}。`;
  }
  if (dataset.source_kind === "nt-live") {
    return `当前通过 NT 实时桥接接收数据，原始数据类型是${native}。`;
  }
  return `当前来源是${source}，原始数据类型是${native}。`;
}

function describeRows(chartRows, rawRows) {
  if (!rawRows && !chartRows) {
    return "这里会显示当前图表条数与底层原始数据总量。";
  }
  return `当前图表展示 ${chartRows} 条，底层原始数据共 ${rawRows} 条。`;
}

function describeReplayState(stateText) {
  const text = String(stateText || "");

  if (text.includes("连接中")) {
    return "前端正在等待实时连接建立。";
  }
  if (text.includes("流式") || text.includes("已连接") || text.includes("实时")) {
    return "实时数据已经接入，图表会随着新事件继续刷新。";
  }
  if (text.includes("回放") || text.includes("已开始") || text.includes("运行中")) {
    return "历史数据正在按当前速度逐条推送到图表。";
  }
  if (text.includes("等待")) {
    return "连接已建立，但后端暂时还没有收到新的数据事件。";
  }
  if (text.includes("准备") || text.includes("启动")) {
    return "系统正在初始化当前的数据流或回放任务。";
  }
  if (text.includes("异常")) {
    return "连接或数据推送出现异常，需要检查后端或桥接脚本。";
  }
  if (text.includes("已停止") || text.includes("已关闭")) {
    return "当前数据流已经结束，不会继续推送新数据。";
  }
  return "这里显示当前回放或实时连接的运行状态。";
}

function setReplayState(stateText) {
  setText("replayState", stateText);
  setText("replayNote", describeReplayState(stateText));
}

function updateStatusCards(payload) {
  const { dataset, status, summary } = payload;
  const rawRows = dataset.rows ?? summary.chart_rows;
  const stateText = translateStreamState(status.connection_status || status.market_status || "idle");
  setText("instrumentValue", dataset.instrument || "-");
  setText("instrumentNote", describeInstrument(dataset.instrument, dataset.venue));
  setText("venueValue", translateVenueValue(dataset.venue));
  setText("venueNote", describeVenue(dataset.venue));
  setText("sourceValue", `${translateSourceKind(dataset.source_kind)} / ${translateNativeKind(dataset.native_kind)}`);
  setText("sourceNote", describeSource(dataset));
  setText("rowsValue", `${summary.chart_rows} 条图表 / ${rawRows} 条原始数据`);
  setText("rowsNote", describeRows(summary.chart_rows, rawRows));
  setReplayState(stateText);
}

function formatPreviewValue(column, value) {
  if (value === null || value === undefined || value === "") {
    return "-";
  }

  if (column === "type") {
    return translateEventType(value);
  }

  if (column === "provider") {
    return translateProvider(value);
  }

  if (column === "phase" || column === "connection_status" || column === "market_status") {
    return translateStreamState(value);
  }

  if (column === "side") {
    return translateSide(value);
  }

  return value;
}

async function fetchJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }
  return response.json();
}

function populateDatasets(datasets) {
  const historical = datasets.filter((dataset) => dataset.source_kind !== "nt-live");
  datasetSelect.innerHTML = "";

  historical.forEach((dataset) => {
    const option = document.createElement("option");
    option.value = dataset.dataset_id;
    option.textContent = `${translateDatasetLabel(dataset.label)} / ${translateNativeKind(dataset.native_kind)}`;
    datasetSelect.appendChild(option);
  });
}

function renderPreview(rows) {
  const head = document.getElementById("previewHead");
  const body = document.getElementById("previewBody");
  const headFragment = document.createDocumentFragment();
  const bodyFragment = document.createDocumentFragment();

  if (rows.length) {
    const columns = Object.keys(rows[0]);
    const headRow = document.createElement("tr");
    columns.forEach((column) => {
      const th = document.createElement("th");
      th.textContent = translatePreviewColumn(column);
      headRow.appendChild(th);
    });
    headFragment.appendChild(headRow);

    rows.forEach((row) => {
      const tr = document.createElement("tr");
      columns.forEach((column) => {
        const td = document.createElement("td");
        td.textContent = formatPreviewValue(column, row[column]);
        tr.appendChild(td);
      });
      bodyFragment.appendChild(tr);
    });
  }

  head.replaceChildren(headFragment);
  body.replaceChildren(bodyFragment);
}

function flushPendingPreviewRows() {
  if (!state.pendingPreviewRows.length) {
    return;
  }

  const incomingRows = state.pendingPreviewRows.slice().reverse();
  state.pendingPreviewRows = [];
  state.previewRows = incomingRows.concat(state.previewRows).slice(0, 20);
  renderPreview(state.previewRows);
}

function cancelScheduledLiveUi() {
  if (state.liveUiFrameId) {
    window.cancelAnimationFrame(state.liveUiFrameId);
    state.liveUiFrameId = 0;
  }
  if (state.liveUiTimerId) {
    window.clearTimeout(state.liveUiTimerId);
    state.liveUiTimerId = 0;
  }
  state.liveMetricsDirty = false;
  state.latestLivePhaseText = null;
}

function runLiveUiFrame() {
  state.liveUiFrameId = 0;
  state.liveUiTimerId = 0;
  flushPendingPreviewRows();
  if (state.liveMetricsDirty) {
    updateLiveMetrics(state.latestLivePhaseText);
  }
  state.liveMetricsDirty = false;
  state.latestLivePhaseText = null;
  state.lastLiveUiAt = window.performance.now();
}

function queueLiveUiRender({ previewRow = null, phaseText = undefined } = {}) {
  if (previewRow) {
    state.pendingPreviewRows.push(previewRow);
  }

  state.liveMetricsDirty = true;
  if (phaseText !== undefined) {
    state.latestLivePhaseText = phaseText;
  }

  if (state.liveUiFrameId || state.liveUiTimerId) {
    return;
  }

  const elapsed = window.performance.now() - state.lastLiveUiAt;
  if (elapsed < LIVE_UI_MIN_INTERVAL_MS) {
    state.liveUiTimerId = window.setTimeout(() => {
      state.liveUiTimerId = 0;
      if (!state.liveUiFrameId) {
        state.liveUiFrameId = window.requestAnimationFrame(runLiveUiFrame);
      }
    }, LIVE_UI_MIN_INTERVAL_MS - elapsed);
    return;
  }

  state.liveUiFrameId = window.requestAnimationFrame(runLiveUiFrame);
}

function drawGrid(ctx, width, height, padding, rows = 5, cols = 6) {
  ctx.strokeStyle = "rgba(24, 33, 38, 0.08)";
  ctx.lineWidth = 1;
  ctx.beginPath();

  for (let row = 0; row <= rows; row += 1) {
    const y = padding.top + ((height - padding.top - padding.bottom) / rows) * row;
    ctx.moveTo(padding.left, y);
    ctx.lineTo(width - padding.right, y);
  }

  for (let col = 0; col <= cols; col += 1) {
    const x = padding.left + ((width - padding.left - padding.right) / cols) * col;
    ctx.moveTo(x, padding.top);
    ctx.lineTo(x, height - padding.bottom);
  }
  ctx.stroke();
}

function drawScaleLabels(ctx, minPrice, maxPrice, width, height, padding) {
  ctx.fillStyle = "#5b656a";
  ctx.font = '12px "Bahnschrift", sans-serif';
  ctx.textAlign = "right";
  const rows = 4;

  for (let row = 0; row <= rows; row += 1) {
    const y = padding.top + ((height - padding.top - padding.bottom) / rows) * row + 4;
    const value = maxPrice - ((maxPrice - minPrice) / rows) * row;
    ctx.fillText(formatCompact(value, 6), width - 6, y);
  }
}

function drawTimeLabels(ctx, visible, width, height, padding, step) {
  ctx.fillStyle = "#5b656a";
  ctx.font = '11px "Bahnschrift", sans-serif';
  ctx.textAlign = "center";
  const stride = Math.max(1, Math.floor(visible.length / 5));

  for (let index = 0; index < visible.length; index += stride) {
    const item = visible[index];
    const x = padding.left + index * step + step / 2;
    const date = new Date(item.epoch_ms);
    const label = `${String(date.getUTCMonth() + 1).padStart(2, "0")}-${String(date.getUTCDate()).padStart(2, "0")} ${String(date.getUTCHours()).padStart(2, "0")}:${String(date.getUTCMinutes()).padStart(2, "0")}`;
    ctx.fillText(label, x, height - 6);
  }
}

function updateChartSummary() {
  if (!state.candles.length) {
    setText("summaryPriceRange", "价格范围 -");
    setText("summaryVolume", "累计成交量 0");
    return;
  }

  let minPrice = Number.POSITIVE_INFINITY;
  let maxPrice = Number.NEGATIVE_INFINITY;
  let volumeSum = 0;

  for (const item of state.candles) {
    minPrice = Math.min(minPrice, item.low);
    maxPrice = Math.max(maxPrice, item.high);
    volumeSum += item.volume;
  }

  setText("summaryPriceRange", `价格范围 ${formatCompact(minPrice, 6)} - ${formatCompact(maxPrice, 6)}`);
  setText("summaryVolume", `累计成交量 ${formatCompact(volumeSum, 2)}`);
}

function trimLiveCandles() {
  if (state.viewMode !== "live") {
    return;
  }

  const maxCandles = Math.max(LIVE_CANDLE_BUFFER_MIN, state.limit * LIVE_CANDLE_BUFFER_MULTIPLIER);
  if (state.candles.length <= maxCandles) {
    return;
  }

  const dropCount = state.candles.length - maxCandles;
  state.candles = state.candles.slice(dropCount);
  state.viewStart = Math.max(0, state.viewStart - dropCount);
}

function drawChart() {
  const { ctx: priceCtx, width: priceWidth, height: priceHeight } = withDevicePixels(priceCanvas);
  const { ctx: volumeCtx, width: volumeWidth, height: volumeHeight } = withDevicePixels(volumeCanvas);

  priceCtx.clearRect(0, 0, priceWidth, priceHeight);
  volumeCtx.clearRect(0, 0, volumeWidth, volumeHeight);

  if (!state.candles.length) {
    return;
  }

  const visibleCount = Math.min(state.candles.length, state.limit);
  const maxStart = Math.max(0, state.candles.length - visibleCount);
  state.viewStart = Math.min(state.viewStart, maxStart);
  const visible = state.candles.slice(state.viewStart, state.viewStart + visibleCount);

  if (!visible.length) {
    return;
  }

  const pricePadding = { top: 16, right: 68, bottom: 12, left: 12 };
  const volumePadding = { top: 10, right: 14, bottom: 24, left: 12 };
  const chartWidth = priceWidth - pricePadding.left - pricePadding.right;
  const chartHeight = priceHeight - pricePadding.top - pricePadding.bottom;
  const volumeChartHeight = volumeHeight - volumePadding.top - volumePadding.bottom;
  let minPrice = Number.POSITIVE_INFINITY;
  let maxPrice = Number.NEGATIVE_INFINITY;
  let maxVolume = 1;

  for (const item of visible) {
    minPrice = Math.min(minPrice, item.low);
    maxPrice = Math.max(maxPrice, item.high);
    maxVolume = Math.max(maxVolume, item.volume);
  }

  const priceSpan = Math.max(maxPrice - minPrice, 1e-9);
  const step = chartWidth / Math.max(visible.length, 1);
  const candleWidth = Math.max(3, step * 0.64);

  drawGrid(priceCtx, priceWidth, priceHeight, pricePadding);
  drawGrid(volumeCtx, volumeWidth, volumeHeight, volumePadding, 3, 6);

  visible.forEach((item, index) => {
    const x = pricePadding.left + index * step + step / 2;
    const color = item.close >= item.open ? "#17796c" : "#bb3f3f";
    const wickTop = pricePadding.top + ((maxPrice - item.high) / priceSpan) * chartHeight;
    const wickBottom = pricePadding.top + ((maxPrice - item.low) / priceSpan) * chartHeight;
    const openY = pricePadding.top + ((maxPrice - item.open) / priceSpan) * chartHeight;
    const closeY = pricePadding.top + ((maxPrice - item.close) / priceSpan) * chartHeight;
    const bodyTop = Math.min(openY, closeY);
    const bodyHeight = Math.max(Math.abs(closeY - openY), 1.5);

    priceCtx.strokeStyle = color;
    priceCtx.lineWidth = 1.25;
    priceCtx.beginPath();
    priceCtx.moveTo(x, wickTop);
    priceCtx.lineTo(x, wickBottom);
    priceCtx.stroke();

    priceCtx.fillStyle = color;
    priceCtx.fillRect(x - candleWidth / 2, bodyTop, candleWidth, bodyHeight);

    const volumeBarHeight = (item.volume / maxVolume) * volumeChartHeight;
    volumeCtx.fillStyle = item.close >= item.open ? "rgba(23, 121, 108, 0.72)" : "rgba(187, 63, 63, 0.72)";
    volumeCtx.fillRect(x - candleWidth / 2, volumeHeight - volumePadding.bottom - volumeBarHeight, candleWidth, volumeBarHeight);
  });

  drawScaleLabels(priceCtx, minPrice, maxPrice, priceWidth, priceHeight, pricePadding);
  drawTimeLabels(volumeCtx, visible, volumeWidth, volumeHeight, volumePadding, step);
}

function flushPendingBars() {
  if (!state.pendingBars.length) {
    return false;
  }

  for (const bar of state.pendingBars) {
    const last = state.candles[state.candles.length - 1];
    if (last && last.epoch_ms === bar.epoch_ms) {
      state.candles[state.candles.length - 1] = bar;
    } else {
      state.candles.push(bar);
    }
  }

  state.pendingBars = [];
  trimLiveCandles();
  state.viewStart = Math.max(0, state.candles.length - Math.min(state.limit, state.candles.length));
  return true;
}

function cancelScheduledChartDraw() {
  if (state.drawFrameId) {
    window.cancelAnimationFrame(state.drawFrameId);
    state.drawFrameId = 0;
  }
  if (state.drawTimerId) {
    window.clearTimeout(state.drawTimerId);
    state.drawTimerId = 0;
  }
  state.chartSummaryDirty = false;
}

function runChartDraw() {
  state.drawFrameId = 0;
  state.drawTimerId = 0;
  const changed = flushPendingBars();
  drawChart();
  if (changed || state.chartSummaryDirty) {
    updateChartSummary();
  }
  state.chartSummaryDirty = false;
  state.lastDrawAt = window.performance.now();
}

function queueChartDraw(summaryDirty = false) {
  state.chartSummaryDirty = state.chartSummaryDirty || summaryDirty;

  if (state.drawFrameId || state.drawTimerId) {
    return;
  }

  const minInterval = state.viewMode === "live" ? LIVE_CHART_MIN_INTERVAL_MS : 0;
  const elapsed = window.performance.now() - state.lastDrawAt;

  if (minInterval > 0 && elapsed < minInterval) {
    state.drawTimerId = window.setTimeout(() => {
      state.drawTimerId = 0;
      if (!state.drawFrameId) {
        state.drawFrameId = window.requestAnimationFrame(runChartDraw);
      }
    }, minInterval - elapsed);
    return;
  }

  state.drawFrameId = window.requestAnimationFrame(runChartDraw);
}

function updateModeSummary() {
  if (state.viewMode === "live") {
    modeSummaryTag.textContent = "实时模式";
    modeSummaryTitle.textContent = state.liveEnabled
      ? (state.liveConnected ? "当前已连接 NT 实时行情" : "当前正在等待连接 NT 实时流")
      : "实时模式未启用";

    if (!state.liveEnabled) {
      modeSummaryText.textContent = "后端未开启实时桥接，页面当前只能展示历史样例数据。要使用实时流，请先启动 NT bridge 或演示流，并设置对应环境变量。";
    } else if (state.liveConnected) {
      modeSummaryText.textContent = "页面已通过 WebSocket 接收 NautilusTrader bridge 推送的最新事件，图表和事件表会随着新数据持续刷新。";
    } else {
      modeSummaryText.textContent = "实时模式会先拉取最新快照，再持续订阅 NautilusTrader bridge 的实时事件流。若长时间无数据，请检查 bridge 是否已启动并持续写入事件文件。";
    }
    return;
  }

  modeSummaryTag.textContent = "样例模式";
  modeSummaryTitle.textContent = "当前是历史样例数据";
  modeSummaryText.textContent = "这一模式会读取仓库样例、合成数据和 NT Catalog 中的历史数据，支持查看历史 K 线并手动回放。";
}

function syncModeUi() {
  const liveMode = state.viewMode === "live";
  datasetSelect.disabled = liveMode;
  intervalSelect.disabled = liveMode;
  replaySpeedSelect.disabled = liveMode;
  speedControlLabel.textContent = liveMode ? "实时状态" : "回放速度";
  replayButton.textContent = liveMode ? "连接实时流" : "开始回放";
  interactionHint.textContent = liveMode
    ? "实时模式通过 NautilusTrader bridge 的 WebSocket 推送刷新图表。若页面长时间没有变化，请检查桥接脚本、事件文件和订阅状态。"
    : "滚轮可缩放显示条数，按住鼠标左键拖动可平移图表。样例模式下可反复回放同一批历史数据。";

  if (liveMode) {
    setText("metricLabelPrimary", "实时消息数");
    setText("metricLabelSecondary", "连接状态");
    setText("metricLabelTertiary", "数据来源");
    setText("renderStrategyValue", "帧合并 + 批量刷新");
    replayButton.disabled = !state.liveEnabled;
  } else {
    setText("metricLabelPrimary", "回放进度");
    setText("metricLabelSecondary", "发送频率");
    setText("metricLabelTertiary", "渲染策略");
    setText("renderStrategyValue", "按帧批量刷新");
    replayButton.disabled = state.replayActive;
  }

  updateModeSummary();
}

function updateHistoricalMetrics() {
  setText("replayProgress", `${state.replayRowsReceived} / ${state.replayRowsTotal}`);
  setText("replayDelayValue", `${state.replayDelayMs} ms/条`);
}

function updateLiveMetrics(phaseText = null) {
  setText("replayProgress", `${state.liveMessagesTotal} 条`);
  setText("replayDelayValue", phaseText || (state.liveConnected ? "已连接" : "未连接"));
}

function updateView(payload) {
  const { dataset } = payload;
  state.previewRows = payload.preview || [];
  state.pendingPreviewRows = [];
  updateStatusCards(payload);
  setText("datasetDescription", translateDatasetDescription(dataset.description));
  setText("chartTitle", translateDatasetLabel(dataset.label));
  renderPreview(state.previewRows);
  queueChartDraw(true);
}

function resetHistoricalReplayState() {
  state.replayRowsTotal = 0;
  state.replayRowsReceived = 0;
  updateHistoricalMetrics();
}

function resetLiveState() {
  state.liveMessagesTotal = 0;
  state.pendingPreviewRows = [];
  state.liveMetricsDirty = false;
  state.latestLivePhaseText = null;
  updateLiveMetrics("未连接");
}

function stopReplay(stateText = "空闲") {
  state.closeState = stateText;
  state.replayActive = false;
  state.pendingBars = [];
  cancelScheduledChartDraw();

  if (state.replaySocket) {
    state.replaySocket.close();
    state.replaySocket = null;
  }

  stopButton.disabled = true;
  replayButton.disabled = false;
  setReplayState(stateText);
  updateModeSummary();
}

function disconnectLiveStream(stateText = "已关闭") {
  state.closeState = stateText;
  state.liveConnected = false;
  state.pendingBars = [];
  state.pendingPreviewRows = [];
  cancelScheduledChartDraw();
  cancelScheduledLiveUi();
  if (state.liveSocket) {
    state.liveSocket.close();
    state.liveSocket = null;
  }
  stopButton.disabled = true;
  syncModeUi();
  setReplayState(stateText);
  updateLiveMetrics(stateText);
  updateModeSummary();
}

function stopActiveStream(stateText = "已停止") {
  if (state.viewMode === "live") {
    disconnectLiveStream(stateText);
  } else {
    stopReplay(stateText);
  }
}

function stopAllStreams(stateText = "已停止") {
  if (state.replaySocket || state.replayActive) {
    stopReplay(stateText);
  }
  if (state.liveSocket || state.liveConnected) {
    disconnectLiveStream(stateText);
  }
}

async function loadHistoricalSeries() {
  state.selectedDataset = datasetSelect.value;
  state.interval = intervalSelect.value;
  state.limit = clamp(Number(limitInput.value) || 240, 40, 500);
  state.replayDelayMs = clamp(Number(replaySpeedSelect.value) || 180, 30, 3000);
  limitInput.value = state.limit;

  const payload = await fetchJson(`/api/series/${state.selectedDataset}?limit=${state.limit}&interval=${state.interval}`);
  state.pendingBars = [];
  state.candles = payload.bars;
  state.viewStart = Math.max(0, state.candles.length - Math.min(state.candles.length, state.limit));
  updateView(payload);
  updateHistoricalMetrics();
}

async function loadLiveSnapshot() {
  state.limit = clamp(Number(limitInput.value) || 240, 40, 500);
  limitInput.value = state.limit;

  const payload = await fetchJson(`/api/live/snapshot?limit=${state.limit}`);
  state.pendingBars = [];
  state.candles = payload.bars;
  state.viewStart = Math.max(0, state.candles.length - Math.min(state.candles.length, state.limit));
  updateView(payload);
  updateLiveMetrics(payload.status.connection_status ? translateStreamState(payload.status.connection_status) : null);
}

async function loadCurrentMode() {
  stopAllStreams("空闲");
  if (state.viewMode === "live") {
    await loadLiveSnapshot();
    syncModeUi();
    if (state.liveEnabled) {
      connectLiveStream();
    }
    return;
  }

  await loadHistoricalSeries();
  syncModeUi();
}

function startReplay() {
  stopAllStreams("空闲");
  stopReplay("启动中");
  state.selectedDataset = datasetSelect.value;
  state.interval = intervalSelect.value;
  state.limit = clamp(Number(limitInput.value) || 240, 40, 500);
  state.replayDelayMs = clamp(Number(replaySpeedSelect.value) || 180, 30, 3000);
  state.replayActive = true;
  state.candles = [];
  state.previewRows = [];
  state.pendingPreviewRows = [];
  state.pendingBars = [];
  state.viewStart = 0;
  cancelScheduledChartDraw();
  cancelScheduledLiveUi();
  resetHistoricalReplayState();
  drawChart();
  renderPreview([]);
  updateChartSummary();

  replayButton.disabled = true;
  stopButton.disabled = false;
  setReplayState("启动中");
  updateModeSummary();

  const url = new URL(`/ws/replay/${state.selectedDataset}`, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.searchParams.set("limit", String(state.limit));
  url.searchParams.set("interval", state.interval);
  url.searchParams.set("delay_ms", String(state.replayDelayMs));
  state.replaySocket = new WebSocket(url);

  state.replaySocket.onmessage = (event) => {
    const message = JSON.parse(event.data);

    if (message.type === "status") {
      const phase = message.payload.phase;
      if (phase === "started") {
        state.replayRowsTotal = Number(message.payload.rows) || 0;
        state.replayRowsReceived = 0;
        updateHistoricalMetrics();
      }

      if (phase === "completed") {
        flushPendingBars();
        drawChart();
        updateChartSummary();
        state.replayRowsReceived = state.replayRowsTotal;
        state.replayActive = false;
        updateHistoricalMetrics();
        stopButton.disabled = true;
        replayButton.disabled = false;
        updateModeSummary();
      }

      setReplayState(translateStreamState(phase));
      return;
    }

    if (message.type === "bar") {
      state.pendingBars.push(message.payload);
      state.replayRowsReceived += 1;
      updateHistoricalMetrics();
      queueChartDraw(true);
    }
  };

  state.replaySocket.onerror = () => {
    stopReplay("连接异常");
  };

  state.replaySocket.onclose = () => {
    const nextState = state.closeState || (state.replayActive ? "已关闭" : document.getElementById("replayState").textContent);
    state.replaySocket = null;
    state.replayActive = false;
    state.closeState = null;
    stopButton.disabled = true;
    replayButton.disabled = false;
    setReplayState(nextState);
    updateModeSummary();
  };
}

function handleLiveEvent(type, payload) {
  if (type === "snapshot") {
    state.candles = payload.bars || [];
    state.previewRows = payload.preview || [];
    state.pendingPreviewRows = [];
    state.viewStart = Math.max(0, state.candles.length - Math.min(state.candles.length, state.limit));
    updateView(payload);
    return;
  }

  if (type === "status") {
    const phase = payload.phase || payload.connection_status || "idle";
    setReplayState(translateStreamState(phase));
    queueLiveUiRender({ phaseText: translateStreamState(phase) });
    return;
  }

  state.liveMessagesTotal += 1;
  queueLiveUiRender();

  if (type === "bar") {
    state.pendingBars.push(payload);
    queueChartDraw(true);
    return;
  }

  if (type === "instrument_status" && payload.action) {
    setReplayState(payload.action);
    queueLiveUiRender({ previewRow: { type, ...payload }, phaseText: payload.action });
    return;
  }

  queueLiveUiRender({ previewRow: { type, ...payload } });
}

function connectLiveStream() {
  if (!state.liveEnabled) {
    setReplayState("未启用");
    return;
  }

  stopAllStreams("空闲");
  disconnectLiveStream("启动中");
  stopButton.disabled = false;
  setReplayState("连接中");
  updateLiveMetrics("连接中");
  updateModeSummary();

  const url = new URL("/ws/live", window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.searchParams.set("limit", String(state.limit));
  state.liveSocket = new WebSocket(url);

  state.liveSocket.onopen = () => {
    state.liveConnected = true;
    stopButton.disabled = false;
    syncModeUi();
    updateLiveMetrics("已连接");
    updateModeSummary();
  };

  state.liveSocket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    handleLiveEvent(message.type, message.payload);
  };

  state.liveSocket.onerror = () => {
    disconnectLiveStream("连接异常");
  };

  state.liveSocket.onclose = () => {
    const nextState = state.closeState || (state.liveConnected ? "已关闭" : document.getElementById("replayState").textContent);
    state.liveSocket = null;
    state.liveConnected = false;
    state.closeState = null;
    stopButton.disabled = true;
    syncModeUi();
    setReplayState(nextState);
    updateLiveMetrics(nextState);
    updateModeSummary();
  };
}

function startPrimaryAction() {
  if (state.viewMode === "live") {
    connectLiveStream();
  } else {
    startReplay();
  }
}

function bindInteraction() {
  let dragging = false;
  let lastX = 0;

  const handleWheel = (event) => {
    event.preventDefault();
    if (!state.candles.length) {
      return;
    }

    const next = event.deltaY < 0 ? state.limit - 20 : state.limit + 20;
    state.limit = clamp(next, 40, 500);
    limitInput.value = state.limit;
    queueChartDraw();
  };

  const handleDown = (event) => {
    dragging = true;
    lastX = event.clientX;
  };

  const handleMove = (event) => {
    if (!dragging || !state.candles.length) {
      return;
    }

    const delta = event.clientX - lastX;
    lastX = event.clientX;
    const visibleCount = Math.min(state.candles.length, state.limit);
    const rect = priceCanvas.getBoundingClientRect();
    const step = rect.width / Math.max(visibleCount, 1);
    const shift = Math.round(delta / Math.max(step, 1));
    state.viewStart = clamp(state.viewStart - shift, 0, Math.max(0, state.candles.length - visibleCount));
    queueChartDraw();
  };

  const handleUp = () => {
    dragging = false;
  };

  [priceCanvas, volumeCanvas].forEach((canvas) => {
    canvas.addEventListener("wheel", handleWheel, { passive: false });
    canvas.addEventListener("pointerdown", handleDown);
  });

  window.addEventListener("pointermove", handleMove);
  window.addEventListener("pointerup", handleUp);
}

async function init() {
  const [status, datasets] = await Promise.all([
    fetchJson("/api/status"),
    fetchJson("/api/datasets"),
  ]);

  setText("serviceStatus", translateServiceStatus(status.service_status));
  setText("feedMode", translateFeedMode(status.feed_mode));
  setText("engineStatus", translateEngineStatus(status.engine_status));

  state.datasets = datasets;
  state.liveEnabled = Boolean(status.live && status.live.enabled);
  state.liveAvailable = Boolean(status.live && status.live.available);
  state.replayDelayMs = clamp(Number(replaySpeedSelect.value) || 180, 30, 3000);
  populateDatasets(datasets);

  if (!state.liveEnabled) {
    viewModeSelect.options[1].disabled = true;
  }

  datasetSelect.value = status.default_dataset;
  state.selectedDataset = status.default_dataset;

  resetHistoricalReplayState();
  resetLiveState();
  syncModeUi();
  await loadCurrentMode();
  bindInteraction();
}

loadButton.addEventListener("click", loadCurrentMode);
replayButton.addEventListener("click", startPrimaryAction);
stopButton.addEventListener("click", () => stopActiveStream("已停止"));
datasetSelect.addEventListener("change", loadCurrentMode);
intervalSelect.addEventListener("change", loadCurrentMode);
limitInput.addEventListener("change", loadCurrentMode);
replaySpeedSelect.addEventListener("change", () => {
  state.replayDelayMs = clamp(Number(replaySpeedSelect.value) || 180, 30, 3000);
  updateHistoricalMetrics();
});
viewModeSelect.addEventListener("change", async () => {
  state.viewMode = viewModeSelect.value;
  syncModeUi();
  if (state.viewMode === "live") {
    resetLiveState();
  } else {
    resetHistoricalReplayState();
  }
  await loadCurrentMode();
});
window.addEventListener("resize", () => queueChartDraw(false));

init().catch((error) => {
  console.error(error);
  setText("chartTitle", "加载数据失败");
  setReplayState("连接异常");
});
