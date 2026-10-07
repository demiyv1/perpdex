"use client";

import { LocalizedLink as Link } from "./LocalizedLink";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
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

function DefinitionHelp({ definition }: { definition: string }) {
  const tooltipId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ left: 0, top: 0, width: 280, placement: "above" as "above" | "below" });

  const updatePosition = () => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const width = Math.min(320, window.innerWidth - 24);
    const left = Math.min(Math.max(12, rect.left + rect.width / 2 - width / 2), window.innerWidth - width - 12);
    const placement = rect.top >= 120 ? "above" : "below";
    setPosition({
      left,
      top: placement === "above" ? rect.top - 9 : rect.bottom + 9,
      width,
      placement,
    });
  };

  const show = () => {
    updatePosition();
    setOpen(true);
  };

  useEffect(() => {
    if (!open) return;
    const reposition = () => updatePosition();
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [open]);

  return <>
    <button
      ref={triggerRef}
      type="button"
      className="metric-definition"
      aria-label={definition}
      aria-describedby={open ? tooltipId : undefined}
      aria-expanded={open}
      onMouseEnter={show}
      onMouseLeave={() => setOpen(false)}
      onFocus={show}
      onBlur={() => setOpen(false)}
      onClick={show}
    >?</button>
    {open && createPortal(
      <span
        id={tooltipId}
        role="tooltip"
        className={`definition-tooltip definition-tooltip-${position.placement}`}
        style={{ left: position.left, top: position.top, width: position.width }}
      >{definition}</span>,
      document.body,
    )}
  </>;
}

export function MetricCard({ label, value, detail, definition, tone = "info", sample = "n=0", validation = "NOT_TESTED", meta, source = { zh: "演示数据", en: "Demo data" }, sourceTone, loading = false }: { label: LocalizedText; value: string; detail: LocalizedText; definition?: LocalizedText; tone?: Tone; sample?: string; validation?: string; meta?: string; source?: LocalizedText; sourceTone?: Tone; loading?: boolean }) {
  const { text } = useLanguage();
  const sourceLabel = text(source);
  const resolvedSourceTone = sourceTone ?? (
    /推导|Derived/i.test(sourceLabel) ? "warning" :
    /实验|Experimental/i.test(sourceLabel) ? "muted" :
    /链上|On-chain/i.test(sourceLabel) ? "good" :
    /官方|Official/i.test(sourceLabel) ? "info" : tone
  );
  const definitionText = definition ? text(definition) : null;
  return <article className={`metric-card tone-${tone} ${loading ? "metric-card-loading" : ""}`} aria-busy={loading}><div className="metric-label"><span className="metric-title">{text(label)}{definitionText && <DefinitionHelp definition={definitionText} />}</span><span className="metric-source"><i className={`signal signal-${resolvedSourceTone}`} />{sourceLabel}</span></div>{loading ? <><span className="component-skeleton component-skeleton-value" /><span className="component-skeleton component-skeleton-detail" /><span className="component-skeleton component-skeleton-meta" /></> : <><strong>{value}</strong><small>{text(detail)}</small><div className="card-meta">{meta ?? `FIXTURE · 00:15Z · ${sample} · ${validation}`}</div></>}</article>;
}

export function ComponentSkeleton({ label, rows = 3 }: { label: LocalizedText; rows?: number }) {
  const { text } = useLanguage();
  return <div className="component-skeleton-block" role="status" aria-label={text(label)} aria-busy="true">
    <span className="sr-only">{text(label)}</span>
    {Array.from({ length: rows }, (_, index) => <span className="component-skeleton" key={index} />)}
  </div>;
}

export function DefinedTerm({ children, definition }: { children: ReactNode; definition: LocalizedText }) {
  const { text } = useLanguage();
  const definitionText = text(definition);
  return <span className="defined-term">{children}<DefinitionHelp definition={definitionText} /></span>;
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
