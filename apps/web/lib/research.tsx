/* eslint-disable @next/next/no-img-element -- research Markdown may reference external images without known dimensions */
import "server-only";

import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import type { ReactNode } from "react";

export type ResearchArticle = {
  title: string;
  slug: string;
  description: string;
  author: string;
  published: string;
  updated: string;
  tags: string[];
  status: "published" | "draft";
  language: string;
  canonical?: string;
  cover?: string;
  body: string;
};

export type ResearchAuthor = {
  id: string;
  name: string;
  bioZh: string;
  bioEn: string;
  focus: string[];
  x: string;
};

export type ResearchHeading = { id: string; title: string };

const researchDirectory = path.join(process.cwd(), "content", "research");
const authorDirectory = path.join(process.cwd(), "content", "authors");

function scalar(value: string): string {
  const trimmed = value.trim();
  if ((trimmed.startsWith('"') && trimmed.endsWith('"')) || (trimmed.startsWith("'") && trimmed.endsWith("'"))) {
    return trimmed.slice(1, -1);
  }
  return trimmed;
}

function parseFrontmatter(source: string): { attributes: Record<string, string | string[]>; body: string } {
  const match = source.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n([\s\S]*)$/);
  if (!match) throw new Error("Research article is missing valid frontmatter");

  const attributes: Record<string, string | string[]> = {};
  let listKey: string | null = null;
  for (const line of match[1].split(/\r?\n/)) {
    const item = line.match(/^\s+-\s+(.+)$/);
    if (item && listKey) {
      (attributes[listKey] as string[]).push(scalar(item[1]));
      continue;
    }
    const field = line.match(/^([a-zA-Z_][\w-]*):\s*(.*)$/);
    if (!field) continue;
    const [, key, value] = field;
    if (value === "") {
      attributes[key] = [];
      listKey = key;
    } else {
      attributes[key] = scalar(value);
      listKey = null;
    }
  }
  return { attributes, body: match[2] };
}

function required(attributes: Record<string, string | string[]>, key: string): string {
  const value = attributes[key];
  if (typeof value !== "string" || !value.trim()) throw new Error(`Research article is missing ${key}`);
  return value;
}

function readArticle(filename: string): ResearchArticle {
  const source = readFileSync(path.join(researchDirectory, filename), "utf8");
  const { attributes, body } = parseFrontmatter(source);
  const status = required(attributes, "status");
  if (status !== "published" && status !== "draft") throw new Error(`Invalid research status in ${filename}`);
  const tags = attributes.tags;
  if (!Array.isArray(tags)) throw new Error(`Research article ${filename} must define tags`);
  return {
    title: required(attributes, "title"),
    slug: required(attributes, "slug"),
    description: required(attributes, "description"),
    author: required(attributes, "author"),
    published: required(attributes, "published"),
    updated: required(attributes, "updated"),
    tags,
    status,
    language: typeof attributes.language === "string" ? attributes.language : "zh-CN",
    canonical: typeof attributes.canonical === "string" ? attributes.canonical : undefined,
    cover: typeof attributes.cover === "string" ? attributes.cover : undefined,
    body: body.replace(/^\s*#\s+[^\n]+\r?\n+/, ""),
  };
}

export function getResearchArticles(): ResearchArticle[] {
  return readdirSync(researchDirectory)
    .filter(filename => /\.mdx?$/.test(filename))
    .map(readArticle)
    .filter(article => article.status === "published")
    .sort((a, b) => b.published.localeCompare(a.published));
}

export function getResearchArticle(slug: string): ResearchArticle | null {
  return getResearchArticles().find(article => article.slug === slug) ?? null;
}

export function getResearchAuthor(id: string): ResearchAuthor | null {
  try {
    return JSON.parse(readFileSync(path.join(authorDirectory, `${id}.json`), "utf8")) as ResearchAuthor;
  } catch {
    return null;
  }
}

export function formatResearchDate(value: string, locale: "zh" | "en"): string {
  const date = new Date(`${value}T00:00:00.000Z`);
  return new Intl.DateTimeFormat(locale === "zh" ? "zh-CN" : "en-US", {
    year: "numeric",
    month: locale === "zh" ? "long" : "short",
    day: "numeric",
    timeZone: "UTC",
  }).format(date);
}

function plainText(value: string): string {
  return value
    .replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/[*_`~]/g, "")
    .trim();
}

function headingId(value: string): string {
  const slug = plainText(value)
    .toLowerCase()
    .replace(/[^\p{Letter}\p{Number}]+/gu, "-")
    .replace(/^-+|-+$/g, "");
  return slug || "section";
}

export function getResearchHeadings(body: string): ResearchHeading[] {
  return body.split(/\r?\n/).flatMap(line => {
    const match = line.match(/^##\s+(.+)$/);
    return match ? [{ id: headingId(match[1]), title: plainText(match[1]) }] : [];
  });
}

function safeHref(value: string): string | null {
  const href = value.trim();
  return /^(?:https?:\/\/|mailto:|\/|#)/i.test(href) ? href : null;
}

function inline(value: string, keyPrefix: string): ReactNode[] {
  const pattern = /(!\[([^\]]*)\]\(([^)]+)\)|\[([^\]]+)\]\(([^)]+)\)|\*\*([^*]+)\*\*|`([^`]+)`)/g;
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(value)) !== null) {
    if (match.index > cursor) nodes.push(value.slice(cursor, match.index));
    const key = `${keyPrefix}-${match.index}`;
    if (match[2] !== undefined) {
      const src = safeHref(match[3]);
      nodes.push(src ? <img key={key} src={src} alt={match[2]} loading="lazy" /> : match[0]);
    } else if (match[4] !== undefined) {
      const href = safeHref(match[5]);
      const external = href?.startsWith("http");
      nodes.push(href ? <a key={key} href={href} target={external ? "_blank" : undefined} rel={external ? "noopener noreferrer" : undefined}>{inline(match[4], key)}</a> : match[4]);
    } else if (match[6] !== undefined) {
      nodes.push(<strong key={key}>{inline(match[6], key)}</strong>);
    } else if (match[7] !== undefined) {
      nodes.push(<code key={key}>{match[7]}</code>);
    }
    cursor = pattern.lastIndex;
  }
  if (cursor < value.length) nodes.push(value.slice(cursor));
  return nodes;
}

function tableCells(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(cell => cell.trim());
}

function isBlockStart(lines: string[], index: number): boolean {
  const line = lines[index] ?? "";
  return /^#{1,3}\s+/.test(line)
    || /^\s*(?:[-*+]\s+|\d+\.\s+|>\s?|```|---\s*$)/.test(line)
    || (line.includes("|") && /^\s*\|?\s*:?-{3,}/.test(lines[index + 1] ?? ""));
}

export function renderResearchMarkdown(body: string): ReactNode[] {
  const lines = body.replace(/\r\n/g, "\n").split("\n");
  const nodes: ReactNode[] = [];
  const usedIds = new Map<string, number>();
  const uniqueId = (label: string) => {
    const base = headingId(label);
    const count = usedIds.get(base) ?? 0;
    usedIds.set(base, count + 1);
    return count === 0 ? base : `${base}-${count + 1}`;
  };

  for (let index = 0; index < lines.length;) {
    const line = lines[index];
    if (!line.trim()) { index += 1; continue; }

    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      const id = uniqueId(heading[2]);
      if (heading[1].length === 1) nodes.push(<h1 id={id} key={`h-${index}`}>{inline(heading[2], `h-${index}`)}</h1>);
      if (heading[1].length === 2) nodes.push(<h2 id={id} key={`h-${index}`}>{inline(heading[2], `h-${index}`)}</h2>);
      if (heading[1].length === 3) nodes.push(<h3 id={id} key={`h-${index}`}>{inline(heading[2], `h-${index}`)}</h3>);
      index += 1;
      continue;
    }

    if (/^---\s*$/.test(line)) {
      nodes.push(<hr key={`hr-${index}`} />);
      index += 1;
      continue;
    }

    if (/^```/.test(line)) {
      const language = line.slice(3).trim();
      const code: string[] = [];
      index += 1;
      while (index < lines.length && !/^```/.test(lines[index])) code.push(lines[index++]);
      if (index < lines.length) index += 1;
      nodes.push(<pre key={`pre-${index}`}><code data-language={language || undefined}>{code.join("\n")}</code></pre>);
      continue;
    }

    if (/^>\s?/.test(line)) {
      const quote: string[] = [];
      const start = index;
      while (index < lines.length && /^>\s?/.test(lines[index])) quote.push(lines[index++].replace(/^>\s?/, ""));
      nodes.push(<blockquote key={`quote-${start}`}>{inline(quote.join(" "), `quote-${start}`)}</blockquote>);
      continue;
    }

    const unordered = /^\s*[-*+]\s+/.test(line);
    const ordered = /^\s*\d+\.\s+/.test(line);
    if (unordered || ordered) {
      const items: string[] = [];
      const start = index;
      const matcher = unordered ? /^\s*[-*+]\s+(.+)$/ : /^\s*\d+\.\s+(.+)$/;
      while (index < lines.length) {
        const item = lines[index].match(matcher);
        if (!item) break;
        items.push(item[1]);
        index += 1;
      }
      const children = items.map((item, itemIndex) => <li key={`${start}-${itemIndex}`}>{inline(item, `li-${start}-${itemIndex}`)}</li>);
      nodes.push(unordered ? <ul key={`ul-${start}`}>{children}</ul> : <ol key={`ol-${start}`}>{children}</ol>);
      continue;
    }

    if (line.includes("|") && /^\s*\|?\s*:?-{3,}/.test(lines[index + 1] ?? "")) {
      const start = index;
      const headers = tableCells(line);
      index += 2;
      const rows: string[][] = [];
      while (index < lines.length && lines[index].trim() && lines[index].includes("|")) rows.push(tableCells(lines[index++]));
      nodes.push(<div className="research-table-wrap" key={`table-${start}`}><table><thead><tr>{headers.map((cell, cellIndex) => <th key={cellIndex}>{inline(cell, `th-${start}-${cellIndex}`)}</th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex}>{inline(cell, `td-${start}-${rowIndex}-${cellIndex}`)}</td>)}</tr>)}</tbody></table></div>);
      continue;
    }

    const paragraph: string[] = [line.trim()];
    const start = index;
    index += 1;
    while (index < lines.length && lines[index].trim() && !isBlockStart(lines, index)) paragraph.push(lines[index++].trim());
    nodes.push(<p key={`p-${start}`}>{inline(paragraph.join(" "), `p-${start}`)}</p>);
  }
  return nodes;
}
