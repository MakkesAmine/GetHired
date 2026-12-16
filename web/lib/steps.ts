import { isLocale, type Locale } from "@/lib/i18n/config";

export interface Place {
  step: 1 | 2 | 3 | 4 | null;
  cvId?: string;
}

/** Which of the four steps (CV, offer, match, quiz) a path belongs to, and the CV it is about. */
export function locate(pathname: string): Place {
  const [, lang = "", section, id, sub] = pathname.split("/");
  if (!isLocale(lang)) return { step: null, cvId: undefined };
  if (section === undefined || section === "") return { step: 1, cvId: undefined };
  if (section === "quiz") return { step: 4, cvId: undefined };
  if (section === "cv" && id) {
    if (sub === "offer") return { step: 2, cvId: id };
    if (sub === "match") return { step: 3, cvId: id };
    return { step: 1, cvId: id };
  }
  return { step: null, cvId: undefined };
}

/** The same page in the other language. */
export function switchLocale(pathname: string, to: Locale): string {
  const parts = pathname.split("/");
  if (isLocale(parts[1] ?? "")) parts[1] = to;
  else parts.splice(1, 0, to);
  return parts.join("/").replace(/\/$/, "") || `/${to}`;
}
