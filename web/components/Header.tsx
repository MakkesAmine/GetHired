"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { authClient } from "@/lib/auth/client";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { locate, switchLocale } from "@/lib/steps";

import { ThemeToggle } from "./ThemeToggle";

const STEP_KEYS = ["cv", "offer", "match", "quiz"] as const;

/** The bar at the top: the four steps (where the person is, and where they can go back to), the language,
 * the theme, and who is signed in. It stays in view and blurs what passes under it. */
export function Header({ lang, dict }: { lang: Locale; dict: Dictionary["nav"] }) {
  const pathname = usePathname();
  const { step, cvId } = locate(pathname);
  const session = authClient.useSession();
  const user = session.data?.user;
  const signedIn = Boolean(user && !user.isAnonymous);
  const other: Locale = lang === "fr" ? "en" : "fr";

  const hrefFor = (index: number): string | null => {
    if (index === 0) return `/${lang}${cvId ? `/cv/${cvId}` : ""}`;
    if (index === 1 && cvId) return `/${lang}/cv/${cvId}/offer`;
    return null; // the match and the quiz are reached from the step before, never directly
  };

  return (
    <header className="bar" role="banner">
      <Link className="logo" href={`/${lang}`} aria-label="GetHired">
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <rect width="24" height="24" rx="7" fill="#FFB000" />
          <path d="M6 12.8l4 4L18 7.5" fill="none" stroke="#13202B" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        GetHired
      </Link>

      <ol className="steps" aria-label={dict.stepsLabel}>
        {STEP_KEYS.map((key, index) => {
          const href = hrefFor(index);
          const current = step === index + 1;
          const body = (
            <>
              <b>{index + 1}</b>
              <span>{dict.steps[key]}</span>
            </>
          );
          return (
            <li key={key}>
              {href ? (
                <Link href={href} aria-current={current ? "step" : undefined}>
                  {body}
                </Link>
              ) : (
                <a aria-disabled="true" aria-current={current ? "step" : undefined} role="link" tabIndex={current ? 0 : -1}>
                  {body}
                </a>
              )}
            </li>
          );
        })}
      </ol>

      <div className="tools">
        {signedIn ? (
          <>
            <Link className="navlink" href={`/${lang}/applications`} aria-current={pathname.includes("/applications") ? "page" : undefined} aria-label={dict.applications} title={dict.applications}>
              <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <rect x="3" y="7" width="18" height="13" rx="2.5" />
                <path d="M9 7V5.5A1.5 1.5 0 0110.5 4h3A1.5 1.5 0 0115 5.5V7M3 12.5h18" />
              </svg>
              <span>{dict.applications}</span>
            </Link>
            <Link className="navlink" href={`/${lang}/dashboard`} aria-current={pathname.endsWith("/dashboard") ? "page" : undefined} aria-label={dict.dashboard} title={dict.dashboard}>
              <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
                <path d="M5 20v-6M12 20V5M19 20v-9" />
              </svg>
              <span>{dict.dashboard}</span>
            </Link>
            <Link className="navlink" href={`/${lang}/documents`} aria-current={/\/(documents|letters|resumes)/.test(pathname) ? "page" : undefined} aria-label={dict.documents} title={dict.documents}>
              <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M6 3h8l4 4v14H6z" />
                <path d="M14 3v4h4M9 12h6M9 16h6" />
              </svg>
              <span>{dict.documents}</span>
            </Link>
            <Link className="btn ghost small" href={`/${lang}/account`}>
              {dict.account}
            </Link>
          </>
        ) : (
          <>
            <Link className="btn ghost small hide-narrow" href={`/${lang}/signin`}>
              {dict.signIn}
            </Link>
            <Link className="btn small" href={`/${lang}/signup`}>
              {dict.signUp}
            </Link>
          </>
        )}
        <Link
          className="lang"
          href={switchLocale(pathname, other)}
          hrefLang={other}
          lang={other}
          aria-label={dict.switchLanguageLabel}
          onClick={() => {
            document.cookie = `lang=${other}; path=/; max-age=31536000; samesite=lax`;
          }}
        >
          {other.toUpperCase()}
        </Link>
        <ThemeToggle label={dict.theme} />
      </div>
    </header>
  );
}
