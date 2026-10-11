"use client";

import { LocalizedLink as Link } from "./LocalizedLink";
import type { CSSProperties } from "react";
import { dexes } from "@/lib/dex";
import { formatDecimal } from "@/lib/formatDecimal";
import { useLanguage } from "./Language";
import { useCaptureData, type CaptureData } from "./useCaptureData";
import styles from "./ProtocolOverviewCards.module.css";

export function ProtocolOverviewCards({ initialData = null }: { initialData?: CaptureData | null } = {}) {
  const { pick } = useLanguage();
  const { platforms, loading, error } = useCaptureData(true, initialData);
  return <section className={styles.root} aria-label={pick("协议数据概览", "Protocol data overview")}>
    <header className={styles.heading}>
      <div><span>PROTOCOL COVERAGE</span><h2>{pick("四个协议，一套可比较的日度口径", "Four protocols, one comparable daily basis")}</h2></div>
      <p>{pick("先看规模与价值捕获；需要深入研究时，再进入 Variational 的市场、链上核验与长期成本模块。", "Start with scale and value capture, then use Variational's market, on-chain verification and long-hold modules for deeper research.")}</p>
    </header>
    {error && <p className={styles.alert}>{pick("协议摘要读取失败；详细页面仍可单独查看。", "Protocol summary is unavailable; individual pages remain accessible.")}</p>}
    <div className={styles.grid}>
      {dexes.map(dex => {
        const platform = platforms.find(item => item.id === dex.id);
        const latestVolume = platform?.series.findLast(point => point.volume != null);
        const latestCapture = platform?.series.findLast(point => point.capture != null);
        const lighterBuybackAvailable = dex.id === "lighter" && platform?.cumulative_buyback != null;
        return <Link key={dex.id} href={`/dex/${dex.id}`} className={styles.card} style={{ "--protocol-accent": dex.color } as CSSProperties}>
          <header><span className={styles.glyph}>{dex.mark}</span><div><strong>{dex.name}</strong><small>{dex.symbol}</small></div><b>{pick("查看", "Open")} ↗</b></header>
          <dl>
            <div><dt>{pick("最新 24H 成交额", "Latest 24H volume")}</dt><dd>{loading && !platform ? "…" : formatDecimal(latestVolume?.volume)} <small>USD</small></dd></div>
            <div><dt>{dex.id === "variational" ? pick("90D 金库收入参考", "90D treasury-income reference") : dex.id === "lighter" ? pick("累计实际回购金额", "Cumulative actual buyback value") : pick("90D 已核验回购", "90D verified buyback")}</dt><dd>{formatDecimal(platform?.cumulative_buyback)} <small>{platform?.unit ?? (dex.id === "aster" ? "USDT" : "USDC")}</small></dd></div>
          </dl>
          <footer><span className={dex.id === "lighter" && !lighterBuybackAvailable ? styles.partial : styles.live}>{dex.id === "lighter" && !lighterBuybackAvailable ? pick("等待回购快照", "Awaiting buyback snapshot") : pick("已上线", "Live")}</span><small>{dex.id === "lighter" ? platform?.source_latest_day ?? pick("等待首个日快照", "Awaiting daily snapshot") : latestCapture?.day ?? latestVolume?.day ?? pick("等待首个日快照", "Awaiting daily snapshot")}</small></footer>
        </Link>;
      })}
    </div>
  </section>;
}
