import { isLocale, negotiateLocale, type Locale } from "./config";

/** Where to send a request whose path has no language yet, or `null` when it already has one.
 * The choice of the person (the `lang` cookie, set by the language switch) comes before the browser's. */
export function localeRedirect(
  pathname: string,
  search: string,
  acceptLanguage: string | null | undefined,
  cookie: string | undefined,
): string | null {
  const first = pathname.split("/")[1] ?? "";
  if (isLocale(first)) return null;
  const chosen: Locale = cookie && isLocale(cookie) ? cookie : negotiateLocale(acceptLanguage);
  return `/${chosen}${pathname === "/" ? "" : pathname}${search}`;
}
