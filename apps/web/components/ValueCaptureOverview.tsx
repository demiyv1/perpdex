"use client";

import type { CSSProperties } from "react";
import { dexes, type CapturePlatform, type DexId } from "@/lib/dex";
import { formatDecimal } from "@/lib/formatDecimal";
import { CaptureVolumeTrend } from "./CaptureVolumeTrend";
import { useLanguage } from "./Language";
import { useCaptureData, type CaptureData } from "./useCaptureData";
import { PerBillionComparisonTrend, VariationalBusinessTrend } from "./ValueCaptureComparisonCharts";
import styles from "./ValueCaptureOverview.module.css";
import { utcTimestamp } from "@/lib/data-freshness";

const names: Record<string, string> = {
  hyperliquid: "Hyperliquid", aster: "Aster", lighter: "Lighter", variational: "Variational",
};
const sources: Record<DexId, string> = {
  hyperliquid: "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees",
  aster: "https://docs.asterdex.com/usdaster-token/tokenomics",
  lighter: "https://defillama.com/protocol/lighter-perps",
  variational: "https://x.com/i/article/2102929439063765192",
};

function emptyPlatform(id: DexId): CapturePlatform {
  const dex = dexes.find(item => item.id === id)!;
  return {
    id,
    token: dex.symbol,
    unit: id === "aster" ? "USDT" : id === "lighter" ? "USD" : "USDC",
    kind: id === "variational" ? "EXPERIMENTAL_TREASURY_INCREASE_100_PERCENT" : id === "lighter" ? "PUBLIC_AGGREGATOR_BUYBACK" : "OFFICIAL_BUYBACK",
    source: sources[id],
    series: [],
    available_days: 0,
    volume_available_days: 0,
    cumulative_buyback: null,
    cumulative_verified_days: 0,
    cumulative_since: null,
    cumulative_basis: "COMPLETE_CAPTURED_UTC_DAYS_ONLY",
    annualized_reference_7d: null,
    annualized_reference_30d: null,
    annualized_reference_unit: id === "variational" ? "USDC_PER_YEAR" : null,
    data_status: "AWAITING_FIRST_COMPLETE_DAY",
  };
}

function reasonText(platform: CapturePlatform, pick: (zh: string, en: string) => string) {
  if (platform.kind === "EXPERIMENTAL_TREASURY_INCREASE_100_PERCENT") return pick(
    "“金库正向余额增量”是每日 USDC 余额变化的实验参考。Variational 已宣布 TGE 后拟将进入协议金库的收入 100% 用于回购并销毁 VAR，但充值、调拨和其他资金流也会改变余额，因此该指标不是经审计收入或已执行回购。",
    "“Positive treasury balance change” is an experimental reference based on daily USDC balance movements. Variational intends to use 100% of treasury-directed revenue for VAR buy-and-burn after TGE, but deposits, transfers and other flows also change balances, so this is not audited revenue or an executed buyback.",
  );
  if (platform.kind === "PUBLIC_AGGREGATOR_BUYBACK" && platform.data_status === "STALE") return pick(
    "DefiLlama 最近一次成功汇总已超过 48 小时，页面继续保留上次有效回购数据并标记更新延迟；缺失不会按 0 处理。",
    "The latest successful DefiLlama aggregate is over 48 hours old. The last valid buyback data is retained and marked delayed; missing data is not treated as zero.",
  );
  if (platform.kind === "PUBLIC_AGGREGATOR_BUYBACK" && platform.cumulative_buyback) return pick(
    "Lighter 回购金额来自 DefiLlama Holders Revenue，表示 Treasury 在市场买回 LIT 的美元金额；它不代表 LIT 已销毁数量。",
    "Lighter buyback value comes from DefiLlama Holders Revenue and represents USD spent by the treasury buying LIT in the market; it does not measure LIT burned.",
  );
  if (!platform.cumulative_buyback) return pick(
    "等待首个完整 UTC 日的官方回购成交记录。",
    "Awaiting the first complete UTC day of official buyback executions.",
  );
  return pick(
    "累计值只包含最近 90 个 UTC 日内由本站完整采集的成交，不代表协议成立以来的终身回购。",
    "The cumulative value includes only complete executions captured by perpdex.io in the latest 90 UTC days, not protocol-lifetime buybacks.",
  );
}

export function ValueCaptureOverview({ platformId, initialData = null }: { platformId?: DexId; initialData?: CaptureData | null } = {}) {
  const { pick } = useLanguage();
  const { platforms, variationalBusiness, storagePolicy, error, loading } = useCaptureData(true, initialData);
  const expected = platformId ? dexes.filter(dex => dex.id === platformId) : dexes;
  const visible = expected.map(dex => platforms.find(platform => platform.id === dex.id) ?? emptyPlatform(dex.id));
  const latestCapturedAt = platforms.flatMap(platform => platform.series.map(point => point.captured_at).filter((value): value is string => Boolean(value))).sort().at(-1) ?? null;
  const captureFreshness = !latestCapturedAt
    ? "UNAVAILABLE"
    : platforms.some(platform => /STALE|FAILED|INCOMPLETE/.test(platform.data_status))
      ? "STALE"
      : "FRESH";
  return <section className={styles.root}>
    {!platformId && <header className={styles.heading}><div><span className={styles.eyebrow}>PROTOCOL INTELLIGENCE</span><h1>{pick("价值捕获", "Value capture")}</h1><p>{pick("按官方机制记录已核验回购；Variational 采用清晰标注的实验性参考口径，并在每日 UTC 边界保存 24H 成交额。", "Verified buybacks follow official mechanisms; Variational uses a clearly labeled experimental reference, paired with trailing 24-hour volume at each UTC boundary.")}</p></div><span className={styles.daily}>{pick("每日更新", "DAILY UPDATE")}<b>00:10 UTC</b></span></header>}
    <div className={styles.statusRow}><span>{pick("统计窗口", "Window")}: 90D {pick("滚动", "rolling")}</span><span>{pick("本地留存", "Local retention")}: {storagePolicy?.database_retention_days ?? 92}D {pick("循环", "rolling")}</span><span>LAST_UPDATED_AT: {utcTimestamp(latestCapturedAt)}</span><span>{captureFreshness}</span><span className={styles.autoState}>{loading && platforms.length === 0 ? pick("读取已保存快照…", "Loading saved snapshot…") : pick("每日 UTC 0 点日界更新（00:10 采集）", "Updated at the UTC day boundary (captured 00:10)")}</span></div>
    {error && <p role="alert" className={styles.warning}>{pick("数据读取失败；页面保留上一次成功结果。", "Refresh failed; the last successful result is retained.")}</p>}
    <div className={`${styles.platforms} ${platformId ? styles.singlePlatform : ""}`}>
      {visible.map(platform => {
        const dex = dexes.find(item => item.id === platform.id);
        const accent = dex?.color ?? "#9da9bd";
        return <article key={platform.id} style={{ "--capture-accent": accent } as CSSProperties}>
          <span className={styles.platformName}><i>{dex?.mark ?? platform.token.slice(0, 1)}</i>{names[platform.id]} <small>{platform.token}</small></span>
          <span className={styles.cardLabel}>{platform.id === "variational" ? pick("近 90 日金库正向余额增量（实验）", "Positive treasury balance change in latest 90D (experimental)") : platform.id === "lighter" ? pick("累计实际回购金额", "Cumulative actual buyback value") : pick("近 90 日本站完整采集的回购买入", "Buyback purchases completely captured in latest 90D")}</span>
          <strong>{formatDecimal(platform.cumulative_buyback)} <small>{platform.unit}</small></strong>
          <p>{platform.cumulative_since ? platform.id === "variational" ? `${platform.cumulative_since} → UTC · ${pick("90D 实验口径：每日正向余额增量之和", "90D experimental basis: sum of positive daily balance changes")}` : platform.id === "lighter" ? `${platform.cumulative_since} → ${platform.source_latest_day ?? "—"} UTC · DefiLlama Holders Revenue` : `${platform.cumulative_since} → UTC · 90D ${pick("窗口", "window")}` : pick("暂无可核验累计值", "No verified cumulative value")}</p>
          {platform.id === "lighter" && <dl className={`${styles.annualizedMetrics} ${styles.lighterWindows}`}><div><dt>{pick("近 24H 回购", "Buybacks 24h")}</dt><dd>{formatDecimal(platform.buyback_24h)} <small>USD</small></dd></div><div><dt>{pick("近 7D 回购", "Buybacks 7d")}</dt><dd>{formatDecimal(platform.buyback_7d)} <small>USD</small></dd></div><div><dt>{pick("近 30D 回购", "Buybacks 30d")}</dt><dd>{formatDecimal(platform.buyback_30d)} <small>USD</small></dd></div></dl>}
          {platform.id === "variational" && <dl className={styles.annualizedMetrics}><div><dt title={pick("最近 7 个完整日的平均正向余额增量 × 365；不是收益率预测。", "Average positive treasury balance change over the latest 7 complete days × 365; not a return forecast.")}>{pick("7D 日均推算年化额", "7D daily-average annualized amount")}</dt><dd>{formatDecimal(platform.annualized_reference_7d)} <small>USDC/{pick("年", "yr")}</small></dd></div><div><dt title={pick("最近 30 个完整日的平均正向余额增量 × 365；不是收益率预测。", "Average positive treasury balance change over the latest 30 complete days × 365; not a return forecast.")}>{pick("30D 日均推算年化额", "30D daily-average annualized amount")}</dt><dd>{formatDecimal(platform.annualized_reference_30d)} <small>USDC/{pick("年", "yr")}</small></dd></div></dl>}
          <div><span>{platform.cumulative_verified_days} {platform.id === "variational" ? pick("个参考日", "reference days") : pick("个已汇总回购日", "aggregated buyback days")}</span><span>{platform.id === "lighter" ? `${pick("更新", "Updated")} ${utcTimestamp(platform.source_updated_at ?? null)}` : `${platform.volume_available_days}/90 ${pick("个成交额日", "volume days")}`}</span></div>
        </article>;
      })}
    </div>
    <div className={`${styles.chartGrid} ${platformId ? styles.singleChart : ""}`}>
      {visible.map(platform => {
        const dex = dexes.find(item => item.id === platform.id);
        const accent = platform.id === "variational" ? "#a8c8ff" : platform.id === "aster" ? "#e3d5ac" : platform.id === "lighter" ? "#c4cedd" : "#c9f66b";
        const latestVolume = [...platform.series].reverse().find(point => point.volume != null);
        const latestBuyback = [...platform.series].reverse().find(point => point.capture != null);
        const latestCapturePartial = platform.id === "lighter" && latestBuyback?.coverage !== "COMPLETE";
        return <article className={styles.chartCard} key={platform.id} style={{ "--capture-accent": dex?.color ?? accent } as CSSProperties}>
          <header><div><span className={styles.eyebrow}>{platform.id === "variational" ? pick("金库正向余额增量 · 实验参考", "Positive treasury balance change · experimental") : platform.id === "lighter" ? "DEFILLAMA · HOLDERS REVENUE" : pick("官方机制 · 成交核验", "Official mechanism · execution verified")}</span><h2>{names[platform.id]}</h2></div><a href={platform.source} target="_blank" rel="noreferrer">{platform.id === "variational" ? pick("官方最新说明", "Latest official statement") : platform.id === "lighter" ? pick("数据源", "Data source") : pick("官方口径", "Official method")} ↗</a></header>
          <div className={styles.chartMetrics}><div><label>{pick("最新 24H 成交额", "Latest 24H volume")}</label><strong>{formatDecimal(latestVolume?.volume)} <small>USD</small></strong><span>{latestVolume?.day ?? "—"} UTC</span></div><div><label>{platform.id === "variational" ? pick("最新金库正向余额增量（实验）", "Latest positive treasury balance change (experimental)") : pick("最新日回购买入", "Latest daily buyback purchases")}</label><strong>{latestCapturePartial ? `${pick("部分覆盖", "Partial coverage")} · ` : latestBuyback?.estimated ? "≈ " : ""}{formatDecimal(latestBuyback?.capture)} <small>{platform.unit}</small></strong><span>{latestBuyback?.day ?? "—"} UTC{latestCapturePartial ? ` · ${latestBuyback?.coverage}` : ""}</span></div></div>
          <CaptureVolumeTrend points={platform.series} unit={platform.unit} label={names[platform.id]} accent={accent} protocol={platform.id} captureLabel={platform.id === "variational" ? pick("金库正向余额增量（实验参考）", "Positive treasury balance change (experimental reference)") : undefined} />
          <p className={styles.note}>{reasonText(platform, pick)}{platform.id === "lighter" && platform.source_latest_day ? ` ${pick("数据统计截至", "Data through")} ${platform.source_latest_day} UTC。` : ""}</p>
        </article>;
      })}
    </div>
    {!platformId && <article className={`${styles.chartCard} ${styles.comparisonCard}`}>
      <header><div><span className={styles.eyebrow}>NORMALIZED VALUE CAPTURE</span><h2>{pick("每 10 亿美元成交额对应的价值捕获", "Value capture per USD 1B traded")}</h2></div><span className={styles.sourceBadge}>{pick("90D 对比", "90D comparison")}</span></header>
      <p className={styles.chartIntro}>{pick("同一 UTC 日的价值捕获额 ÷ 24H 成交额 × 10 亿美元。Hyperliquid、Aster、Lighter 使用已观测回购买入；Variational 使用实验性的金库正向余额增量，不能视为同等强度的已执行回购证据。", "Same-UTC-day value captured ÷ trailing 24H volume × USD 1 billion. Hyperliquid, Aster and Lighter use observed buyback purchases; Variational uses experimental positive treasury balance change, which is not equivalent evidence of executed buybacks.")}</p>
      <PerBillionComparisonTrend platforms={visible} />
      <p className={styles.note}>{pick("Variational 线为实验性参考值；USDC 与 USDT 保留原币单位，未假设稳定币永久等于 1 美元。", "The Variational line is an experimental reference. USDC and USDT retain native units; permanent USD parity is not assumed.")}</p>
    </article>}
    {(!platformId || platformId === "variational") && <article className={`${styles.chartCard} ${styles.comparisonCard}`}>
      <header><div><span className={styles.eyebrow}>VARIATIONAL TREASURY CHANGE</span><h2>{pick("Swap / Perp 成交额与金库正向余额增量", "Swap / Perp volume and positive treasury balance change")}</h2></div><span className={`${styles.sourceBadge} ${styles.experimentalBadge}`}>{pick("90D · 实验参考", "90D · Experimental reference")}</span></header>
      <p className={styles.chartIntro}>{pick("四项指标使用同一 UTC 日期轴分层对照：上层堆叠柱展示 Perp / Swap 成交结构，中层展示金库正向余额增量，下层展示按同日总成交额标准化的每 1B 成交额对应增量。这样可直接比较业务结构与金库变化是否同步；相关性不等于因果关系。", "Four metrics share one UTC timeline: stacked bars show the Perp / Swap volume mix, the middle panel shows positive treasury balance change, and the lower panel normalizes that change per USD 1B of same-day volume. This supports direct comparison of business mix and treasury movements; correlation does not establish causation.")}</p>
      <VariationalBusinessTrend data={variationalBusiness} />
      <p className={`${styles.note} ${styles.referenceNote}`}>{pick("实验参考口径：正向余额增量 = max(当日金库余额 − 前一日金库余额, 0)。每 1B 成交额对应增量 = 同日正向余额增量 ÷（Perp 成交额 + Swap 成交额）× 10 亿。空白表示当日没有形成可靠快照，不按 0 处理；图表从首个可用观测日开始。充值、调拨等也会改变余额，因此不等同于经审计收入。", "Experimental reference: positive balance change = max(current-day treasury balance − prior-day balance, 0). Change per USD 1B = same-day positive balance change ÷ (Perp volume + Swap volume) × USD 1B. Blank points mean no reliable snapshot was formed for that day and are not treated as zero; the chart starts at the first available observation. Deposits and transfers also change balances, so this is not audited revenue.")}</p>
    </article>}
    <p className={styles.footnote}>{pick(`序列按 UTC 0 点日界归档，采集任务在 00:10 UTC 运行。页面展示 90 日，数据库保留 ${storagePolicy?.database_retention_days ?? 92} 日循环窗口；不做异地归档。成交额是采集时的官方滚动 24H 数值，不等同精确自然日成交额；稳定币保留原币单位。`, `Series are archived at the UTC day boundary and collected at 00:10 UTC. The UI shows 90 days while PostgreSQL retains a rolling ${storagePolicy?.database_retention_days ?? 92}-day window with no offsite archive. Volume is the official trailing-24h value at capture time, not an exact calendar-day total; stablecoins retain native units.`)}</p>
  </section>;
}
