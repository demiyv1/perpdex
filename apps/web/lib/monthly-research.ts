import "server-only";

export type MonthlyResearchKpi = {
  value: string;
  zhLabel: string;
  enLabel: string;
};

export type MonthlyResearchReport = {
  slug: string;
  href: string;
  year: number;
  month: number;
  monthCode: string;
  title: string;
  description: string;
  published: string;
  updated: string;
  publisher: string;
  language: "zh-CN";
  coverageStatus: "PARTIAL MONTH COVERAGE";
  validationStatus: "PASS";
  kpis: MonthlyResearchKpi[];
};

const reports: MonthlyResearchReport[] = [{
  slug: "variational-2026-09",
  href: "/research/monthly/variational-2026-09",
  year: 2026,
  month: 9,
  monthCode: "SEP",
  title: "Variational 2026年9月观察报告",
  description: "9月下旬持仓扩张快于成交增长；已识别 Swap 的成交与持仓出现方向分化。",
  published: "2026-10-01",
  updated: "2026-10-02",
  publisher: "PerpDEX Research",
  language: "zh-CN",
  coverageStatus: "PARTIAL MONTH COVERAGE",
  validationStatus: "PASS",
  kpis: [
    { value: "+12.8%", zhLabel: "OI 均值", enLabel: "OI Mean" },
    { value: "+2.9%", zhLabel: "24h 成交", enLabel: "24h Volume" },
    { value: "−8.6%", zhLabel: "周转指标", enLabel: "Turnover" },
  ],
}];

export function getMonthlyResearchReports(): MonthlyResearchReport[] {
  return [...reports].sort((a, b) => b.published.localeCompare(a.published));
}

export function getMonthlyResearchReport(slug: string): MonthlyResearchReport | null {
  return reports.find(report => report.slug === slug) ?? null;
}
