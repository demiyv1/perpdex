import { LegalPage, type LegalSection } from "@/components/LegalPage";

export const metadata = { title: "隐私政策 · Privacy Notice" };

const sections: LegalSection[] = [
  {
    titleZh: "适用范围",
    titleEn: "Scope",
    paragraphsZh: ["本说明适用于访问 CarryScope 网站及其公开只读 API 的用户。CarryScope 当前不提供用户注册、钱包连接、交易执行或公开留言功能。"],
    paragraphsEn: ["This notice applies to visitors to the CarryScope website and users of its public read-only API. CarryScope currently provides no user registration, wallet connection, trade execution or public comment feature."],
  },
  {
    titleZh: "可能处理的技术信息",
    titleEn: "Technical information that may be processed",
    paragraphsZh: ["网站服务器、反向代理、Cloudflare 或基础设施提供商可能为传输、安全、限流和故障排查处理 IP 地址、请求时间、请求路径、HTTP 方法、响应状态、User-Agent、请求标识及安全事件。CarryScope 不会要求用户提交私钥、助记词或交易凭证。"],
    paragraphsEn: ["The site server, reverse proxy, Cloudflare or infrastructure providers may process IP addresses, request times, request paths, HTTP methods, response status, user agents, request identifiers and security events for delivery, security, rate limiting and troubleshooting. CarryScope never asks users to submit private keys, seed phrases or trading credentials."],
  },
  {
    titleZh: "本地偏好与 Cookie",
    titleEn: "Local preferences and cookies",
    paragraphsZh: ["语言选择保存在浏览器本地存储中的 carryscope-language 键，用于在后续访问中恢复中文或英文界面。CarryScope 当前未在应用代码中部署广告、跨站画像或营销分析 Cookie。Cloudflare 的安全功能可能根据实际配置使用必要的技术 Cookie。"],
    paragraphsEn: ["The language choice is stored in the browser under the carryscope-language local-storage key so the Chinese or English interface can be restored. CarryScope currently deploys no advertising, cross-site profiling or marketing analytics cookies in application code. Cloudflare security features may use necessary technical cookies depending on the active configuration."],
  },
  {
    titleZh: "使用目的",
    titleEn: "Purposes",
    paragraphsZh: ["技术信息仅用于交付页面与 API、保护服务器、限制滥用、排查故障、核对性能并维护服务可靠性，不用于用户交易画像或出售个人信息。"],
    paragraphsEn: ["Technical information is used to deliver pages and APIs, protect the server, limit abuse, troubleshoot faults, review performance and maintain reliability. It is not used to build trading profiles or sell personal information."],
  },
  {
    titleZh: "处理方与跨境传输",
    titleEn: "Processors and international transfers",
    paragraphsZh: ["网站可能依赖 Cloudflare、服务器托管商、域名与网络基础设施提供商。上述服务可能在其运营地区处理必要技术信息，并受各自隐私政策和配置约束。访问第三方来源链接时，适用该第三方自己的隐私规则。"],
    paragraphsEn: ["The site may rely on Cloudflare, hosting, domain and network-infrastructure providers. These services may process necessary technical information in their operating regions under their own privacy terms and configuration. When you follow a third-party source link, that provider's privacy rules apply."],
  },
  {
    titleZh: "保存与安全",
    titleEn: "Retention and security",
    paragraphsZh: ["应用不会建立公开访问者账户或长期用户画像。服务器及 CDN 安全日志按照安全、故障排查、容量控制和提供商配置所需的最短合理期限轮换或删除。由于日志由多个基础设施层产生，实际保存时间可能不同。CarryScope 会采用合理的访问控制，但任何互联网服务都无法承诺绝对安全。"],
    paragraphsEn: ["The application does not create public visitor accounts or long-term user profiles. Server and CDN security logs are rotated or deleted according to the shortest reasonable period required for security, troubleshooting, capacity management and provider configuration. Retention may differ across infrastructure layers. CarryScope applies reasonable access controls, but no internet service can promise absolute security."],
  },
  {
    titleZh: "公开链上地址",
    titleEn: "Public blockchain addresses",
    paragraphsZh: ["链上核验页面展示的地址、交易哈希和事件来自公开区块链。CarryScope 不据此确认现实身份，也不会把对手方地址直接描述为已确认用户。若地址标签或分类存在错误，可以通过下方渠道提出纠正。"],
    paragraphsEn: ["Addresses, transaction hashes and events shown in on-chain views come from public blockchains. CarryScope does not use them to confirm real-world identity and does not describe a counterparty address as a confirmed user. Label or classification errors can be reported through the contact channel below."],
  },
  {
    titleZh: "你的选择与请求",
    titleEn: "Your choices and requests",
    paragraphsZh: ["你可以清除浏览器本地存储以删除语言偏好。根据适用法律，你也可能有权询问、更正或删除与自己有关的技术信息；请求时请提供足以定位记录的有限信息，不要发送敏感凭证。"],
    paragraphsEn: ["You can clear browser local storage to remove the language preference. Depending on applicable law, you may also be able to ask about, correct or delete technical information related to you. Provide only the limited information necessary to locate a record and never send sensitive credentials."],
  },
];

export default function PrivacyPage() {
  return <LegalPage eyebrow="LEGAL · PRIVACY" titleZh="隐私政策" titleEn="Privacy Notice" introZh="说明 CarryScope 在提供公开研究网站时可能处理的最少技术信息。" introEn="How CarryScope may process the minimum technical information needed to operate a public research site." sections={sections} />;
}
