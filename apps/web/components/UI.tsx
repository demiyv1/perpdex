"use client";

import { LocalizedLink as Link } from "./LocalizedLink";
import type { ReactNode } from "react";
import type { Tone } from "@/lib/demo";
import type { LocalizedText } from "@/lib/i18n";
import { useLanguage } from "./Language";

export function PageHeading({ kicker, title, description, level = 1 }: { kicker: LocalizedText; title: LocalizedText; description: LocalizedText; level?: 1 | 2 }) {
  const { text } = useLanguage();
  return <div className="page-heading"><span className="eyebrow">{text(kicker)}</span>{level === 1 ? <h1>{text(title)}</h1> : <h2>{text(title)}</h2>}<p>{text(description)}</p></div>;
}

export function StatusBadge({ children, tone }: { children: ReactNode; tone?: Tone }) {
  const value = String(children);
  const resolved = tone ?? (
    value.includes("VERIFIED") && !value.includes("UNVERIFIED") ? "good" :
    value.includes("PAUSED") || value.includes("MISSING") || value.includes("BLOCKED") ? "critical" :
    value.includes("NOT_TESTED") || value.includes("NEEDS") || value.includes("PROBABLE") || value.includes("INCOMPLETE") ? "warning" : "muted"
  );
  return <span className={`status-pill ${resolved}`}>{children}</span>;
}

export function MetricCard({ label, value, detail, definition, tone = "info", sample = "n=0", validation = "NOT_TESTED", meta, source = { zh: "演示数据", en: "Demo data" }, sourceTone }: { label: LocalizedText; value: string; detail: LocalizedText; definition?: LocalizedText; tone?: Tone; sample?: string; validation?: string; meta?: string; source?: LocalizedText; sourceTone?: Tone }) {
  const { text } = useLanguage();
  const sourceLabel = text(source);
  const resolvedSourceTone = sourceTone ?? (
    /推导|Derived/i.test(sourceLabel) ? "warning" :
    /实验|Experimental/i.test(sourceLabel) ? "muted" :
    /链上|On-chain/i.test(sourceLabel) ? "good" :
    /官方|Official/i.test(sourceLabel) ? "info" : tone
  );
  const definitionText = definition ? text(definition) : null;
  return <article className={`metric-card tone-${tone}`}><div className="metric-label"><span className="metric-title">{text(label)}{definitionText && <span className="metric-definition" title={definitionText} aria-label={definitionText} tabIndex={0}>?</span>}</span><span className="metric-source"><i className={`signal signal-${resolvedSourceTone}`} />{sourceLabel}</span></div><strong>{value}</strong><small>{text(detail)}</small><div className="card-meta">{meta ?? `FIXTURE · 00:15Z · ${sample} · ${validation}`}</div></article>;
}

export function DefinedTerm({ children, definition }: { children: ReactNode; definition: LocalizedText }) {
  const { text } = useLanguage();
  const definitionText = text(definition);
  return <span className="defined-term">{children}<span className="metric-definition" title={definitionText} aria-label={definitionText} tabIndex={0}>?</span></span>;
}

export function Panel({ title, sub, action, children, className = "" }: { title: LocalizedText; sub?: LocalizedText; action?: ReactNode; children: ReactNode; className?: string }) {
  const { text } = useLanguage();
  return <section className={`panel ${className}`}><div className="panel-head"><div><h2>{text(title)}</h2>{sub && <p>{text(sub)}</p>}</div>{action}</div>{children}</section>;
}

export function EvidenceLink({ id = "listing-brent" }: { id?: string }) {
  const { pick } = useLanguage();
  return <Link className="evidence-link" href={`/cohorts/${id}`}>{pick("查看证据", "View evidence")} <span>↗</span></Link>;
}

export function EmptyState({ title, reason }: { title: LocalizedText; reason: LocalizedText }) {
  const { text } = useLanguage();
  return <div className="empty-state"><span className="empty-glyph">∅</span><strong>{text(title)}</strong><p>{text(reason)}</p></div>;
}
