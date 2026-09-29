import type { DexId } from "./dex";

export type ProtocolPartnerLink = {
  officialUrl: string;
  partnerUrl: string;
  benefitZh: string;
  benefitEn: string;
  verifiedAt: string;
};

// Public, non-secret configuration. A protocol access panel is rendered only
// when a verified partnerUrl is present for that protocol.
export const protocolPartnerLinks: Partial<Record<DexId, ProtocolPartnerLink>> = {};

export const hasActivePartnerLinks = Object.values(protocolPartnerLinks)
  .some(link => Boolean(link?.partnerUrl));

export function getProtocolPartnerLink(id: DexId) {
  const link = protocolPartnerLinks[id];
  return link?.partnerUrl ? link : null;
}
