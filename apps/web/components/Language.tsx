"use client";

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { LocalizedText } from "@/lib/i18n";

export type Locale = "zh" | "en";

type LanguageContextValue = {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  pick: (zh: string, en: string) => string;
  text: (value: LocalizedText) => string;
};

const LanguageContext = createContext<LanguageContextValue | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("zh");

  useEffect(() => {
    const saved = window.localStorage.getItem("carryscope-language");
    if (saved !== "en") return;
    const restore = window.setTimeout(() => setLocaleState("en"), 0);
    return () => window.clearTimeout(restore);
  }, []);

  useEffect(() => {
    document.documentElement.lang = locale === "zh" ? "zh-CN" : "en";
    document.documentElement.dataset.locale = locale;
  }, [locale]);

  const value = useMemo<LanguageContextValue>(() => ({
    locale,
    setLocale: (next) => {
      setLocaleState(next);
      window.localStorage.setItem("carryscope-language", next);
    },
    pick: (zh, en) => locale === "zh" ? zh : en,
    text: (input) => typeof input === "string" ? input : input[locale],
  }), [locale]);

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage() {
  const value = useContext(LanguageContext);
  if (!value) throw new Error("useLanguage must be used within LanguageProvider");
  return value;
}

export function Localized({ zh, en }: { zh: string; en: string }) {
  const { pick } = useLanguage();
  return <>{pick(zh, en)}</>;
}

export function LanguageToggle() {
  const { locale, setLocale, pick } = useLanguage();
  const next = locale === "zh" ? "en" : "zh";
  return <button
    type="button"
    className="language-toggle"
    onClick={() => setLocale(next)}
    aria-label={pick("Switch to English", "切换至中文")}
  >
    <span className="language-icon">文/A</span>
    <strong>{locale === "zh" ? "ENGLISH" : "中文"}</strong>
    <small>{pick("切换语言", "SWITCH LANGUAGE")}</small>
  </button>;
}
