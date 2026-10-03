import { LegalPage, type LegalSection } from "@/components/LegalPage";
import { localizedMetadata } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({ path: "/privacy", zhTitle: "隐私政策", enTitle: "Privacy Notice", zhDescription: "perpdex.io 运行公开研究网站时处理的最少技术信息。", enDescription: "The minimum technical information processed to operate the public perpdex.io research site." });
}

const sections: LegalSection[] = [
  {
    titleZh: "适用范围",
    titleEn: "Scope",
    paragraphsZh: ["本说明适用于访问 perpdex.io 网站及其公开只读 API 的用户。本站当前不提供用户注册、钱包连接、交易执行或公开留言功能。"],
    paragraphsEn: ["This notice applies to visitors to perpdex.io and users of its public read-only API. The site currently provides no user registration, wallet connection, trade execution or public comment feature."],
  },
  {
    titleZh: "可能处理的技术信息",
    titleEn: "Technical information that may be processed",
    paragraphsZh: ["网站服务器、反向代理、Cloudflare 或基础设施提供商可能为传输、安全、限流和故障排查处理 IP 地址、请求时间、请求路径、HTTP 方法、响应状态、User-Agent、请求标识及安全事件。本站不会要求用户提交私钥、助记词或交易凭证。"],
    paragraphsEn: ["The site server, reverse proxy, Cloudflare or infrastructure providers may process IP addresses, request times, request paths, HTTP methods, response status, user agents, request identifiers and security events for delivery, security, rate limiting and troubleshooting. perpdex.io never asks users to submit private keys, seed phrases or trading credentials."],
  },
  {
    titleZh: "Google Analytics 4",
    titleEn: "Google Analytics 4",
    paragraphsZh: ["本站使用 Google Analytics 4（GA4，测量 ID：G-PH2FG7JXPK）了解页面访问、内容使用情况和网站性能。GA4 的默认实现可能处理页面网址、来源页面、访问时间、会话统计、浏览器与设备信息、近似地理位置，以及通过第一方 _ga Cookie 生成的匿名客户端标识。本站不会主动把姓名、邮箱、钱包私钥、助记词或其他直接身份凭证发送给 GA4。", "GA4 数据由 Google 作为分析服务提供方处理。Google 可能在其运营地区处理这些信息；具体处理方式同时受 Google Analytics 条款、数据处理条款、隐私政策及本站 GA4 属性配置约束。"],
    paragraphsEn: ["perpdex.io uses Google Analytics 4 (GA4, measurement ID: G-PH2FG7JXPK) to understand page visits, content usage and site performance. The default GA4 implementation may process page URLs, referrers, visit times, session statistics, browser and device information, approximate geolocation, and a pseudonymous client identifier stored in the first-party _ga cookie. perpdex.io does not intentionally send names, email addresses, wallet private keys, seed phrases or other direct identity credentials to GA4.", "GA4 data is processed by Google as an analytics service provider. Google may process this information in its operating regions, subject to the Google Analytics terms, data-processing terms, privacy policy and the configuration of this site's GA4 property."],
  },
  {
    titleZh: "语言路径与 Cookie",
    titleEn: "Language paths and cookies",
    paragraphsZh: ["中文和英文使用独立网址，语言切换本身不会写入语言 Cookie 或本地存储。GA4 可能使用 _ga 等第一方分析 Cookie 区分匿名访问者和会话；Cloudflare 的安全功能也可能根据实际配置使用必要的技术 Cookie。本站目前未提供单独的分析 Cookie 偏好面板。"],
    paragraphsEn: ["Chinese and English use separate URLs, and language switching itself does not write a language cookie or local-storage preference. GA4 may use first-party analytics cookies such as _ga to distinguish pseudonymous visitors and sessions. Cloudflare security features may also use necessary technical cookies depending on the active configuration. The site does not currently provide a separate analytics-cookie preference panel."],
  },
  {
    titleZh: "使用目的",
    titleEn: "Purposes",
    paragraphsZh: ["服务器与基础设施技术信息用于交付页面和 API、保护服务器、限制滥用、排查故障并维护服务可靠性。GA4 数据用于汇总访问趋势、判断哪些公开研究内容被使用、改善页面体验和评估网站性能。本站不以出售个人信息或建立用户交易画像为处理目的。"],
    paragraphsEn: ["Server and infrastructure information is used to deliver pages and APIs, protect the server, limit abuse, troubleshoot faults and maintain reliability. GA4 data is used to understand aggregate visit trends, identify which public research content is used, improve page experience and evaluate site performance. perpdex.io does not process this information for the purpose of selling personal information or building user trading profiles."],
  },
  {
    titleZh: "处理方与跨境传输",
    titleEn: "Processors and international transfers",
    paragraphsZh: ["网站可能依赖 Google Analytics、Cloudflare、服务器托管商、域名与网络基础设施提供商。上述服务可能在其运营地区处理必要技术信息，并受各自隐私政策、服务条款和本站配置约束。访问第三方来源链接时，适用该第三方自己的隐私规则。"],
    paragraphsEn: ["The site may rely on Google Analytics, Cloudflare, hosting, domain and network-infrastructure providers. These services may process necessary technical information in their operating regions under their own privacy terms, service terms and this site's configuration. When you follow a third-party source link, that provider's privacy rules apply."],
  },
  {
    titleZh: "保存与安全",
    titleEn: "Retention and security",
    paragraphsZh: ["应用不会建立公开访问者账户。服务器及 CDN 安全日志按照安全、故障排查、容量控制和提供商配置所需的最短合理期限轮换或删除。GA4 事件级数据的保存期限由本站 GA4 属性的数据保留设置控制，并以满足汇总访问分析所需的合理期限为确定方法；Google 的聚合报告、系统日志或依法保留的数据可能适用不同期限。本站会采用合理的访问控制，但任何互联网服务都无法承诺绝对安全。"],
    paragraphsEn: ["The application does not create public visitor accounts. Server and CDN security logs are rotated or deleted according to the shortest reasonable period required for security, troubleshooting, capacity management and provider configuration. Event-level GA4 retention is controlled by this site's GA4 property retention setting and is determined by the reasonable period needed for aggregate usage analysis. Google aggregate reports, system logs or data retained under legal obligations may follow different periods. perpdex.io applies reasonable access controls, but no internet service can promise absolute security."],
  },
  {
    titleZh: "公开链上地址",
    titleEn: "Public blockchain addresses",
    paragraphsZh: ["链上核验页面展示的地址、交易哈希和事件来自公开区块链。对于 Omni 的 User ↔ OLP 结算池，本站将非 OLP 一侧显示为“用户侧结算地址”；该地址不一定等同于用户连接钱包的 EOA，本站也不据此确认现实身份。若地址标签或分类存在错误，可以通过下方渠道提出纠正。"],
    paragraphsEn: ["Addresses, transaction hashes and events shown in on-chain views come from public blockchains. For Omni's bilateral User ↔ OLP Settlement Pools, perpdex.io labels the non-OLP side as a user-side settlement address. It may differ from the user's connected wallet EOA and is not used to establish real-world identity. Label or classification errors can be reported through the contact channel below."],
  },
  {
    titleZh: "你的选择与请求",
    titleEn: "Your choices and requests",
    paragraphsZh: ["你可以通过浏览器设置限制或删除 Cookie，也可以使用 Google 提供的 Analytics 停用工具（https://tools.google.com/dlpage/gaoptout）。根据适用法律，你可能有权询问、更正、删除或限制与自己有关的技术信息；请求时请仅提供足以定位记录的有限信息，不要发送敏感凭证。本站没有用户账户，因此不存在账户注销流程。"],
    paragraphsEn: ["You may restrict or delete cookies through your browser settings or use Google's Analytics opt-out tool (https://tools.google.com/dlpage/gaoptout). Depending on applicable law, you may be able to ask about, correct, delete or restrict technical information related to you. Provide only the limited information necessary to locate a record and never send sensitive credentials. The site has no user accounts, so there is no account-deletion process."],
  },
];

export default function PrivacyPage() {
  return <LegalPage eyebrow="LEGAL · PRIVACY" titleZh="隐私政策" titleEn="Privacy Notice" introZh="说明 perpdex.io 在提供公开研究网站时可能处理的技术信息与分析数据。" introEn="How perpdex.io may process technical information and analytics data when operating a public research site." sections={sections} effectiveDate="2026-10-02" version="1.1" />;
}
