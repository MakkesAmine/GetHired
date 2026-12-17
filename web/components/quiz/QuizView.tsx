"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { api as browserApi } from "@/lib/api/browser";
import type { Api, AskedQuestion, QuizResult, QuizState } from "@/lib/api/client";
import { ApiError, describeError } from "@/lib/api/errors";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";
import { recallWork } from "@/lib/storage";

export type QuizApi = Pick<Api, "getQuiz" | "nextQuestion" | "answer" | "getResult" | "reportQuestion">;

export interface Progress {
  status: QuizState["status"];
  planned: number | null;
  prepared: number;
  quotaReached: boolean;
  failure: QuizState["failure"];
  skills?: string[]; // chosen after the quiz is created
}

/** Follows the preparation of a quiz; returns what stops following. */
export type Follow = (id: string, onProgress: (progress: Progress) => void) => () => void;

const followWithEvents: Follow = (id, onProgress) => {
  let source: EventSource;
  let closed = false;
  const read = (event: Event) => {
    try {
      onProgress(JSON.parse((event as MessageEvent<string>).data) as Progress);
    } catch {
      // A message that is not one of ours: ignored.
    }
  };
  const open = () => {
    source = new EventSource(`/backend/quizzes/${id}/events`);
    source.addEventListener("progress", read);
    for (const end of ["done", "failed"]) {
      source.addEventListener(end, (event) => {
        read(event);
        closed = true;
        source.close();
      });
    }
    source.addEventListener("timeout", () => {
      source.close();
      if (!closed) open(); // the server closes long streams: follow again
    });
  };
  open();
  return () => {
    closed = true;
    source.close();
  };
};

type View =
  | { kind: "loading" }
  | { kind: "gone"; message: string; account?: boolean }
  | { kind: "lobby" }
  | { kind: "waiting"; delay: number }
  | { kind: "question"; question: AskedQuestion; deadline: number }
  | { kind: "result"; result: QuizResult }
  | { kind: "broken"; message: string };

interface Props {
  lang: Locale;
  id: string;
  dict: Dictionary["quiz"];
  errors: Dictionary["errors"];
  /** Replaced in the tests. */
  client?: QuizApi;
  follow?: Follow;
}

const LETTERS = "ABCD";
const CIRCUMFERENCE = 169.6; // 2 * pi * 27
const LOW_SECONDS = 10;

const Alert = ({ children }: { children: React.ReactNode }) => (
  <p className="alert" role="alert">
    {children}
  </p>
);

/** Takes a quiz: what will be asked, then one question at a time with the time of the server, then the
 * result, private. The answers and explanations are only sent by the API once everything is answered. */
export function QuizView({ lang, id, dict, errors, client = browserApi, follow = followWithEvents }: Props) {
  const [view, setView] = useState<View>({ kind: "loading" });
  const [quiz, setQuiz] = useState<QuizState | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const sending = useRef(false);
  const [attempt, setAttempt] = useState(0); // "try again" loads the quiz once more
  const expired = useRef<number | null>(null); // the question that ran out of time and was already sent
  const alive = useRef(true);

  const failureWords = useCallback(
    (failure: QuizState["failure"]) => (failure === "no_skill" ? dict.failedNoSkill : dict.failedNothing),
    [dict],
  );

  const showResult = useCallback(async () => {
    try {
      const result = await client.getResult(id);
      if (alive.current) setView({ kind: "result", result });
    } catch (error) {
      if (alive.current) setView({ kind: "broken", message: describeError(error, errors) });
    }
  }, [client, id, errors]);

  /** Asks the API for the next question, and shows what it says. */
  const advance = useCallback(async () => {
    try {
      const next = await client.nextQuestion(id);
      if (!alive.current) return;
      setPicked(null);
      if (next.state === "question" && next.question) {
        setNow(Date.now());
        setView({ kind: "question", question: next.question, deadline: Date.now() + next.question.secondsLeft * 1000 });
      } else if (next.state === "preparing") {
        setView({ kind: "waiting", delay: (next.retryAfter ?? 2) * 1000 }); // a new object: waits, asks again
      } else if (next.state === "finished") {
        await showResult();
      } else {
        setView({ kind: "gone", message: dict.failedNothing });
      }
    } catch (error) {
      if (alive.current) setView({ kind: "broken", message: describeError(error, errors) });
    }
  }, [client, id, errors, dict, showResult]);

  useEffect(() => {
    alive.current = true;
    client.getQuiz(id).then(
      (state) => {
        if (!alive.current) return;
        setQuiz(state);
        if (state.status === "failed") setView({ kind: "gone", message: failureWords(state.failure) });
        else if (state.finished) void showResult();
        else setView({ kind: "lobby" });
      },
      (error: unknown) => {
        if (!alive.current) return;
        const account = error instanceof ApiError && (error.code === "authentication_required" || error.code === "account_required");
        setView({ kind: "gone", message: account ? dict.accountNeeded : describeError(error, errors), account });
      },
    );
    return () => {
      alive.current = false;
    };
  }, [client, id, errors, dict, failureWords, showResult, attempt]);

  useEffect(() => {
    if (view.kind !== "waiting") return;
    const timer = setTimeout(() => void advance(), view.delay);
    return () => clearTimeout(timer);
  }, [view, advance]);

  const preparing = quiz?.status === "preparing";
  useEffect(() => {
    if (!preparing) return;
    return follow(id, (progress) => {
      setQuiz((current) =>
        current && {
          ...current,
          status: progress.status,
          skills: progress.skills ?? current.skills,
          plannedCount: progress.planned,
          preparedCount: progress.prepared,
          quotaReached: progress.quotaReached,
          failure: progress.failure,
        },
      );
      if (progress.status === "failed") setView({ kind: "gone", message: failureWords(progress.failure) });
    });
  }, [preparing, follow, id, failureWords]);

  const submit = useCallback(
    async (choice: number | null) => {
      if (view.kind !== "question" || sending.current) return;
      sending.current = true;
      setPicked(choice);
      setProblem(null);
      try {
        await client.answer(id, view.question.number, choice);
      } catch (error) {
        // Already answered (two tabs, a double send): the next question is what there is to show.
        if (!(error instanceof ApiError && error.status === 409)) {
          setProblem(describeError(error, errors));
          setPicked(null);
          sending.current = false;
          return;
        }
      }
      await advance();
      sending.current = false;
    },
    [view, client, id, errors, advance],
  );

  const asking = view.kind === "question";
  useEffect(() => {
    if (view.kind !== "question") return;
    const { deadline, question } = view;
    const timer = setInterval(() => {
      const at = Date.now();
      setNow(at);
      // The time is over: no answer is sent, once (if that send fails, the person can still choose).
      if (at >= deadline && expired.current !== question.number) {
        expired.current = question.number;
        void submit(null);
      }
    }, 250);
    return () => clearInterval(timer);
  }, [view, submit]);

  const left = view.kind === "question" ? Math.max(0, Math.ceil((view.deadline - now) / 1000)) : 0;
  const number = view.kind === "question" ? view.question.number : null;

  useEffect(() => {
    if (!asking) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const letter = LETTERS.indexOf(event.key.toUpperCase());
      const digit = ["1", "2", "3", "4"].indexOf(event.key);
      const choice = letter >= 0 ? letter : digit;
      if (choice >= 0 && event.key.length === 1) void submit(choice);
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [asking, submit]);

  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (number !== null) heading.current?.focus(); // a new question is announced and reached from the keyboard
  }, [number]);

  const work = typeof window === "undefined" ? null : recallWork();
  const back = work?.cvId && work.matchId ? `/${lang}/cv/${work.cvId}/match/${work.matchId}` : null;

  if (view.kind === "loading") {
    return (
      <section className="step page" aria-busy="true">
        <div className="card quiz skeleton" />
      </section>
    );
  }

  if (view.kind === "gone" || view.kind === "broken") {
    return (
      <section className="step page">
        <div className="card quiz">
          <h1 style={{ fontSize: "2.4rem", marginBottom: 14 }}>{dict.pageTitle}</h1>
          <Alert>{view.message}</Alert>
          <div className="row" style={{ marginTop: 20 }}>
            {view.kind === "broken" ? (
              <button
                className="btn"
                type="button"
                onClick={() => {
                  setView({ kind: "loading" });
                  setAttempt((value) => value + 1);
                }}
              >
                {dict.retry}
              </button>
            ) : null}
            {view.kind === "gone" && view.account ? (
              <Link className="btn" href={`/${lang}/signup?next=${encodeURIComponent(`/${lang}/quiz/${id}`)}`}>
                {dict.accountNeeded}
              </Link>
            ) : null}
            <Link className="btn ghost" href={`/${lang}`}>
              {dict.home}
            </Link>
          </div>
        </div>
      </section>
    );
  }

  if (view.kind === "result") {
    return <Result lang={lang} id={id} dict={dict} errors={errors} result={view.result} client={client} back={back} />;
  }

  const prepared = quiz?.preparedCount ?? 0;
  const planned = quiz?.plannedCount ?? null;
  // Once nothing more is coming, the questions are the ones that could be written (some may have failed).
  const total = quiz?.status === "ready" ? prepared : planned;

  return (
    <section className="step page">
      <div className="card quiz">
        {view.kind === "lobby" ? (
          <div className="lobby">
            <h1 style={{ fontSize: "clamp(2.2rem,5vw,3.2rem)" }}>{dict.pageTitle}</h1>
            <p className="sub">{dict.lead}</p>
            <h2 style={{ fontSize: "1.4rem", margin: "22px 0 10px" }}>{dict.skillsTitle}</h2>
            <ul className="chips in" style={{ listStyle: "none", padding: 0 }}>
              {quiz?.skills.map((skill) => (
                <li className="chip" key={skill}>
                  {skill}
                </li>
              ))}
            </ul>
            <p role="status" style={{ marginTop: 22, fontWeight: 600 }}>
              {planned === null
                ? dict.choosing
                : quiz?.status === "preparing"
                  ? format(dict.preparing, { done: prepared, total: planned })
                  : format(dict.ready, { n: prepared })}
            </p>
            {planned ? (
              <div className="bar-track" aria-hidden="true">
                <div className="bar-fill live" style={{ ["--w" as string]: prepared / planned }} />
              </div>
            ) : null}
            {quiz?.quotaReached ? <p className="note">{dict.quota}</p> : null}
            {quiz?.status === "preparing" && prepared > 0 ? <p className="hint">{dict.canStart}</p> : null}
            <div className="row" style={{ marginTop: 22 }}>
              <button className="btn" type="button" onClick={() => void advance()} disabled={prepared === 0}>
                {(quiz?.answeredCount ?? 0) > 0 ? dict.resume : dict.start}
              </button>
              {back ? (
                <Link className="linkbtn" href={back}>
                  {dict.back}
                </Link>
              ) : null}
            </div>
          </div>
        ) : null}

        {view.kind === "waiting" ? (
          <div className="lobby" style={{ textAlign: "center" }}>
            <div className="spinner" aria-hidden="true" />
            <p role="status">{dict.waiting}</p>
          </div>
        ) : null}

        {view.kind === "question" ? (
          <>
            <div className="qtop">
              <div className="dots" role="img" aria-label={format(dict.question, { number: view.question.number, total: total ?? view.question.number })}>
                {Array.from({ length: total ?? view.question.number }, (_, index) => (
                  <i key={index} className={`${index + 1 < view.question.number ? "on" : ""}${index + 1 === view.question.number ? " on cur" : ""}`} />
                ))}
              </div>
              <div className={`timer${left <= LOW_SECONDS ? " low" : ""}`} role="timer" aria-label={dict.timeLeft}>
                <svg viewBox="0 0 64 64" aria-hidden="true">
                  <circle className="t" cx="32" cy="32" r="27" />
                  <circle className="v" cx="32" cy="32" r="27" strokeDasharray={CIRCUMFERENCE} strokeDashoffset={CIRCUMFERENCE * (1 - Math.min(1, left / 60))} />
                </svg>
                <b>{left}</b>
              </div>
            </div>
            <p className="sr" aria-live="polite">
              {left === LOW_SECONDS ? `${dict.timeLeft} : ${LOW_SECONDS} s` : ""}
            </p>
            <div className="qslide" key={view.question.number}>
              <p className="qskill">
                {view.question.skill}
                <em>{format(dict.level, { level: view.question.level })}</em>
              </p>
              <h1 className="qstem" ref={heading} tabIndex={-1}>
                {view.question.stem}
              </h1>
              <div className="choices">
                {view.question.choices.map((choice, index) => (
                  <button
                    key={index}
                    type="button"
                    className={`choice${picked === index ? " picked" : ""}`}
                    onClick={() => void submit(index)}
                    aria-keyshortcuts={`${LETTERS[index]} ${index + 1}`}
                  >
                    <kbd aria-hidden="true">{LETTERS[index]}</kbd>
                    <span>{choice}</span>
                  </button>
                ))}
              </div>
              {problem ? <Alert>{problem}</Alert> : null}
              <div className="ai">
                <span>{dict.aiNote}</span>
                <span>{dict.keyboard}</span>
                <button className="linkbtn" type="button" onClick={() => void submit(null)}>
                  {dict.skip}
                </button>
              </div>
            </div>
          </>
        ) : null}
      </div>
    </section>
  );
}

function Result({ lang, id, dict, errors, result, client, back }: {
  lang: Locale;
  id: string;
  dict: Dictionary["quiz"];
  errors: Dictionary["errors"];
  result: QuizResult;
  client: QuizApi;
  back: string | null;
}) {
  const [reported, setReported] = useState<number[]>([]);
  const [problem, setProblem] = useState<string | null>(null);

  async function report(number: number) {
    setProblem(null);
    try {
      await client.reportQuestion(id, number);
      setReported((current) => [...current, number]);
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  return (
    <section className="step page">
      <div className="card quiz">
        <span className="private">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="5" y="11" width="14" height="10" rx="2.5" fill="currentColor" />
            <path d="M8 11V8a4 4 0 018 0v3" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
          </svg>
          {dict.private}
        </span>
        <h1 style={{ fontSize: "clamp(2.2rem,5vw,3.2rem)", margin: "14px 0 6px" }}>{dict.resultTitle}</h1>
        <div className="tally">
          <strong>{format(dict.score, { right: result.right, total: result.total })}</strong>
        </div>
        <div style={{ marginTop: 18 }}>
          {result.skills.map((skill, index) => (
            <div className="skillrow" key={skill.skill}>
              <b>{skill.skill}</b>
              {skill.verdict === "too_few" ? (
                <div className="bar-track unsure" aria-hidden="true" />
              ) : (
                <div className="bar-track" aria-hidden="true">
                  <div className="bar-fill live" style={{ ["--w" as string]: skill.asked ? skill.right / skill.asked : 0, transitionDelay: `${index * 120}ms` }} />
                </div>
              )}
              <span>
                {format(dict.score, { right: skill.right, total: skill.asked })} · {skill.label}
              </span>
            </div>
          ))}
        </div>
        <p className="note">{result.limits}</p>
        <p className="note">{result.warning}</p>

        <h2 style={{ fontSize: "1.8rem", margin: "28px 0 12px" }}>{dict.detailTitle}</h2>
        {problem ? <Alert>{problem}</Alert> : null}
        <ol className="outcomes">
          {result.outcomes.map((outcome) => (
            <li key={outcome.number} className={outcome.right ? "right" : "wrong"}>
              <p className="verdict-tag">{outcome.right ? dict.right : dict.wrong}</p>
              <p className="stem">
                {outcome.number}. {outcome.stem}
              </p>
              <p>{outcome.yourChoice ? format(dict.yourAnswer, { choice: outcome.yourChoice }) : dict.noAnswer}</p>
              {outcome.late ? <p className="hint">{dict.late}</p> : null}
              {outcome.right ? null : <p>{format(dict.rightAnswers, { choices: outcome.rightChoices.join(" · ") })}</p>}
              <p className="hint">{outcome.explanation}</p>
              {reported.includes(outcome.number) ? (
                <p className="ok" role="status">
                  {dict.reported}
                </p>
              ) : (
                <button className="linkbtn" type="button" onClick={() => void report(outcome.number)} aria-label={`${dict.report} ${outcome.number}`}>
                  {dict.report}
                </button>
              )}
            </li>
          ))}
        </ol>
        <div className="row" style={{ marginTop: 22 }}>
          {back ? (
            <Link className="btn" href={back}>
              {dict.back}
            </Link>
          ) : null}
          <Link className="btn ghost" href={`/${lang}`}>
            {dict.home}
          </Link>
        </div>
      </div>
    </section>
  );
}
