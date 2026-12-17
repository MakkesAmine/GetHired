"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { DRAFT_KEY } from "@/components/resumes/ResumeEditor";
import { api as browserApi } from "@/lib/api/browser";
import type { Api, LetterSummary, ResumeDraft, ResumeSummary } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { useLastCv } from "@/lib/useLastCv";

export type DocumentsApi = Pick<Api, "listLetters" | "listResumes" | "importResume" | "resumeFromCv">;

interface Props {
  lang: Locale;
  dict: Dictionary["documents"];
  errors: Dictionary["errors"];
  client?: DocumentsApi;
}

function List<T extends { id: string; updatedAt: string }>({ lang, items, href, label }: {
  lang: Locale;
  items: T[];
  href: (item: T) => string;
  label: (item: T) => [string, string];
}) {
  const date = new Intl.DateTimeFormat(lang, { dateStyle: "medium" });
  return (
    <ul className="doclist">
      {items.map((item) => {
        const [main, detail] = label(item);
        return (
          <li key={item.id}>
            <Link href={href(item)}>
              <b>{main}</b>
              <span>{detail}</span>
            </Link>
            <time dateTime={item.updatedAt}>{date.format(new Date(item.updatedAt))}</time>
          </li>
        );
      })}
    </ul>
  );
}

/** What the account keeps: CVs written here, and cover letters. */
export function DocumentsView({ lang, dict, errors, client = browserApi }: Props) {
  const router = useRouter();
  const lastCv = useLastCv();
  const [letters, setLetters] = useState<LetterSummary[] | null>(null);
  const [resumes, setResumes] = useState<ResumeSummary[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [reading, setReading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const failed = (error: unknown) => !cancelled && setProblem(describeError(error, errors));
    client.listResumes().then((found) => !cancelled && setResumes(found.items), failed);
    client.listLetters().then((found) => !cancelled && setLetters(found.items), failed);
    return () => {
      cancelled = true;
    };
  }, [client, errors]);

  /** The model fills the fields; the editor opens on the result, to be read over before saving. */
  async function fill(read: () => Promise<ResumeDraft>) {
    setProblem(null);
    setReading(true);
    try {
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify(await read()));
      router.push(`/${lang}/resumes/new`);
    } catch (error) {
      setProblem(describeError(error, errors));
      setReading(false);
    }
  }

  const skeleton = <div className="skeleton" style={{ height: 80, marginTop: 14, borderRadius: 14 }} />;

  return (
    <section className="step page wide">
      <div className="pagehead">
        <div>
          <h1>{dict.title}</h1>
          <p className="sub">{dict.lead}</p>
        </div>
      </div>
      {problem ? (
        <p className="alert" role="alert">
          {problem}
        </p>
      ) : null}

      <div className="split">
        <div className="card panel" aria-busy={reading}>
          <h2>{dict.resumesTitle}</h2>
          {resumes === null && !problem ? skeleton : null}
          {resumes?.length === 0 ? <p className="sub">{dict.resumesNone}</p> : null}
          {resumes && resumes.length > 0 ? (
            <List lang={lang} items={resumes} href={(r) => `/${lang}/resumes/${r.id}`} label={(r) => [r.name, r.language.toUpperCase()]} />
          ) : null}
          <div className="doc-actions">
            <Link className="btn" href={`/${lang}/resumes/new`}>
              {dict.newResume}
            </Link>
            <label className={`btn ghost${reading ? " disabled" : ""}`}>
              {reading ? dict.importing : dict.importResume}
              <input
                type="file"
                accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                disabled={reading}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = ""; // the same file can be chosen again
                  if (file) void fill(() => client.importResume(file, lang));
                }}
              />
            </label>
            {lastCv ? (
              <button className="linkbtn" type="button" disabled={reading} onClick={() => void fill(() => client.resumeFromCv(lastCv))}>
                {dict.fromLast}
              </button>
            ) : null}
          </div>
          <p className="sub">{dict.importNote}</p>
          {reading ? skeleton : null}
        </div>

        <div className="card panel">
          <h2>{dict.lettersTitle}</h2>
          {letters === null && !problem ? skeleton : null}
          {letters?.length === 0 ? <p className="sub">{dict.lettersNone}</p> : null}
          {letters && letters.length > 0 ? (
            <List lang={lang} items={letters} href={(l) => `/${lang}/letters/${l.id}`} label={(l) => [l.company, l.title]} />
          ) : null}
        </div>
      </div>
    </section>
  );
}
