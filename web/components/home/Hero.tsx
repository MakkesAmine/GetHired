"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type DragEvent, type KeyboardEvent } from "react";

import { ScoreSlab } from "@/components/ScoreSlab";
import { api } from "@/lib/api/browser";
import { describeError } from "@/lib/api/errors";
import { checkCvFile } from "@/lib/cv/file";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { rememberWork } from "@/lib/storage";
import { useLastCv } from "@/lib/useLastCv";

type Phase = "idle" | "over" | "reading";

/** The first screen: the headline, the place where a CV is dropped, and the scoreboard that wakes up when
 * a file is over it, then reads it. The score itself is shown on the next page, where it climbs. */
export function Hero({ lang, dict, errors }: { lang: Locale; dict: Dictionary["home"]; errors: Dictionary["errors"] }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [problem, setProblem] = useState<string | null>(null);
  const lastCv = useLastCv();

  async function send(file: File | undefined) {
    if (!file) return;
    setProblem(null);
    const check = checkCvFile(file);
    if (check !== "ok") {
      setProblem(check === "tooBig" ? dict.tooBig : dict.notAFile);
      setPhase("idle");
      return;
    }
    setPhase("reading");
    try {
      const cv = await api.uploadCv(file, lang);
      rememberWork({ cvId: cv.id });
      router.push(`/${lang}/cv/${cv.id}`);
    } catch (error) {
      setProblem(describeError(error, errors));
      setPhase("idle");
    }
  }

  /** A fictional CV, so that the result can be seen without one's own. */
  async function trySample() {
    setProblem(null);
    try {
      const response = await fetch(`/sample-cv-${lang}.docx`);
      if (!response.ok) throw new Error("the sample is missing");
      await send(new File([await response.blob()], `sample-cv-${lang}.docx`));
    } catch {
      setProblem(errors.generic);
    }
  }

  const stop = (event: DragEvent) => event.preventDefault();
  const open = () => input.current?.click();
  const onKey = (event: KeyboardEvent) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      open();
    }
  };

  const slabState = phase === "reading" ? "reading" : "waiting";
  const stateLabel = phase === "reading" ? dict.slabReading : phase === "over" ? dict.slabReady : dict.slabWaiting;

  return (
    <section className="step hero page">
      <div>
        <p className="eyebrow">
          <i />
          {dict.eyebrow}
        </p>
        <h1>
          {dict.title1} <span>{dict.title2}</span>
        </h1>
        <p className="lead">{dict.lead}</p>

        <div
          className={`drop${phase === "over" ? " over" : ""}${phase === "reading" ? " busy" : ""}`}
          role="button"
          tabIndex={0}
          aria-label={`${dict.dropTitle}. ${dict.dropHint}`}
          aria-busy={phase === "reading"}
          onClick={open}
          onKeyDown={onKey}
          onDragEnter={(event) => {
            stop(event);
            setPhase("over");
          }}
          onDragOver={stop}
          onDragLeave={(event) => {
            stop(event);
            setPhase("idle");
          }}
          onDrop={(event) => {
            stop(event);
            void send(event.dataTransfer.files[0]);
          }}
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M12 16V4M7 9l5-5 5 5M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2" />
          </svg>
          <b>{phase === "over" ? dict.dropOver : phase === "reading" ? dict.reading : dict.dropTitle}</b>
          <small>{dict.dropHint}</small>
          <input
            ref={input}
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            tabIndex={-1}
            onChange={(event) => {
              void send(event.target.files?.[0]);
              event.target.value = ""; // the same file can be chosen again
            }}
          />
        </div>

        {problem ? (
          <p className="alert" role="alert">
            {problem}
          </p>
        ) : null}

        <div className="row" style={{ marginTop: 16 }}>
          <button className="btn" type="button" onClick={open} disabled={phase === "reading"}>
            {dict.chooseFile}
          </button>
          <button className="btn ghost" type="button" onClick={() => void trySample()} disabled={phase === "reading"}>
            {dict.sample}
          </button>
          {lastCv ? (
            <Link className="linkbtn" href={`/${lang}/cv/${lastCv}`}>
              {dict.resume}
            </Link>
          ) : null}
        </div>
        <p className="hidden-note">
          {dict.privacy} {dict.sampleNote}
        </p>
      </div>

      <ScoreSlab score={null} state={slabState} title={dict.slabTitle} stateLabel={stateLabel} outOf={dict.outOf} />
    </section>
  );
}
