"use client";

import { useLanguage } from "./Language";

export type LegalSection = {
  titleZh: string;
  titleEn: string;
  paragraphsZh: string[];
  paragraphsEn: string[];
  bulletsZh?: string[];
  bulletsEn?: string[];
};

export function LegalPage({
  eyebrow,
  titleZh,
  titleEn,
  introZh,
  introEn,
  sections,
  effectiveDate = "2026-09-29",
  version = "1.0",
}: {
  eyebrow: string;
  titleZh: string;
  titleEn: string;
  introZh: string;
  introEn: string;
  sections: LegalSection[];
  effectiveDate?: string;
  version?: string;
}) {
  const { locale, pick } = useLanguage();

  return <div className="legal-page">
    <header className="legal-hero">
      <span>{eyebrow}</span>
      <h1>{pick(titleZh, titleEn)}</h1>
      <p>{pick(introZh, introEn)}</p>
      <div className="legal-meta">
        <span>{pick("生效日期", "Effective date")}: {effectiveDate}</span>
        <span>{pick("版本", "Version")}: {version}</span>
      </div>
    </header>

    <div className="legal-layout">
      <nav aria-label={pick("本页目录", "On this page")}>
        <strong>{pick("本页目录", "ON THIS PAGE")}</strong>
        {sections.map((section, index) => <a key={section.titleEn} href={`#legal-section-${index + 1}`}>{index + 1}. {locale === "zh" ? section.titleZh : section.titleEn}</a>)}
      </nav>
      <article className="legal-copy">
        {sections.map((section, index) => {
          const paragraphs = locale === "zh" ? section.paragraphsZh : section.paragraphsEn;
          const bullets = locale === "zh" ? section.bulletsZh : section.bulletsEn;
          return <section id={`legal-section-${index + 1}`} key={section.titleEn}>
            <span>{String(index + 1).padStart(2, "0")}</span>
            <h2>{locale === "zh" ? section.titleZh : section.titleEn}</h2>
            {paragraphs.map((paragraph) => <p key={paragraph}>{paragraph}</p>)}
            {bullets && <ul>{bullets.map((item) => <li key={item}>{item}</li>)}</ul>}
          </section>;
        })}
        <section className="legal-contact-card" id="contact">
          <span>CONTACT / CORRECTIONS</span>
          <h2>{pick("联系与数据纠错", "Contact & data corrections")}</h2>
          <p>{pick("如需报告数据错误、地址标签问题或方法口径异议，请通过个人 Telegram 或 X 联系。请勿发送私钥、API Secret、身份证件或其他敏感信息。", "To report a data error, address-label issue or methodology concern, contact us through the personal Telegram or X account. Never send private keys, API secrets, identity documents or other sensitive information.")}</p>
          <div className="legal-contact-links">
            <a href="https://t.me/demiyv1" target="_blank" rel="noopener noreferrer">Telegram · @demiyv1 ↗</a>
            <a href="https://x.com/0xkuncai" target="_blank" rel="noopener noreferrer">X · @0xkuncai ↗</a>
          </div>
        </section>
      </article>
    </div>
  </div>;
}
