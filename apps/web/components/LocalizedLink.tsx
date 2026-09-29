"use client";

import Link, { type LinkProps } from "next/link";
import type { AnchorHTMLAttributes, ReactNode } from "react";
import { useLanguage } from "./Language";

type Props = LinkProps & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, keyof LinkProps> & {
  children: ReactNode;
};

export function LocalizedLink({ href, children, ...props }: Props) {
  const { locale } = useLanguage();
  const localizedHref = typeof href === "string" && href.startsWith("/") && !href.startsWith("/en/") && href !== "/en"
    ? locale === "en"
      ? href === "/" ? "/en" : `/en${href}`
      : href
    : href;
  return <Link href={localizedHref} {...props}>{children}</Link>;
}

