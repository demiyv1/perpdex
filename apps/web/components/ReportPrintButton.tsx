"use client";

export function ReportPrintButton({ label }: { label: string }) {
  return <button className="monthly-report-button primary" type="button" onClick={() => window.print()}>{label}</button>;
}
