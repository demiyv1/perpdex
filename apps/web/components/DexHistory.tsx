"use client";
import { useLanguage } from "./Language";
import { useCaptureData } from "./useCaptureData";
import type { DexId } from "@/lib/dex";
import { formatDecimal } from "@/lib/formatDecimal";

export function DexHistory({ id }: { id: DexId }) {
  const { pick } = useLanguage();
  const { platforms, loading, error, refresh } = useCaptureData();
  const data = platforms.find(platform => platform.id === id);
  const vault = id === "variational";
  return <section className="directory-ledger">
    <header><div><h2>{pick("每日记录", "Daily records")}</h2><p>{pick("最近 30 个 UTC 日 · 缺失金额留空 · 每笔记录保留采集时间", "Last 30 UTC days · missing amounts stay empty · capture times preserved")}</p></div><button className="directory-action" onClick={refresh} disabled={loading}>{loading ? pick("读取中…", "Loading…") : pick("刷新 ↻", "Refresh ↻")}</button></header>
    {error && <p role="alert" className="directory-error">{pick("读取失败，请重试。此前记录保留。", "Could not refresh. Previous records are retained.")}</p>}
    {id === "lighter" && <p className="directory-footnote">{pick("官方实际成交接口需要授权，目前未取得可核验回购成交；空值不代表零回购。", "The official fills endpoint requires authorization. Verified buyback executions are unavailable; missing values do not mean zero buybacks.")}</p>}
    <div className="directory-table-scroll"><table><thead><tr><th>{pick("日期 / UTC", "Date / UTC")}</th><th>{vault ? pick("参考价值（正向金库日增量 × 30%）", "Reference value (positive daily treasury change × 30%)") : pick("回购支出", "Buyback spend")} · {data?.unit ?? "—"}</th>{vault && <th>{pick("金库余额", "Treasury balance")} · USDC</th>}<th>{pick("覆盖状态", "Coverage")}</th><th>{pick("采集时间 / UTC", "Captured / UTC")}</th><th>{pick("证据", "Evidence")}</th></tr></thead><tbody>{[...(data?.series ?? [])].reverse().map(point => <tr key={point.day}><td>{point.day}</td><td>{point.estimated ? "≈ " : ""}{formatDecimal(point.capture)}</td>{vault && <td>{formatDecimal(point.balance)}</td>}<td><span className={`coverage-badge ${point.coverage.toLowerCase()}`}>{point.coverage === "COMPLETE" ? pick("完整", "Complete") : point.coverage === "PARTIAL" ? pick("部分覆盖", "Partial") : point.capture != null || point.balance != null ? pick("待核验", "Unverified") : pick("缺失", "Missing")}</span></td><td>{point.captured_at?.replace("T", " ").slice(0, 19) ?? "—"}</td><td>{point.run_id ? <a href={`${process.env.NEXT_PUBLIC_API_BASE_URL ?? ""}/api/v1/buybacks/runs/${point.run_id}?limit=1`} target="_blank" rel="noreferrer">{pick("原始记录", "Source record")} ↗</a> : "—"}</td></tr>)}</tbody></table></div>
    {!loading && !data && <p className="directory-footnote">{pick("暂无每日记录。", "No daily records available.")}</p>}
    <p className="directory-footnote">{vault ? pick("官方已宣布 TGE 后拟将进入协议金库的收入 100% 用于回购并销毁 VAR。当前 30% 数值仅是正向金库日增量的历史实验模型；金库变化也可能包含充值、转出与调拨，因此不等于真实收入或已执行回购。", "Variational intends to use 100% of treasury-directed revenue for VAR buy-and-burn after TGE. The current 30% value is only a legacy model based on positive daily treasury change; treasury deposits, withdrawals and transfers mean it is not observed revenue or executed buybacks.") : pick("支出按实际支付资产展示，不假设稳定币与美元等值。", "Spending is shown in the payment asset, without assuming stablecoin USD parity.")}{data && <> <a href={data.source} target="_blank" rel="noreferrer">{pick("来源与机制 ↗", "Source & methodology ↗")}</a></>}</p>
  </section>;
}
