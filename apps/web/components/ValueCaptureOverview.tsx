"use client";

import type { CSSProperties } from "react";
import { dexes, type CapturePlatform, type DexId } from "@/lib/dex";
import { formatDecimal } from "@/lib/formatDecimal";
import { CaptureVolumeTrend } from "./CaptureVolumeTrend";
import { useLanguage } from "./Language";
import { useCaptureData } from "./useCaptureData";
import { PerBillionComparisonTrend, VariationalBusinessTrend } from "./ValueCaptureComparisonCharts";
import styles from "./ValueCaptureOverview.module.css";

const names: Record<string, string> = {
  hyperliquid: "Hyperliquid", aster: "Aster", lighter: "Lighter", variational: "Variational",
};
const sources: Record<DexId, string> = {
  hyperliquid: "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees",
  aster: "https://docs.asterdex.com/usdaster-token/tokenomics",
  lighter: "https://docs.lighter.xyz/about-lighter/lit-utility",
  variational: "https://x.com/i/article/2102929439063765192",
};

function emptyPlatform(id: DexId): CapturePlatform {
  const dex = dexes.find(item => item.id === id)!;
  return {
    id,
    token: dex.symbol,
    unit: id === "aster" ? "USDT" : "USDC",
    kind: id === "variational" ? "EXPERIMENTAL_TREASURY_INCREASE_100_PERCENT" : id === "lighter" ? "OFFICIAL_BUYBACK_UNVERIFIED_EXECUTIONS" : "OFFICIAL_BUYBACK",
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
  };
}

function reasonText(platform: CapturePlatform, pick: (zh: string, en: string) => string) {
  if (platform.kind === "EXPERIMENTAL_TREASURY_INCREASE_100_PERCENT") return pick(
    "Variational 已宣布 TGE 后拟将进入协议金库的收入 100% 用于回购并销毁 VAR，详细规则尚待公布。CarryScope 以协议金库每日正向 USDC 余额增量的 100% 作为实验参考；充值、调拨和其他资金流也会改变余额，因此该值不是已确认收入或已执行回购。",
    "Variational intends to use 100% of treasury-directed revenue for VAR buy-and-burn after TGE; detailed rules remain pending. CarryScope uses 100% of positive daily treasury USDC balance changes as an experimental reference. Deposits, transfers and other flows also change the balance, so this is not confirmed revenue or an executed buyback.",
  );
  if (platform.kind === "OFFICIAL_BUYBACK_UNVERIFIED_EXECUTIONS") return pick(
    "官方确认每日 TWAP 回购，但公开账户历史目前不可读取；累计回购保持 N/A。",
    "The official daily TWAP buyback exists, but public execution history is unavailable; cumulative buybacks remain N/A.",
  );
  if (!platform.cumulative_buyback) return pick(
    "等待首个完整 UTC 日的官方回购成交记录。",
    "Awaiting the first complete UTC day of official buyback executions.",
  );
  return pick(
    "累计值只包含 CarryScope 已完整采集的 UTC 日期，不代表协议成立以来的终身回购。",
    "The cumulative value includes only complete UTC days captured by CarryScope, not protocol-lifetime buybacks.",
  );
}

export function ValueCaptureOverview({ platformId }: { platformId?: DexId } = {}) {
  const { pick } = useLanguage();
  const { platforms, variationalBusiness, error, loading } = useCaptureData();
  const expected = platformId ? dexes.filter(dex => dex.id === platformId) : dexes;
  const visible = expected.map(dex => platforms.find(platform => platform.id === dex.id) ?? emptyPlatform(dex.id));
  return <section className={styles.root}>
    {!platformId && <header className={styles.heading}><div><span className={styles.eyebrow}>PROTOCOL INTELLIGENCE</span><h1>{pick("价值捕获", "Value capture")}</h1><p>{pick("按官方机制记录已核验回购；Variational 采用清晰标注的实验性参考口径，并在每日 UTC 边界保存 24H 成交额。", "Verified buybacks follow official mechanisms; Variational uses a clearly labeled experimental reference, paired with trailing 24-hour volume at each UTC boundary.")}</p></div><span className={styles.daily}>{pick("每日更新", "DAILY UPDATE")}<b>00:10 UTC</b></span></header>}
    <div className={styles.statusRow}><span>{pick("统计窗口", "Window")}: 90D {pick("滚动", "rolling")}</span><span>{pick("成交额口径", "Volume basis")}: {pick("UTC 边界滚动 24H", "Trailing 24H at UTC boundary")}</span><span className={styles.autoState}>{loading ? pick("读取中…", "Loading…") : pick("每日自动更新", "Automatic daily update")}</span></div>
    {error && <p role="alert" className={styles.warning}>{pick("数据读取失败；页面保留上一次成功结果。", "Refresh failed; the last successful result is retained.")}</p>}
    <div className={`${styles.platforms} ${platformId ? styles.singlePlatform : ""}`}>
      {visible.map(platform => {
        const dex = dexes.find(item => item.id === platform.id);
        const accent = dex?.color ?? "#9da9bd";
        return <article key={platform.id} style={{ "--capture-accent": accent } as CSSProperties}>
          <span className={styles.platformName}><i>{dex?.mark ?? platform.token.slice(0, 1)}</i>{names[platform.id]} <small>{platform.token}</small></span>
          <span className={styles.cardLabel}>{platform.id === "variational" ? pick("累计正向金库增量（100%实验参考）", "Cumulative positive treasury increase (100% experimental)") : pick("已核验累计回购", "Verified cumulative buyback")}</span>
          <strong>{formatDecimal(platform.cumulative_buyback)} <small>{platform.unit}</small></strong>
          <p>{platform.cumulative_since ? platform.id === "variational" ? `${platform.cumulative_since} → UTC · ${pick("每日正向余额增量之和", "sum of positive daily balance changes")}` : `${platform.cumulative_since} → UTC` : pick("暂无可核验累计值", "No verified cumulative value")}</p>
          {platform.id === "variational" && <dl className={styles.annualizedMetrics}><div><dt>{pick("7D 年化参考额", "7D annualized reference")}</dt><dd>{formatDecimal(platform.annualized_reference_7d)} <small>USDC/{pick("年", "yr")}</small></dd></div><div><dt>{pick("30D 年化参考额", "30D annualized reference")}</dt><dd>{formatDecimal(platform.annualized_reference_30d)} <small>USDC/{pick("年", "yr")}</small></dd></div></dl>}
          <div><span>{platform.cumulative_verified_days} {platform.id === "variational" ? pick("个参考日", "reference days") : pick("个完整回购日", "complete buyback days")}</span><span>{platform.volume_available_days}/90 {pick("个成交额日", "volume days")}</span></div>
        </article>;
      })}
    </div>
    <div className={`${styles.chartGrid} ${platformId ? styles.singleChart : ""}`}>
      {visible.map(platform => {
        const dex = dexes.find(item => item.id === platform.id);
        const accent = platform.id === "variational" ? "#a8c8ff" : platform.id === "aster" ? "#e3d5ac" : platform.id === "lighter" ? "#c4cedd" : "#c9f66b";
        const latestVolume = [...platform.series].reverse().find(point => point.volume != null);
        const latestBuyback = [...platform.series].reverse().find(point => point.capture != null);
        return <article className={styles.chartCard} key={platform.id} style={{ "--capture-accent": dex?.color ?? accent } as CSSProperties}>
          <header><div><span className={styles.eyebrow}>{platform.id === "variational" ? pick("实验性金库增量参考", "Experimental treasury-increase reference") : platform.kind.replaceAll("_", " ")}</span><h2>{names[platform.id]}</h2></div><a href={platform.source} target="_blank" rel="noreferrer">{platform.id === "variational" ? pick("官方最新说明", "Latest official statement") : pick("官方口径", "Official method")} ↗</a></header>
          <div className={styles.chartMetrics}><div><label>{pick("最新 24H 成交额", "Latest 24H volume")}</label><strong>{formatDecimal(latestVolume?.volume)} <small>USD</small></strong><span>{latestVolume?.day ?? "—"} UTC</span></div><div><label>{platform.id === "variational" ? pick("最新正向金库增量", "Latest positive treasury increase") : pick("最新日回购", "Latest daily buyback")}</label><strong>{latestBuyback?.estimated ? "≈ " : ""}{formatDecimal(latestBuyback?.capture)} <small>{platform.unit}</small></strong><span>{latestBuyback?.day ?? "—"} UTC</span></div></div>
          <CaptureVolumeTrend points={platform.series} unit={platform.unit} label={names[platform.id]} accent={accent} captureLabel={platform.id === "variational" ? pick("正向协议金库日增量（100%实验参考）", "Positive daily treasury increase (100% experimental)") : undefined} />
          <p className={styles.note}>{reasonText(platform, pick)}</p>
        </article>;
      })}
    </div>
    {!platformId && <article className={`${styles.chartCard} ${styles.comparisonCard}`}>
      <header><div><span className={styles.eyebrow}>NORMALIZED VALUE CAPTURE</span><h2>{pick("每 1B 成交额产生回购价值", "Value captured per USD 1B traded")}</h2></div><span className={styles.sourceBadge}>{pick("90D 对比", "90D comparison")}</span></header>
      <p className={styles.chartIntro}>{pick("按同一 UTC 日的回购额或参考价值 ÷ 24H 成交额 × 10 亿美元计算；所有平台置于同一图表。", "Calculated from same-day buyback or reference value ÷ trailing 24H volume × USD 1 billion, with all protocols shown together.")}</p>
      <PerBillionComparisonTrend platforms={visible} />
      <p className={styles.note}>{pick("Variational 线为实验性参考值；USDC 与 USDT 保留原币单位，未假设稳定币永久等于 1 美元。", "The Variational line is an experimental reference. USDC and USDT retain native units; permanent USD parity is not assumed.")}</p>
    </article>}
    {(!platformId || platformId === "variational") && <article className={`${styles.chartCard} ${styles.comparisonCard}`}>
      <header><div><span className={styles.eyebrow}>VARIATIONAL BUSINESS MIX</span><h2>{pick("Perp / Swap 成交额价值", "Perp / Swap volume value")}</h2></div><span className={`${styles.sourceBadge} ${styles.experimentalBadge}`}>{pick("实验性参考", "Experimental")}</span></header>
      <p className={styles.chartIntro}>{pick("展示 Perp 与 Swap 当日成交额，并同时展示协议金库每日正向 USDC 余额增量的 100% 实验参考值；该参考值不分摊给任一业务线。", "Shows daily Perp and Swap volume alongside the experimental reference equal to 100% of positive daily treasury USDC balance changes; the reference is not allocated to either business line.")}</p>
      <VariationalBusinessTrend data={variationalBusiness} />
      <p className={`${styles.note} ${styles.referenceNote}`}>{pick("官方最新说法：TGE 后拟将进入协议金库的收入 100% 用于回购并销毁 VAR。当前曲线采用每日正向金库余额增量的 100% 作为实验参考，但余额变化不等于已确认收入或已执行回购。", "Latest official statement: after TGE, Variational intends to use 100% of treasury-directed revenue for VAR buy-and-burn. The current line uses 100% of positive daily treasury balance changes as an experimental reference, but balance changes are not confirmed revenue or executed buybacks.")}</p>
    </article>}
    <p className={styles.footnote}>{pick("成交额为每日 00:10 UTC 附近采样的官方滚动 24H 数值，不等同精确的自然日成交额。稳定币按原币单位展示，不默认假设与美元恒定等值。", "Volume is the official trailing-24h value sampled near 00:10 UTC, not an exact calendar-day total. Stablecoins retain their native units; USD parity is not assumed.")}</p>
  </section>;
}
