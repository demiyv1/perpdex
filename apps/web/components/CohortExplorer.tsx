"use client";

import { useMemo, useState } from "react";
import { cohorts } from "@/lib/demo";
import { EvidenceLink, StatusBadge } from "./UI";
import { useLanguage } from "./Language";

export function CohortExplorer() {
  const { pick } = useLanguage();
  const [status, setStatus] = useState("ALL");
  const rows = useMemo(() => cohorts.filter(row => status === "ALL" || row.status === status), [status]);
  return <>
    <div className="filter-bar"><label>{pick("状态", "Status")}<select value={status} onChange={event => setStatus(event.target.value)}><option>ALL</option><option>ACTIVE</option><option>INCOMPLETE</option></select></label><span className="filter-count">Run class: TEST · {rows.length} {pick("条", "rows")}</span></div>
    <div className="table-scroll"><table><thead><tr><th>Asset</th><th>Type</th><th>Start UTC</th><th>Elapsed</th><th>Status</th><th>Eligibility</th><th>Confidence</th><th /></tr></thead><tbody>{rows.map(row => <tr key={row.id}><td><strong>{row.asset}</strong><small>{row.reason}</small></td><td>{row.type}</td><td className="mono">{row.start}</td><td>{row.elapsed}</td><td><StatusBadge>{row.status}</StatusBadge></td><td><StatusBadge>{row.eligibility}</StatusBadge></td><td><StatusBadge>{row.confidence}</StatusBadge></td><td><EvidenceLink id={row.id} /></td></tr>)}</tbody></table></div>
  </>;
}
