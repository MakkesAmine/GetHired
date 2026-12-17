"use client";

import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ScoreSlab } from "@/components/ScoreSlab";
import { api } from "@/lib/api/browser";
import type { MatchResult, OfferAnalysis } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { authClient } from "@/lib/auth/client";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";

type Filter = "all" | "have" | "miss";
type State = { kind: "loading" } | { kind: "ready"; match: MatchResult; offer: OfferAnalysis } | { kind: "failed"; message: string };

const TICK = <path d="M4 12.5l5 5L20 6.5" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />;
const CROSS = <path d="M5 5l14 14M19 5L5 19" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />;

interface Props {
  lang: Locale;
  cvId: string;
  matchId: string;
  dict: Dictionary["match"];
  home: Dictionary["home"];
  cv: Dictionary["cv"];
  errors: Dictionary["errors"];
  letters: Dictionary["letters"];
}

/** The match: the score, which skills the offer asks for are in the CV and which are not (filterable, and the
 * list moves when it changes), and what else makes the score. */
export function MatchView({ lang, cvId, matchId, dict, home, errors, letters }: Props) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [filter, setFilter] = useState<Filter>("all");
  const router = useRouter();
  const [starting, setStarting] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const session = authClient.useSession();
  const account = Boolean(session.data?.user && !session.data.user.isAnonymous);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const match = await api.getMatch(matchId);
        const offer = await api.getOffer(match.offerId);
        if (!cancelled) setState({ kind: "ready", match, offer });
      } catch (error) {
        if (!cancelled) setState({ kind: "failed", message: describeError(error, errors) });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [matchId, errors]);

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
          <p className="alert" role="alert">
            {state.message}
          </p>
          <Link className="btn" style={{ marginTop: 20 }} href={`/${lang}/cv/${cvId}`}>
            {dict.another}
          </Link>
        </div>
      </section>
    );
  }

  const { match, offer } = state;
  const missingRequired = new Set(match.signals.find((s) => s.name === "required_skills")?.missing ?? []);
  const missingOptional = new Set(match.signals.find((s) => s.name === "optional_skills")?.missing ?? []);
  // Compared by their reference name (English), shown in the language of the page.
  const shownAs = (s: { title: string; titleFr?: string | null }) => (lang === "fr" ? s.titleFr || s.title : s.title);
  const skills = [
    ...offer.skills.filter((s) => s.key).map((s) => ({ title: s.title, shown: shownAs(s), have: !missingRequired.has(s.title) })),
    ...offer.optionalSkills.filter((s) => s.key).map((s) => ({ title: s.title, shown: shownAs(s), have: !missingOptional.has(s.title) })),
  ];
  const haveCount = skills.filter((s) => s.have).length;
  const shown = skills.filter((s) => filter === "all" || (filter === "have") === s.have);
  const next = encodeURIComponent(`/${lang}/cv/${cvId}/match/${match.id}`);

  async function startQuiz() {
    setStarting(true);
    setRefused(null);
    try {
      const quiz = await api.createQuiz(cvId, match.offerId, lang);
      router.push(`/${lang}/quiz/${quiz.id}`);
    } catch (error) {
      setRefused(describeError(error, errors));
      setStarting(false);
    }
  }

  return (
    <div className="page">
      <section className="step hero">
        <div>
          <h1 style={{ fontSize: "clamp(2.6rem,6vw,4.6rem)" }}>{dict.title}</h1>
          <p className="lead">{format(dict.covered, { have: haveCount, total: skills.length })}</p>
          <p className="note">{dict.note}</p>
          <div className="row" style={{ marginTop: 22 }}>
            {account ? (
              <button className="btn" type="button" onClick={() => void startQuiz()} disabled={starting}>
                {starting ? dict.quizStarting : dict.quiz}
              </button>
            ) : (
              <Link className="btn" href={`/${lang}/signup?next=${next}`}>
                {dict.quizLocked}
              </Link>
            )}
            {account ? (
              <Link className="btn ghost" href={`/${lang}/letters/new?cv=${cvId}&offer=${match.offerId}`}>
                {letters.fromMatch}
              </Link>
            ) : null}
            {account ? (
              <Link className="btn ghost" href={`/${lang}/applications/new?match=${match.id}`}>
                {dict.follow}
              </Link>
            ) : null}
            <Link className="btn ghost" href={`/${lang}/cv/${cvId}/offer`}>
              {dict.another}
            </Link>
          </div>
          {refused ? (
            <p className="alert" role="alert">
              {refused}
            </p>
          ) : null}
        </div>
        <ScoreSlab score={match.score} state="done" title={dict.slabTitle} stateLabel={home.slabDone} outOf={home.outOf} sheet={false} verdict={match.modelRank !== null ? format(dict.reference, { rank: Math.round(match.modelRank) }) : undefined} />
      </section>

      <section className="split">
        <div className="card panel" data-spot>
          <h2>{dict.skillsTitle}</h2>
          <div className="seg" role="group" aria-label={dict.filterLabel} style={{ display: "inline-flex", margin: "10px 0 6px" }}>
            {(["all", "have", "miss"] as const).map((key) => (
              <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)} className={filter === key ? "on" : undefined}>
                {dict[key]}
              </button>
            ))}
          </div>
          <m.ul className="chips in" layout style={{ listStyle: "none", padding: 0 }}>
            <AnimatePresence mode="popLayout" initial={false}>
              {shown.map((skill, index) => (
                <m.li
                  key={skill.title}
                  style={{ ["--i" as string]: index }}
                  layout
                  initial={{ opacity: 0, scale: 0.85 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.85 }}
                  transition={{ type: "spring", stiffness: 420, damping: 32 }}
                  className={`chip ${skill.have ? "have" : "miss"}`}
                >
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    {skill.have ? TICK : CROSS}
                  </svg>
                  <span>{skill.shown}</span>
                  <span className="sr">{skill.have ? dict.have : dict.miss}</span>
                </m.li>
              ))}
            </AnimatePresence>
          </m.ul>
        </div>

        <div className="card panel" data-spot>
          <h2>{dict.detailTitle}</h2>
          <ul className="ledger in" style={{ marginTop: 14 }}>
            {match.signals
              .filter((signal) => signal.worth !== null && signal.earned !== null)
              .map((signal, index) => (
                <li key={signal.name}>
                  <span className="lbl">{signal.label}</span>
                  <div className="bar-track">
                    <div className="bar-fill" style={{ ["--w" as string]: signal.worth ? (signal.earned ?? 0) / signal.worth : 0, transitionDelay: `${index * 90}ms` }} />
                  </div>
                  <span className="pts">{signal.detail}</span>
                </li>
              ))}
          </ul>
          <p className="hint" style={{ marginTop: 14 }}>
            {match.note}
          </p>
        </div>
      </section>
    </div>
  );
}
