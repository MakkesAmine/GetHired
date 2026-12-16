import type { Locale } from "@/lib/i18n/config";

const MAX_CHARACTERS = 200;

/** The page to go to after signing in or up, from the `next` of the address. Only a page of this site, in the
 * language of the current one: anything else (another site, a script, a path that climbs) gives the home page. */
export function safeNext(value: string | null | undefined, lang: Locale): string {
  const home = `/${lang}`;
  if (!value || value.length > MAX_CHARACTERS) return home;
  if (!(value === home || value.startsWith(`${home}/`) || value.startsWith(`${home}?`))) return home;
  if (/[\\\u0000-\u001f]/.test(value) || value.includes("//") || value.includes("..")) return home;
  return value;
}
