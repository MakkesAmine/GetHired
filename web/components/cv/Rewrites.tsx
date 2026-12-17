"use client";

import { useEffect, useState } from "react";

import { useToast } from "@/components/Toasts";
import { api as browserApi } from "@/lib/api/browser";
import type { Api, LineChoice, RewriteLine, Rewrites as Kept } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";

export type RewritesApi = Pick<Api, "getRewrites" | "proposeRewrites" | "chooseLine" | "removeRewrites">;

type Texts = Dictionary["rewrite"];

const HOLE = /\[[^\]]*\]/; // "[chiffre ?]": the person puts the real figure there

interface LineProps {
  item: RewriteLine;
  dict: Texts;
  onChoose: (choice: LineChoice, text?: string) => Promise<void>;
}

function Line({ item, dict, onChoose }: LineProps) {
  const [editing, setEditing] = useState<string | null>(null);
  const [holeLeft, setHoleLeft] = useState(false);
  const sentence = item.text ?? item.suggestion;

  async function accept() {
    if (!item.text && item.suggestion && HOLE.test(item.suggestion)) {
      setHoleLeft(true);
      setEditing(item.suggestion);
      return;
    }
    await onChoose("accepted", item.text ?? undefined);
  }

  async function save() {
    const text = (editing ?? "").trim();
    if (!text || HOLE.test(text)) return setHoleLeft(HOLE.test(text));
    await onChoose("accepted", text);
    setEditing(null);
    setHoleLeft(false);
  }

  return (
    <li className={`rewrite rewrite-${item.status}${item.choice ? ` is-${item.choice}` : ""}`}>
      <p className="before">{item.line}</p>
      <p className="chips">
        {item.problems.map((problem) => (
          <span key={problem}>{dict.problems[problem]}</span>
        ))}
      </p>

      {editing !== null ? (
        <>
          <textarea aria-label={dict.edit} value={editing} onChange={(event) => setEditing(event.target.value)} maxLength={600} rows={2} />
          {holeLeft ? (
            <p className="alert" role="alert">
              {dict.hole}
            </p>
          ) : null}
        </>
      ) : sentence ? (
        <p className="after">{sentence}</p>
      ) : null}

      {item.text ? null : item.status === "verified" ? (
        <p className="checknote good">{dict.verified}</p>
      ) : item.status === "unchanged" ? (
        <p className="checknote">{dict.unchanged}</p>
      ) : (
        <ul className="checknote">
          {item.reasons.map((reason, index) => (
            <li key={index}>
              {reason.kind === "language"
                ? dict.wrongLanguage
                : format(item.status === "refused" ? dict.refused : dict.reasons[reason.kind], { found: reason.found })}
            </li>
          ))}
        </ul>
      )}

      <div className="row">
        {editing !== null ? (
          <>
            <button className="btn small" type="button" onClick={() => void save()}>
              {dict.save}
            </button>
            <button className="linkbtn" type="button" onClick={() => (setEditing(null), setHoleLeft(false))}>
              {dict.cancel}
            </button>
          </>
        ) : item.choice ? (
          <>
            <b className={item.choice === "accepted" ? "chosen" : undefined}>{item.choice === "accepted" ? dict.accepted : dict.rejected}</b>
            <button className="linkbtn" type="button" onClick={() => void onChoose(null)}>
              {dict.undo}
            </button>
          </>
        ) : (
          <>
            {sentence ? (
              <button className="btn small" type="button" onClick={() => void accept()}>
                {dict.accept}
              </button>
            ) : null}
            <button className="btn ghost small" type="button" onClick={() => setEditing(sentence ?? item.line)}>
              {dict.edit}
            </button>
            {sentence ? (
              <button className="linkbtn" type="button" onClick={() => void onChoose("rejected")}>
                {dict.reject}
              </button>
            ) : null}
          </>
        )}
      </div>
    </li>
  );
}

/** The weak lines of a CV, rewritten by a language model and checked: the person decides line by line. */
export function Rewrites({ cvId, dict, errors, client = browserApi }: {
  cvId: string;
  dict: Texts;
  errors: Dictionary["errors"];
  client?: RewritesApi;
}) {
  const toast = useToast();
  const [kept, setKept] = useState<Kept | null | undefined>(undefined); // undefined while it is read
  const [writing, setWriting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);

  useEffect(() => {
    let cancelled = false;
    client.getRewrites(cvId).then(
      (found) => !cancelled && setKept(found),
      (error: unknown) => {
        if (cancelled) return;
        setKept(null);
        setProblem(describeError(error, errors));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [client, cvId, errors]);

  async function attempt(work: () => Promise<void>) {
    setProblem(null);
    try {
      await work();
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  async function propose() {
    setWriting(true);
    await attempt(async () => setKept(await client.proposeRewrites(cvId)));
    setWriting(false);
  }

  const accepted = (kept?.lines ?? []).filter((item) => item.choice === "accepted").map((item) => item.text ?? item.suggestion ?? "");

  return (
    <section className="card panel rewrites" aria-busy={writing}>
      <h2>{dict.title}</h2>
      <p className="sub">{dict.intro}</p>
      {problem ? (
        <p className="alert" role="alert">
          {problem}
        </p>
      ) : null}

      {kept === null ? (
        <button className="btn" type="button" onClick={() => void propose()} disabled={writing}>
          {writing ? dict.writing : dict.button}
        </button>
      ) : null}
      {writing ? <div className="skeleton" style={{ height: 120, marginTop: 16, borderRadius: 14 }} /> : null}

      {kept ? (
        <>
          <ol className="rewritelist">
            {kept.lines.map((item, index) => (
              <Line
                key={`${kept.id}-${index}`}
                item={item}
                dict={dict}
                onChoose={(choice, text) => attempt(async () => setKept(await client.chooseLine(kept.id, index, choice, text)))}
              />
            ))}
          </ol>
          <div className="row">
            <button
              className="btn ghost"
              type="button"
              disabled={accepted.length === 0}
              onClick={() => void attempt(async () => {
                await navigator.clipboard.writeText(accepted.join("\n"));
                toast(dict.copied);
              })}
            >
              {dict.copy}
            </button>
            {confirming ? (
              <button
                className="btn small"
                type="button"
                onClick={() => void attempt(async () => {
                  await client.removeRewrites(kept.id);
                  setKept(null);
                  setConfirming(false);
                })}
              >
                {dict.confirmRemove}
              </button>
            ) : (
              <button className="linkbtn" type="button" onClick={() => setConfirming(true)}>
                {dict.remove}
              </button>
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}
