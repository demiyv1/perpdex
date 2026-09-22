"use client";

import type { CSSProperties } from "react";
import { dexes, type CapturePlatform, type DexId } from "@/lib/dex";
import { formatDecimal } from "@/lib/formatDecimal";
import { CaptureVolumeTrend } from "./CaptureVolumeTrend";
import { useLanguage } from "./Language";
import { useCaptureData } from "./useCaptureData";
import styles from "./ValueCaptureOverview.module.css";

const names: Record<string, string> = {
  hyperliquid: "Hyperliquid", aster: "Aster", lighter: "Lighter", variational: "Variational",
};
const sources: Record<DexId, string> = {
  hyperliquid: "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees",
  aster: "https://docs.asterdex.com/usdaster-token/tokenomics",
  lighter: "https://docs.lighter.xyz/about-lighter/lit-utility",
  variational: "https://docs.variational.io/omni/about-omni",
};

function emptyPlatform(id: DexId): CapturePlatform {
  const dex = dexes.find(item => item.id === id)!;
  return {
    id,
    token: dex.symbol,
    unit: id === "aster" ? "USDT" : "USDC",
    kind: id === "variational" ? "NO_OFFICIAL_BUYBACK_PROGRAM" : id === "lighter" ? "OFFICIAL_BUYBACK_UNVERIFIED_EXECUTIONS" : "OFFICIAL_BUYBACK",
    source: sources[id],
    series: [],
    available_days: 0,
    volume_available_days: 0,
    cumulative_buyback: null,
    cumulative_verified_days: 0,
    cumulative_since: null,
    cumulative_basis: "COMPLETE_CAPTURED_UTC_DAYS_ONLY",
  };
}

function reasonText(platform: CapturePlatform, pick: (zh: string, en: string) => string) {
  if (platform.kind === "NO_OFFICIAL_BUYBACK_PROGRAM") return pick(
    "官方资料尚未公布已运行的回购机制；不得以金库余额变化代替回购金额。",
    "Official materials do not document a live buyback program. Treasury changes are not treated as buybacks.",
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
  const { platforms, error, loading } = useCaptureData();
  const expected = platformId ? dexes.filter(dex => dex.id === platformId) : dexes;
  const visible = expected.map(dex => platforms.find(platform => platform.id === dex.id) ?? emptyPlatform(dex.id));
  return <section className={styles.root}>
    {!platformId && <header className={styles.heading}><div><span className={styles.eyebrow}>PROTOCOL INTELLIGENCE</span><h1>{pick("价值捕获", "Value capture")}</h1><p>{pick("按官方回购机制记录已核验回购，并在每日 UTC 边界保存 24H 成交额。", "Verified buybacks from official mechanisms, paired with trailing 24-hour volume at each UTC boundary.")}</p></div><span className={styles.daily}>{pick("每日更新", "DAILY UPDATE")}<b>00:10 UTC</b></span></header>}
    <div className={styles.statusRow}><span>{pick("统计窗口", "Window")}: 90D {pick("滚动", "rolling")}</span><span>{pick("成交额口径", "Volume basis")}: {pick("UTC 边界滚动 24H", "Trailing 24H at UTC boundary")}</span><span className={styles.autoState}>{loading ? pick("读取中…", "Loading…") : pick("每日自动更新", "Automatic daily update")}</span></div>
    {error && <p role="alert" className={styles.warning}>{pick("数据读取失败；页面保留上一次成功结果。", "Refresh failed; the last successful result is retained.")}</p>}
    <div className={`${styles.platforms} ${platformId ? styles.singlePlatform : ""}`}>
      {visible.map(platform => {
        const dex = dexes.find(item => item.id === platform.id);
        const accent = dex?.color ?? "#9da9bd";
        return <article key={platform.id} style={{ "--capture-accent": accent } as CSSProperties}>
          <span className={styles.platformName}><i>{dex?.mark ?? platform.token.slice(0, 1)}</i>{names[platform.id]} <small>{platform.token}</small></span>
          <span className={styles.cardLabel}>{pick("已核验累计回购", "Verified cumulative buyback")}</span>
          <strong>{formatDecimal(platform.cumulative_buyback)} <small>{platform.unit}</small></strong>
          <p>{platform.cumulative_since ? `${platform.cumulative_since} → UTC` : pick("暂无可核验累计值", "No verified cumulative value")}</p>
          <div><span>{platform.cumulative_verified_days} {pick("个完整回购日", "complete buyback days")}</span><span>{platform.volume_available_days}/90 {pick("个成交额日", "volume days")}</span></div>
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
          <header><div><span className={styles.eyebrow}>{platform.kind.replaceAll("_", " ")}</span><h2>{names[platform.id]}</h2></div><a href={platform.source} target="_blank" rel="noreferrer">{pick("官方口径", "Official method")} ↗</a></header>
          <div className={styles.chartMetrics}><div><label>{pick("最新 24H 成交额", "Latest 24H volume")}</label><strong>{formatDecimal(latestVolume?.volume)} <small>USD</small></strong><span>{latestVolume?.day ?? "—"} UTC</span></div><div><label>{pick("最新日回购", "Latest daily buyback")}</label><strong>{formatDecimal(latestBuyback?.capture)} <small>{platform.unit}</small></strong><span>{latestBuyback?.day ?? "—"} UTC</span></div></div>
          <CaptureVolumeTrend points={platform.series} unit={platform.unit} label={names[platform.id]} accent={accent} />
          <p className={styles.note}>{reasonText(platform, pick)}</p>
        </article>;
      })}
    </div>
    <p className={styles.footnote}>{pick("成交额为每日 00:10 UTC 附近采样的官方滚动 24H 数值，不等同精确的自然日成交额。稳定币按原币单位展示，不默认假设与美元恒定等值。", "Volume is the official trailing-24h value sampled near 00:10 UTC, not an exact calendar-day total. Stablecoins retain their native units; USD parity is not assumed.")}</p>
  </section>;
}
