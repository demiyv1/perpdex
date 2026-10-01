import path from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";

const here = path.dirname(fileURLToPath(import.meta.url));
const output = path.join(here, "..", "public", "research", "variational", "2026-09");

const palette = {
  background: "#08131e",
  panel: "#0d1d2b",
  grid: "#20364a",
  border: "#31495f",
  text: "#dce9f7",
  muted: "#7f98b0",
  blue: "#78aee8",
  teal: "#55c99d",
  amber: "#dfb55b",
  slate: "#4b6176",
};

const font = "PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, sans-serif";

const tvl = [{"d":"08-31","public":164.285635,"official":null},{"d":"09-01","public":163.669066,"official":null},{"d":"09-02","public":169.668975,"official":null},{"d":"09-03","public":180.764998,"official":null},{"d":"09-04","public":185.351146,"official":null},{"d":"09-05","public":187.910881,"official":null},{"d":"09-06","public":195.810028,"official":null},{"d":"09-07","public":192.770303,"official":null},{"d":"09-08","public":190.632631,"official":null},{"d":"09-09","public":192.157569,"official":null},{"d":"09-10","public":188.953359,"official":null},{"d":"09-11","public":193.943222,"official":null},{"d":"09-12","public":194.026517,"official":null},{"d":"09-13","public":188.877092,"official":null},{"d":"09-14","public":196.916582,"official":null},{"d":"09-15","public":192.141906,"official":null},{"d":"09-16","public":200.897961,"official":null},{"d":"09-17","public":212.719245,"official":null},{"d":"09-18","public":223.587382,"official":224.255568},{"d":"09-19","public":222.07139,"official":222.043416},{"d":"09-20","public":226.322709,"official":226.168071},{"d":"09-21","public":230.140434,"official":230.3294},{"d":"09-22","public":235.780459,"official":235.787267},{"d":"09-23","public":222.529087,"official":222.48136},{"d":"09-24","public":241.642263,"official":241.517527},{"d":"09-25","public":251.701547,"official":251.692991},{"d":"09-26","public":255.010733,"official":254.996737},{"d":"09-27","public":254.706316,"official":254.07908},{"d":"09-28","public":254.822832,"official":254.743478},{"d":"09-29","public":258.111671,"official":257.89903},{"d":"09-30","public":264.621632,"official":264.759514}];
const mix = [{"d":"09-14","swap":1.291549,"other":0.793649,"share":61.938922,"weekend":false},{"d":"09-15","swap":0.881033,"other":0.861967,"share":50.546927,"weekend":false},{"d":"09-16","swap":1.333348,"other":0.748951,"share":64.032509,"weekend":false},{"d":"09-17","swap":0.970808,"other":0.743896,"share":56.61664,"weekend":false},{"d":"09-18","swap":1.438314,"other":1.372507,"share":51.170591,"weekend":false},{"d":"09-19","swap":0,"other":1.022903,"share":0,"weekend":true},{"d":"09-20","swap":0.143841,"other":1.032155,"share":12.231422,"weekend":true},{"d":"09-21","swap":2.315827,"other":1.429596,"share":61.83086,"weekend":false},{"d":"09-22","swap":2.708197,"other":0.916157,"share":74.722203,"weekend":false},{"d":"09-23","swap":2.68444,"other":1.32224,"share":66.999103,"weekend":false},{"d":"09-24","swap":1.738935,"other":1.569663,"share":52.558056,"weekend":false},{"d":"09-25","swap":1.511779,"other":1.213639,"share":55.469618,"weekend":false},{"d":"09-26","swap":0,"other":0.863926,"share":0,"weekend":true},{"d":"09-27","swap":0.145589,"other":1.062755,"share":12.048657,"weekend":true},{"d":"09-28","swap":2.033428,"other":1.466304,"share":58.102395,"weekend":false},{"d":"09-29","swap":2.215994,"other":1.320676,"share":62.657642,"weekend":false},{"d":"09-30","swap":2.245806,"other":1.23766,"share":64.470438,"weekend":false}];
const topMarkets = [{"ticker":"US100S","share":34.844851,"swap":true},{"ticker":"BTC","share":19.648897,"swap":false},{"ticker":"ETH","share":9.815219,"swap":false},{"ticker":"US500S","share":9.238206,"swap":true},{"ticker":"XAUS","share":5.976798,"swap":true},{"ticker":"SOL","share":2.420642,"swap":false},{"ticker":"HYPE","share":2.201092,"swap":false},{"ticker":"XAGS","share":1.765668,"swap":true},{"ticker":"ZEC","share":1.350399,"swap":false},{"ticker":"XAU","share":1.255117,"swap":false}];
const event = [{"label":"平均 24h 成交","index":102.901913,"change":2.901913},{"label":"市场 OI 均值","index":112.812527,"change":12.812527},{"label":"Swap 成交","index":96.395272,"change":-3.604728},{"label":"Swap OI","index":121.854577,"change":21.854577},{"label":"日均周转指标","index":91.431133,"change":-8.568867}];
const wallet = [{"d":"09-18","treasury":8.306473,"olp":9.887959},{"d":"09-19","treasury":8.375012,"olp":16.978474},{"d":"09-20","treasury":8.446457,"olp":13.396622},{"d":"09-21","treasury":8.577238,"olp":12.528924},{"d":"09-22","treasury":8.677051,"olp":7.718564},{"d":"09-23","treasury":8.806692,"olp":20.36616},{"d":"09-24","treasury":8.922671,"olp":14.6637},{"d":"09-25","treasury":9.064618,"olp":19.905503},{"d":"09-26","treasury":9.131086,"olp":16.711982},{"d":"09-27","treasury":9.222103,"olp":17.969709},{"d":"09-28","treasury":9.35895,"olp":22.204127},{"d":"09-29","treasury":9.474731,"olp":21.389139},{"d":"09-30","treasury":9.586569,"olp":18.80047}];

function esc(value) {
  return String(value).replace(/[&<>"']/g, character => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" })[character]);
}

function text(x, y, value, options = {}) {
  const { size = 24, fill = palette.text, anchor = "start", weight = 400, opacity = 1, family = font } = options;
  return `<text x="${x}" y="${y}" fill="${fill}" opacity="${opacity}" text-anchor="${anchor}" font-family="${family}" font-size="${size}" font-weight="${weight}">${esc(value)}</text>`;
}

function frame(width, height, title, subtitle, body) {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
    <rect width="100%" height="100%" fill="${palette.background}"/>
    <rect x="34" y="34" width="${width - 68}" height="${height - 68}" rx="12" fill="${palette.panel}" stroke="${palette.border}"/>
    ${text(82, 94, title, { size: 34, weight: 650 })}
    ${text(82, 130, subtitle, { size: 17, fill: palette.muted })}
    ${body}
    ${text(width - 68, height - 52, "PerpDEX.io", { size: 18, fill: "#aac5df", anchor: "end", weight: 600, opacity: .24 })}
  </svg>`;
}

function gridY({ left, right, top, bottom, ticks, min, max, format = value => value }) {
  return ticks.map(value => {
    const y = bottom - ((value - min) / (max - min)) * (bottom - top);
    return `<line x1="${left}" y1="${y}" x2="${right}" y2="${y}" stroke="${palette.grid}" stroke-width="1"/>${text(left - 16, y + 6, format(value), { size: 16, fill: palette.muted, anchor: "end" })}`;
  }).join("");
}

function linePath(values, x, y) {
  return values.map((value, index) => `${index ? "L" : "M"}${x(index)} ${y(value)}`).join(" ");
}

async function writePng(name, svg, width, height) {
  await sharp(Buffer.from(svg)).resize(width, height).png({ compressionLevel: 9 }).toFile(path.join(output, name));
}

async function renderTvl() {
  const width = 1600, height = 720, left = 110, right = 1515, top = 185, bottom = 610;
  const x = index => left + index * (right - left) / (tvl.length - 1);
  const y = value => bottom - (value - 150) / 130 * (bottom - top);
  const publicLine = `<path d="${linePath(tvl.map(row => row.public), x, y)}" fill="none" stroke="${palette.blue}" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>`;
  const officialDots = tvl.map((row, index) => row.official == null ? "" : `<circle cx="${x(index)}" cy="${y(row.official)}" r="5" fill="${palette.teal}" stroke="${palette.panel}" stroke-width="2"/>`).join("");
  const xLabels = tvl.map((row, index) => index % 5 === 0 || index === tvl.length - 1 ? text(x(index), bottom + 34, row.d, { size: 15, fill: palette.muted, anchor: "middle" }) : "").join("");
  const markerX = x(tvl.findIndex(row => row.d === "09-24"));
  const body = `${gridY({ left, right, top, bottom, ticks: [160, 180, 200, 220, 240, 260, 280], min: 150, max: 280, format: value => `$${value}M` })}
    <line x1="${markerX}" y1="${top}" x2="${markerX}" y2="${bottom}" stroke="${palette.amber}" stroke-dasharray="8 8" opacity=".75"/>
    ${publicLine}${officialDots}${xLabels}
    <line x1="1050" y1="106" x2="1100" y2="106" stroke="${palette.blue}" stroke-width="5"/>${text(1115, 112, "公开历史序列", { size: 17, fill: palette.muted })}
    <circle cx="1302" cy="106" r="5" fill="${palette.teal}"/>${text(1318, 112, "官方 API 观察值", { size: 17, fill: palette.muted })}`;
  await writePng("01_tvl_perpdex_dark_v1.png", frame(width, height, "9 月 TVL 呈上升趋势", "公开历史序列与官方 API 重叠观察 · 单位：USD", body), width, height);
}

async function renderMix() {
  const width = 1600, height = 980, left = 110, right = 1515, top = 185, barBottom = 590, shareTop = 685, shareBottom = 875;
  const step = (right - left) / mix.length;
  const barWidth = step * .62;
  const yBar = value => barBottom - value / 4.25 * (barBottom - top);
  const yShare = value => shareBottom - value / 100 * (shareBottom - shareTop);
  const weekend = mix.map((row, index) => row.weekend ? `<rect x="${left + index * step}" y="${top}" width="${step}" height="${shareBottom - top}" fill="#26394b" opacity=".28"/>` : "").join("");
  const bars = mix.map((row, index) => {
    const x = left + index * step + (step - barWidth) / 2;
    const swapY = yBar(row.swap);
    const totalY = yBar(row.swap + row.other);
    return `<rect x="${x}" y="${swapY}" width="${barWidth}" height="${barBottom - swapY}" fill="${palette.teal}"/><rect x="${x}" y="${totalY}" width="${barWidth}" height="${swapY - totalY}" fill="${palette.slate}"/>`;
  }).join("");
  const shareLine = linePath(mix.map(row => row.share), index => left + index * step + step / 2, yShare);
  const dots = mix.map((row, index) => `<circle cx="${left + index * step + step / 2}" cy="${yShare(row.share)}" r="4" fill="${palette.blue}"/>`).join("");
  const labels = mix.map((row, index) => text(left + index * step + step / 2, shareBottom + 32, row.d, { size: 14, fill: palette.muted, anchor: "middle" })).join("");
  const markerX = left + mix.findIndex(row => row.d === "09-24") * step;
  const body = `${weekend}${gridY({ left, right, top, bottom: barBottom, ticks: [0, 1, 2, 3, 4], min: 0, max: 4.25, format: value => `$${value}B` })}${bars}
    <line x1="${left}" y1="${shareBottom}" x2="${right}" y2="${shareBottom}" stroke="${palette.grid}"/><line x1="${left}" y1="${yShare(50)}" x2="${right}" y2="${yShare(50)}" stroke="${palette.grid}"/>
    ${text(left - 16, yShare(100) + 6, "100%", { size: 15, fill: palette.muted, anchor: "end" })}${text(left - 16, yShare(50) + 6, "50%", { size: 15, fill: palette.muted, anchor: "end" })}${text(left - 16, yShare(0) + 6, "0%", { size: 15, fill: palette.muted, anchor: "end" })}
    <path d="${shareLine}" fill="none" stroke="${palette.blue}" stroke-width="4" stroke-linejoin="round"/>${dots}${labels}
    <line x1="${markerX}" y1="${top}" x2="${markerX}" y2="${shareBottom}" stroke="${palette.amber}" stroke-dasharray="8 8" opacity=".75"/>
    <rect x="1000" y="91" width="20" height="20" fill="${palette.teal}"/>${text(1030, 108, "已识别 Swap", { size: 17, fill: palette.muted })}
    <rect x="1190" y="91" width="20" height="20" fill="${palette.slate}"/>${text(1220, 108, "未分类市场", { size: 17, fill: palette.muted })}
    <line x1="1400" y1="101" x2="1440" y2="101" stroke="${palette.blue}" stroke-width="4"/>${text(1450, 108, "Swap 份额", { size: 17, fill: palette.muted })}`;
  await writePng("02_product_mix_perpdex_dark_v1.png", frame(width, height, "每日成交结构与已识别 Swap 份额", "周末以深色带标识 · 成交额为滚动 24h 快照", body), width, height);
}

async function renderConcentration() {
  const width = 1600, height = 720, left = 210, right = 1480, top = 175, bottom = 625;
  const rowHeight = (bottom - top) / topMarkets.length;
  const x = value => left + value / 40 * (right - left);
  const bars = topMarkets.map((row, index) => {
    const y = top + index * rowHeight + 6;
    return `${text(left - 18, y + 25, row.ticker, { size: 18, fill: palette.text, anchor: "end", weight: 600 })}<rect x="${left}" y="${y}" width="${x(row.share) - left}" height="30" rx="3" fill="${row.swap ? palette.teal : palette.blue}"/>${text(x(row.share) + 12, y + 23, `${row.share.toFixed(1)}%`, { size: 17, fill: palette.text, weight: 600 })}`;
  }).join("");
  const body = `${gridY({ left, right, top: left, bottom: right, ticks: [], min: 0, max: 1 })}${[0, 10, 20, 30, 40].map(value => `<line x1="${x(value)}" y1="${top}" x2="${x(value)}" y2="${bottom}" stroke="${palette.grid}"/>${text(x(value), bottom + 34, `${value}%`, { size: 15, fill: palette.muted, anchor: "middle" })}`).join("")}${bars}
    <rect x="1165" y="91" width="20" height="20" fill="${palette.teal}"/>${text(1196, 108, "Swap（导出分类）", { size: 17, fill: palette.muted })}<rect x="1390" y="91" width="20" height="20" fill="${palette.blue}"/>${text(1420, 108, "未分类", { size: 17, fill: palette.muted })}`;
  await writePng("03_concentration_perpdex_dark_v1.png", frame(width, height, "少数市场贡献主要成交观察值", "2026-09-18 至 2026-09-30 · 观察加权份额", body), width, height);
}

async function renderEvent() {
  const width = 1600, height = 720, left = 120, right = 1510, top = 190, bottom = 600;
  const groupWidth = (right - left) / event.length;
  const y = value => bottom - value / 140 * (bottom - top);
  const body = `${gridY({ left, right, top, bottom, ticks: [0, 20, 40, 60, 80, 100, 120, 140], min: 0, max: 140, format: value => String(value) })}${event.map((row, index) => {
      const center = left + groupWidth * index + groupWidth / 2;
      const preX = center - 45;
      const postX = center + 5;
      return `<rect x="${preX}" y="${y(100)}" width="40" height="${bottom - y(100)}" fill="${palette.slate}"/><rect x="${postX}" y="${y(row.index)}" width="40" height="${bottom - y(row.index)}" fill="${palette.blue}"/>${text(center, bottom + 38, row.label, { size: 16, fill: palette.muted, anchor: "middle" })}${text(postX + 20, y(row.index) - 12, `${row.change >= 0 ? "+" : ""}${row.change.toFixed(1)}%`, { size: 17, fill: row.change >= 0 ? palette.teal : palette.amber, anchor: "middle", weight: 650 })}`;
    }).join("")}
    <rect x="1120" y="91" width="20" height="20" fill="${palette.slate}"/>${text(1150, 108, "9/17–9/23 = 100", { size: 17, fill: palette.muted })}<rect x="1340" y="91" width="20" height="20" fill="${palette.blue}"/>${text(1370, 108, "9/24–9/30", { size: 17, fill: palette.muted })}`;
  await writePng("04_event_comparison_perpdex_dark_v1.png", frame(width, height, "OI 增速高于观察到的成交增速", "两个七日窗口指数比较 · 前窗口 = 100", body), width, height);
}

async function renderWallets() {
  const width = 1600, height = 720, panelTop = 205, panelBottom = 595;
  const panel = (left, right, key, min, max, ticks, title, color) => {
    const x = index => left + index * (right - left) / (wallet.length - 1);
    const y = value => panelBottom - (value - min) / (max - min) * (panelBottom - panelTop);
    return `${text(left, 175, title, { size: 22, weight: 600 })}${gridY({ left, right, top: panelTop, bottom: panelBottom, ticks, min, max, format: value => `$${value}M` })}<path d="${linePath(wallet.map(row => row[key]), x, y)}" fill="none" stroke="${color}" stroke-width="5" stroke-linejoin="round"/>${wallet.map((row, index) => `<circle cx="${x(index)}" cy="${y(row[key])}" r="4" fill="${color}"/>${index % 2 === 0 ? text(x(index), panelBottom + 31, row.d, { size: 13, fill: palette.muted, anchor: "middle" }) : ""}`).join("")}`;
  };
  const body = panel(110, 760, "treasury", 8, 10, [8, 8.5, 9, 9.5, 10], "协议金库 USDC 余额", palette.blue) + panel(900, 1510, "olp", 5, 25, [5, 10, 15, 20, 25], "Core OLP 钱包 USDC 余额", palette.teal);
  await writePng("05_wallet_balances_perpdex_dark_v1.png", frame(width, height, "钱包余额是存量观察，不是收入或利润", "2026-09-18 至 2026-09-30 UTC", body), width, height);
}

async function renderOg() {
  const width = 1200, height = 630;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
    <defs><radialGradient id="glow" cx="90%" cy="0%" r="85%"><stop offset="0" stop-color="#274f76"/><stop offset=".55" stop-color="#10263a"/><stop offset="1" stop-color="#07131e"/></radialGradient></defs>
    <rect width="100%" height="100%" fill="url(#glow)"/><circle cx="1040" cy="82" r="230" fill="none" stroke="#78aee8" stroke-opacity=".18"/><circle cx="1040" cy="82" r="140" fill="none" stroke="#78aee8" stroke-opacity=".12"/>
    ${text(72, 76, "PerpDEX Research", { size: 24, fill: "#8eb7e5", weight: 650 })}${text(72, 139, "Variational", { size: 25, fill: palette.muted, weight: 600 })}
    ${text(72, 220, "2026年9月", { size: 64, weight: 650 })}${text(72, 294, "观察报告", { size: 64, weight: 650 })}
    <line x1="72" y1="346" x2="1128" y2="346" stroke="${palette.border}"/>
    ${text(74, 397, "市场 OI", { size: 20, fill: palette.muted })}${text(74, 449, "+12.8%", { size: 40, fill: palette.teal, weight: 650 })}
    ${text(340, 397, "24h 成交", { size: 20, fill: palette.muted })}${text(340, 449, "+2.9%", { size: 40, fill: palette.teal, weight: 650 })}
    ${text(610, 397, "周转指标", { size: 20, fill: palette.muted })}${text(610, 449, "−8.6%", { size: 40, fill: palette.amber, weight: 650 })}
    ${text(72, 552, "SEPTEMBER 2026 · PARTIAL MONTH COVERAGE", { size: 18, fill: "#8da2b8", weight: 600 })}${text(1128, 552, "PerpDEX.io", { size: 23, fill: "#b9d1e9", anchor: "end", weight: 650 })}
  </svg>`;
  await writePng("variational-2026-09-og.png", svg, width, height);
}

await Promise.all([renderTvl(), renderMix(), renderConcentration(), renderEvent(), renderWallets(), renderOg()]);
console.log(`Rendered September 2026 research assets in ${output}`);
