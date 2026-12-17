"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { authClient } from "@/lib/auth/client";
import type { Locale } from "@/lib/i18n/config";

/** What is for people with an account: a guest is told why, and offered to create one (and then come back).
 * The API refuses a guest anyway; this is for saying it well. */
export function AccountOnly({ lang, next, text, signUp, signIn, children }: {
  lang: Locale;
  next: string;
  text: string;
  signUp: string;
  signIn: string;
  children: ReactNode;
}) {
  const session = authClient.useSession();
  if (session.isPending) {
    return (
      <section className="step page" aria-busy="true">
        <div className="card panel skeleton narrow" style={{ minHeight: 220 }} />
      </section>
    );
  }
  if (session.data?.user && !session.data.user.isAnonymous) return <>{children}</>;
  const back = encodeURIComponent(next);
  return (
    <section className="step page">
      <div className="card panel narrow">
        <p className="sub">{text}</p>
        <div className="row">
          <Link className="btn" href={`/${lang}/signup?next=${back}`}>
            {signUp}
          </Link>
          <Link className="btn ghost" href={`/${lang}/signin?next=${back}`}>
            {signIn}
          </Link>
        </div>
      </div>
    </section>
  );
}
