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
          <Link className="btn ghost small" href={`/${lang}/account`}>
            {dict.account}
          </Link>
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
