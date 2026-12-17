"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { ScoreSlab } from "@/components/ScoreSlab";
import { Rewrites } from "@/components/cv/Rewrites";
import { EditInEditor } from "@/components/resumes/EditInEditor";
import { api } from "@/lib/api/browser";
import type { CvAnalysis } from "@/lib/api/client";
import { ApiError, describeError } from "@/lib/api/errors";
import { verdictKey } from "@/lib/cv/verdict";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";
import { forgetWork, rememberWork } from "@/lib/storage";

interface Props {
  lang: Locale;
  id: string;
  dict: Dictionary["cv"];
  home: Dictionary["home"];
  errors: Dictionary["errors"];
  rewrite: Dictionary["rewrite"];
  resumes: Dictionary["resumes"];
}

type State = { kind: "loading" } | { kind: "ready"; cv: CvAnalysis } | { kind: "failed"; message: string; gone: boolean };

/** The result: the scoreboard, what the score is made of, and the corrections (or the lock that an account opens). */
export function CvView({ lang, id, dict, home, errors, rewrite, resumes }: Props) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [hot, setHot] = useState<string | null>(null);
  const [filled, setFilled] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.getCv(id).then(
      (cv) => {
        if (cancelled) return;
        rememberWork({ cvId: cv.id });
        setState({ kind: "ready", cv });
        requestAnimationFrame(() => setFilled(true)); // bars fill after a first paint, one after the other
      },
      (error: unknown) => {
        if (cancelled) return;
        const gone = error instanceof ApiError && (error.status === 404 || error.code === "authentication_required");
        if (gone) forgetWork();
        setState({ kind: "failed", message: describeError(error, errors), gone });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [id, errors]);

  if (state.kind === "loading") {
    return (
      <section className="step page" aria-busy="true">
        <div className="card panel skeleton" style={{ minHeight: 320 }} />
      </section>
    );
  }

  if (state.kind === "failed") {
    return (
      <section className="step page">
        <div className="card panel" style={{ maxWidth: 640, margin: "0 auto" }}>
          <h2>{dict.pageTitle}</h2>
          <p className="alert" role="alert">
            {state.gone ? errors.cv_not_found : state.message}
          </p>
          <div className="row" style={{ marginTop: 20 }}>
            <Link className="btn" href={`/${lang}`}>
              {dict.again}
            </Link>
          </div>
        </div>
      </section>
    );
  }

  const { cv } = state;
  const signUp = `/${lang}/signup?next=${encodeURIComponent(`/${lang}/cv/${cv.id}`)}`;
  const signIn = `/${lang}/signin?next=${encodeURIComponent(`/${lang}/cv/${cv.id}`)}`;
  const until = new Intl.DateTimeFormat(lang, { dateStyle: "long", timeStyle: "short" }).format(new Date(cv.expiresAt));

  return (
    <div className="page">
      <section className="step hero">
        <div>
          <p className="eyebrow">
            <i />
            {dict.pageTitle}
          </p>
          <h1 style={{ fontSize: "clamp(2.6rem,6vw,4.6rem)" }}>{dict.resultTitle}</h1>
          <p className="lead">{dict.verdicts[verdictKey(cv.score)]}</p>
          {cv.scanned ? (
            <p className="alert" role="alert">
              {dict.scanned}
            </p>
          ) : null}
          {cv.hidden.length > 0 ? (
            <div className="note">
              <b>{dict.hiddenTitle}</b> {dict.hiddenHint}
              <ul style={{ margin: "8px 0 0", paddingLeft: 20 }}>
                {cv.hidden.map((item) => (
                  <li key={item.reason}>{item.label}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <div className="row" style={{ marginTop: 22 }}>
            <Link className="btn" href={`/${lang}/cv/${cv.id}/offer`}>
              {dict.next}
            </Link>
            <Link className="btn ghost" href={`/${lang}`}>
              {dict.again}
            </Link>
            {!cv.adviceLocked && !cv.scanned ? <EditInEditor lang={lang} cvId={cv.id} dict={resumes} errors={errors} /> : null}
          </div>
          <p className="hidden-note">{format(dict.kept, { date: until })}</p>
        </div>
        <ScoreSlab
          score={cv.score}
          state="done"
          title={home.slabTitle}
          stateLabel={home.slabDone}
          outOf={home.outOf}
          sheet={false}
          verdict={cv.adviceCount > 0 ? format(cv.adviceLocked ? dict.lockedTitle : dict.adviceHintUnlocked, { n: cv.adviceCount }) : undefined}
        />
      </section>

      <section className="split">
        <div className="card panel" data-spot>
          <h2>{dict.ledgerTitle}</h2>
          <p className="sub">{dict.ledgerHint}</p>
          <ul className={`ledger${filled ? " in" : ""}`}>
            {cv.categories.map((category, index) => (
              <li
                key={category.name}
                className={hot === category.name ? "hot" : undefined}
                onPointerEnter={() => setHot(category.name)}
                onPointerLeave={() => setHot(null)}
              >
                <span className="lbl">{category.label}</span>
                <div className="bar-track">
                  <div
                    className="bar-fill"
                    style={{ ["--w" as string]: category.maximum ? category.points / category.maximum : 0, transitionDelay: `${index * 90}ms` }}
                  />
                </div>
                <span className="pts">
                  {category.points}
                  <small style={{ color: "var(--muted)" }}> / {category.maximum}</small>
                </span>
              </li>
            ))}
          </ul>
        </div>

        <div className="card panel" data-spot>
          <h2>{dict.adviceTitle}</h2>
          {cv.adviceLocked ? (
            cv.adviceCount > 0 ? (
              <>
                <p className="sub">{dict.lockedHint}</p>
                <div className="locked">
                  <div className="seal" />
                  <div className="seal" />
                  <div className="seal" />
                  <div className="seal" />
                  <div className="lock-cta">
                    <span className="key">
                      <svg viewBox="0 0 24 24" aria-hidden="true">
                        <rect x="5" y="11" width="14" height="10" rx="2.5" fill="currentColor" />
                        <path d="M8 11V8a4 4 0 018 0v3" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
                      </svg>
                    </span>
                    <strong>{format(dict.lockedTitle, { n: cv.adviceCount })}</strong>
                    <Link className="btn" href={signUp}>
                      {dict.lockedCta}
                    </Link>
                    <Link className="linkbtn" href={signIn}>
                      {dict.lockedSignIn}
                    </Link>
                    <small style={{ color: "var(--muted)" }}>{dict.lockedKept}</small>
                  </div>
                </div>
              </>
            ) : (
              <p className="sub">{dict.lockedNoAdvice}</p>
            )
          ) : cv.advice.length === 0 ? (
            <p className="sub">{dict.adviceNone}</p>
          ) : (
            <>
              <p className="sub">{format(dict.adviceHintUnlocked, { n: cv.advice.length })}</p>
              <div className="account">
                <ol className="advice">
                  {cv.advice.map((line, index) => (
                    <li key={index} style={{ ["--i" as string]: index }}>
                      {line}
                    </li>
                  ))}
                </ol>
              </div>
            </>
          )}
        </div>
      </section>

      {/* For accounts, like the corrections: a guest sees neither. */}
      {!cv.adviceLocked && !cv.scanned ? (
        <section className="step">
          <Rewrites cvId={cv.id} dict={rewrite} errors={errors} />
        </section>
      ) : null}
    </div>
  );
}
