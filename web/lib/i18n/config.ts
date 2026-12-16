export const locales = ["fr", "en"] as const;
export type Locale = (typeof locales)[number];
export const defaultLocale: Locale = "fr";

const MAX_HEADER_CHARACTERS = 2000;

export function isLocale(value: string): value is Locale {
  return (locales as readonly string[]).includes(value);
}

/** The language a browser asks for (`Accept-Language`), among ours. Anything odd gives the default. */
export function negotiateLocale(acceptLanguage: string | null | undefined): Locale {
  if (!acceptLanguage || acceptLanguage.length > MAX_HEADER_CHARACTERS) return defaultLocale;
  let best: { locale: Locale; quality: number } | undefined;
  for (const part of acceptLanguage.split(",")) {
    const [tag, ...parameters] = part.trim().split(";");
    const locale = tag?.trim().toLowerCase().split("-")[0] ?? "";
    if (!isLocale(locale)) continue;
    let quality = 1;
    for (const parameter of parameters) {
      const [name, value] = parameter.trim().split("=");
      if (name?.trim().toLowerCase() === "q") quality = Number(value);
    }
    if (!Number.isFinite(quality) || quality <= 0 || quality > 1) continue;
    if (!best || quality > best.quality) best = { locale, quality };
  }
  return best?.locale ?? defaultLocale;
}
