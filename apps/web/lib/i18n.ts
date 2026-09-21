export type LocalizedText = string | { zh: string; en: string };

export const bi = (zh: string, en: string): LocalizedText => ({ zh, en });
