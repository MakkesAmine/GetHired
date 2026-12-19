"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { useToast } from "@/components/Toasts";
import type { Adaptation, AdaptChange, Api, Country } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";
import { toData, type Draft } from "@/lib/resume";

export type AdaptApi = Pick<Api, "adaptResume" | "matchResume" | "createResume">;

type Texts = Dictionary["resumes"]["adapt"];
type Choice = "accepted" | "rejected";

/** The draft with one change applied, or taken back (`undo`). Skills keep their old order to undo. */
export function applyChange(draft: Draft, change: AdaptChange, undo: boolean, previous: Draft["skills"]): Draft {
  const [from, to] = undo ? [change.after, change.before] : [change.before, change.after];
  if (change.kind === "summary") return { ...draft, summary: to };
  if (change.kind === "skills") {
    return { ...draft, skills: undo ? previous : change.groups.map((g) => ({ name: g.name ?? "", items: (g.items ?? []).join(", ") })) };
  }
  const section = change.section as "experiences" | "projects";
  let done = false;
  const entries = draft[section].map((entry) => {
    if (done) return entry;
    const lines = entry.lines.split("\n");
    const at = lines.findIndex((line) => line.trim() === from);
    if (at < 0) return entry;
    done = true;
    lines[at] = to;
    return { ...entry, lines: lines.join("\n") };
  });
  return { ...draft, [section]: entries };
}

export function AdaptPanel({ lang, dict, reasons, errors, client, name, language, country, draft, onDraft }: {
  lang: Locale;
  dict: Texts;
  reasons: Dictionary["letters"]["reasons"];
  errors: Dictionary["errors"];
  client: AdaptApi;
  name: string;
  language: Locale;
  country: Country;
  draft: Draft;
  onDraft: (update: (draft: Draft) => Draft) => void;
}) {
  const router = useRouter();
  const toast = useToast();
  const [offer, setOffer] = useState("");
  const [company, setCompany] = useState("");
  const [position, setPosition] = useState("");
  const [result, setResult] = useState<Adaptation | null>(null);
  const [asked, setAsked] = useState(""); // the offer the proposals were made for
  const [choices, setChoices] = useState<Record<number, Choice>>({});
  const [previous, setPrevious] = useState<Draft["skills"]>([]);
  const [score, setScore] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);

  function show() {
    const dialog = dialogRef.current;
    if (!dialog || dialog.open) return;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", ""); // a browser without <dialog> methods (the tests)
  }

  function hide() {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
  }

  const content = JSON.stringify(toData(draft));
  useEffect(() => {
    if (!asked) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      client.matchResume(JSON.parse(content), language, asked).then(
        (found) => !cancelled && setScore(found.score),
        () => {}, // the score is a help: a refused one keeps the last shown
      );
    }, 0);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [client, content, language, asked]);

  async function propose(event: FormEvent) {
    event.preventDefault();
    const offerText = offer.trim();
    if (offerText.length < 20) return setProblem(dict.offerShort);
    setBusy(true);
    setProblem(null);
    try {
      const found = await client.adaptResume(toData(draft), language, { offerText, company: company.trim(), title: position.trim() });
      setResult(found);
      setChoices({});
      setAsked(offerText);
    } catch (error) {
      setProblem(describeError(error, errors));
    } finally {
      setBusy(false);
    }
  }

  function choose(index: number, change: AdaptChange, choice: Choice | null) {
    if (change.kind === "skills" && choice === "accepted") setPrevious(draft.skills);
    if (choice === "accepted") onDraft((d) => applyChange(d, change, false, previous));
    if (choice === null && choices[index] === "accepted") onDraft((d) => applyChange(d, change, true, previous));
    setChoices((current) => {
      const next = { ...current };
      if (choice) next[index] = choice;
      else delete next[index];
      return next;
    });
  }

  async function keepCopy() {
    setProblem(null);
    try {
      const copy = await client.createResume({ name: `${name} — ${company.trim() || dict.copySuffix}`.slice(0, 120), language, country, data: toData(draft) });
      toast(dict.copied);
      router.push(`/${lang}/resumes/${copy.id}`);
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  return (
    <div className="adapttrigger">
      <button className="btn" type="button" onClick={show}>
        {dict.open}
      </button>
      <span className="sub">{dict.openHint}</span>
      <dialog
        ref={dialogRef}
        className="adapt-dialog"
        aria-labelledby="adapt-title"
        onClick={(event) => event.target === event.currentTarget && hide()} // a click on the dim backdrop
      >
        <div className="adapt">
      <h2 id="adapt-title">{dict.title}</h2>
      <p className="sub">{dict.intro}</p>
      <form onSubmit={propose} noValidate>
        <div className="formgrid">
          <label className="field">
            <span>{dict.company}</span>
            <input value={company} maxLength={200} onChange={(event) => setCompany(event.target.value)} />
          </label>
          <label className="field">
            <span>{dict.position}</span>
            <input value={position} maxLength={200} onChange={(event) => setPosition(event.target.value)} />
          </label>
          <label className="field wide">
            <span>{dict.offer}</span>
            <textarea value={offer} maxLength={20000} rows={6} onChange={(event) => setOffer(event.target.value)} />
          </label>
        </div>
        {problem ? (
          <p className="alert" role="alert">
            {problem}
          </p>
        ) : null}
        <button className="btn" type="submit" disabled={busy}>
          {busy ? dict.proposing : dict.propose}
        </button>
      </form>

      {result ? (
        <div className="adapt-result">
          {score !== null ? <p className="matchline">{format(dict.match, { score })}</p> : null}
          {result.changes.length === 0 ? <p className="sub">{dict.nothing}</p> : null}
          <ol className="rewritelist">
            {result.changes.map((change, index) => (
              <li key={index} className={`rewrite rewrite-${change.status}${choices[index] ? ` is-${choices[index]}` : ""}`}>
                <b>{dict.kinds[change.kind]}</b>
                {change.kind === "skills" ? (
                  <p className="after">{change.groups.map((g) => (g.items ?? []).join(", ")).join(" · ")}</p>
                ) : (
                  <>
                    {change.before ? <p className="before">{change.before}</p> : null}
                    <p className="after">{change.after}</p>
                  </>
                )}
                {change.reasons.length > 0 ? (
                  <ul className="checknote">
                    {change.reasons.map((reason, i) => (
                      <li key={i}>{format(reasons[reason.kind], { found: reason.found })}</li>
                    ))}
                  </ul>
                ) : null}
                <div className="row">
                  {choices[index] ? (
                    <>
                      <b className={choices[index] === "accepted" ? "chosen" : undefined}>{choices[index] === "accepted" ? dict.accepted : dict.rejected}</b>
                      <button className="linkbtn" type="button" onClick={() => choose(index, change, null)}>
                        {dict.undo}
                      </button>
                    </>
                  ) : (
                    <>
                      <button className="btn small" type="button" onClick={() => choose(index, change, "accepted")}>
                        {dict.accept}
                      </button>
                      <button className="linkbtn" type="button" onClick={() => choose(index, change, "rejected")}>
                        {dict.reject}
                      </button>
                    </>
                  )}
                </div>
              </li>
            ))}
          </ol>
          {result.refused > 0 ? <p className="sub">{format(dict.refused, { n: result.refused })}</p> : null}
          {result.missing.length > 0 ? (
            <div className="note">
              <b>{dict.missing}</b>
              <ul className="chips">
                {result.missing.map((skill) => (
                  <li key={skill}>
                    <span>{skill}</span>
                  </li>
                ))}
              </ul>
              <p className="sub">{dict.missingHint}</p>
            </div>
          ) : null}
          <button className="btn ghost" type="button" onClick={() => void keepCopy()}>
            {format(dict.copy, { company: company.trim() || dict.copySuffix })}
          </button>
          <p className="sub">{dict.copyNote}</p>
        </div>
      ) : null}
        </div>
        <button className="x btn ghost small" type="button" onClick={hide} aria-label={dict.close}>
          ✕
        </button>
      </dialog>
    </div>
  );
}
