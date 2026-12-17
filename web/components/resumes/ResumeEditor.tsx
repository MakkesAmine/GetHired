"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { BackLink } from "@/components/BackLink";
import { DeleteButton } from "@/components/DeleteButton";
import { useToast } from "@/components/Toasts";
import { api as browserApi } from "@/lib/api/browser";
import type { Api, Country, ResumeDraft, ResumeScore } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { saveFile, slug } from "@/lib/download";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";
import { emptyDraft, emptyEntry, toData, toDraft, type Draft, type EntryDraft } from "@/lib/resume";

import { AdaptPanel, type AdaptApi } from "./AdaptPanel";

export type EditorApi = Pick<
  Api,
  "getResume" | "saveResume" | "createResume" | "deleteResume" | "scoreResume" | "resumeFile" | "getProfile" | "saveProfile"
> &
  Partial<AdaptApi>;

/** Where an imported draft waits for the editor (this tab only, read once). */
export const DRAFT_KEY = "gethired:v1:resume-draft";

type Texts = Dictionary["resumes"];
type Sections = "experiences" | "education" | "projects";

interface Meta {
  name: string;
  language: Locale;
  country: Country;
}

function readDraft(): ResumeDraft | null {
  try {
    const kept = sessionStorage.getItem(DRAFT_KEY);
    return kept ? (JSON.parse(kept) as ResumeDraft) : null;
  } catch {
    return null;
  }
}

function Field({ label, value, onChange, max, placeholder }: { label: string; value: string; onChange: (value: string) => void; max: number; placeholder?: string }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input value={value} maxLength={max} placeholder={placeholder} onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}

function Area({ label, value, onChange, max, rows = 3, hint }: { label: string; value: string; onChange: (value: string) => void; max: number; rows?: number; hint?: string }) {
  return (
    <label className="field wide">
      <span>{label}</span>
      <textarea value={value} maxLength={max} rows={rows} onChange={(event) => onChange(event.target.value)} />
      {hint ? <small className="hint">{hint}</small> : null}
    </label>
  );
}

function Entries({ section, dict, entries, onChange, problems }: {
  section: Sections;
  dict: Texts;
  entries: EntryDraft[];
  onChange: (entries: EntryDraft[]) => void;
  problems: Map<string, string[]>;
}) {
  const set = (index: number, patch: Partial<EntryDraft>) => onChange(entries.map((e, i) => (i === index ? { ...e, ...patch } : e)));
  const move = (index: number, by: -1 | 1) => {
    const next = [...entries];
    const [taken] = next.splice(index, 1);
    next.splice(index + by, 0, taken!);
    onChange(next);
  };

  return (
    <fieldset className="section">
      <legend>{dict.sections[section]}</legend>
      {entries.map((entry, index) => {
        const weak = entry.lines.split("\n").map((l) => l.trim()).filter((l) => problems.has(l));
        return (
          <div className="entry" key={index}>
            <div className="formgrid">
              <Field label={dict.entryTitle[section]} value={entry.title} max={200} onChange={(title) => set(index, { title })} />
              <Field label={dict.organisation[section]} value={entry.organisation} max={200} onChange={(organisation) => set(index, { organisation })} />
              <Field label={dict.city} value={entry.city} max={120} onChange={(city) => set(index, { city })} />
              <div className="dates">
                <Field label={dict.start} value={entry.start} max={20} placeholder="2025" onChange={(start) => set(index, { start })} />
                <Field label={dict.end} value={entry.end} max={20} placeholder={dict.present} onChange={(end) => set(index, { end })} />
              </div>
              <Area label={dict.lines} value={entry.lines} max={4800} rows={4} onChange={(lines) => set(index, { lines })} />
            </div>
            {section !== "education" && weak.length > 0 ? (
              <ul className="linehints">
                {weak.map((line) => (
                  <li key={line}>
                    <q>{line}</q> {problems.get(line)!.map((p) => dict.problems[p as keyof Texts["problems"]]).join(" · ")}
                  </li>
                ))}
              </ul>
            ) : null}
            <div className="row entry-tools">
              <button className="linkbtn" type="button" disabled={index === 0} onClick={() => move(index, -1)}>
                {dict.moveUp}
              </button>
              <button className="linkbtn" type="button" disabled={index === entries.length - 1} onClick={() => move(index, 1)}>
                {dict.moveDown}
              </button>
              <button className="linkbtn" type="button" onClick={() => onChange(entries.filter((_, i) => i !== index))}>
                {dict.removeEntry}
              </button>
            </div>
          </div>
        );
      })}
      <button className="btn ghost small" type="button" onClick={() => onChange([...entries, emptyEntry()])}>
        {dict.add[section]}
      </button>
    </fieldset>
  );
}

function Preview({ dict, score }: { dict: Texts; score: ResumeScore | null }) {
  return (
    <section className="preview" aria-label={dict.preview}>
      {score?.blocks.map((block, index) => (
        <p key={index} className={`pv-${block.kind}`}>
          {block.kind === "bullet" ? `• ${block.text}` : block.text}
        </p>
      ))}
    </section>
  );
}

export function ResumeEditor({ lang, id, dict, errors, reasons, client = browserApi, scoreDelay = 1200 }: {
  lang: Locale;
  id?: string;
  dict: Texts;
  errors: Dictionary["errors"];
  reasons?: Dictionary["letters"]["reasons"]; // with them, the CV can be adapted to an offer
  client?: EditorApi;
  scoreDelay?: number;
}) {
  const router = useRouter();
  const toast = useToast();
  const [imported, setImported] = useState<ResumeDraft | null>(null);
  const [meta, setMeta] = useState<Meta>({ name: dict.defaultName, language: lang, country: "fr" });
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [ready, setReady] = useState(false);
  const [version, setVersion] = useState<number | null>(null);
  const [kept, setKept] = useState(""); // what the server holds, to know what is not saved yet
  const [score, setScore] = useState<ResumeScore | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [gone, setGone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [contactsAt, setContactsAt] = useState(0); // saved contacts change the note: score again

  const data = toData(draft);
  const snapshot = JSON.stringify({ ...meta, data });
  const unsaved = ready && snapshot !== kept;

  useEffect(() => {
    let cancelled = false;
    if (id) {
      client.getResume(id).then(
        (found) => {
          if (cancelled) return;
          const loaded = { name: found.name, language: found.language, country: found.country };
          const written = toDraft(found.data);
          setMeta(loaded);
          setDraft(written);
          setVersion(found.version);
          setKept(JSON.stringify({ ...loaded, data: toData(written) }));
          setReady(true);
        },
        (error: unknown) => !cancelled && setGone(describeError(error, errors)),
      );
    } else {
      const start = readDraft();
      // Read after mounting: what waits in the tab's storage is unknown while the page is built.
      queueMicrotask(() => {
        if (cancelled) return;
        if (start) {
          setImported(start);
          setDraft(toDraft(start.data));
        }
        setReady(true);
      });
    }
    return () => {
      cancelled = true;
    };
  }, [client, id, errors]);

  const content = JSON.stringify(data);
  useEffect(() => {
    if (!ready) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      client.scoreResume(JSON.parse(content), meta.language).then(
        (found) => !cancelled && setScore(found),
        () => {}, // the note is a help: a refused one (too many) keeps the last shown
      );
    }, scoreDelay);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [client, ready, content, meta.language, scoreDelay, contactsAt]);

  useEffect(() => {
    if (!unsaved) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);

  /** The identifier of the saved CV, or null when it could not be saved. */
  async function save(): Promise<string | null> {
    setProblem(null);
    if (!meta.name.trim()) {
      setProblem(dict.required);
      return null;
    }
    setBusy(true);
    try {
      if (id && version !== null) {
        const updated = await client.saveResume(id, { ...meta, name: meta.name.trim(), data, version });
        setVersion(updated.version);
        setKept(snapshot);
        toast(dict.saved);
        return id;
      }
      const created = await client.createResume({ ...meta, name: meta.name.trim(), data });
      sessionStorage.removeItem(DRAFT_KEY);
      setKept(snapshot);
      toast(dict.saved);
      router.replace(`/${lang}/resumes/${created.id}`);
      return created.id;
    } catch (error) {
      setProblem(describeError(error, errors));
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function download(kind: "pdf" | "docx") {
    const target = id && !unsaved ? id : await save();
    if (!target) return;
    try {
      const named = slug(meta.name) || "gethired";
      saveFile(await client.resumeFile(target, kind), `${/^cv(-|$)/.test(named) ? named : `cv-${named}`}.${kind}`);
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  async function keepContacts() {
    if (!imported) return;
    setProblem(null);
    try {
      const current = await client.getProfile();
      const found = imported.contacts;
      await client.saveProfile({
        ...current,
        fullName: found.fullName || current.fullName,
        email: found.email || current.email,
        phone: found.phone || current.phone,
        links: found.links.length > 0 ? found.links : current.links,
      });
      toast(dict.contactsKept);
      const done = { ...imported, contacts: { fullName: "", email: "", phone: "", links: [] } };
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify(done)); // the draft stays until the CV is saved
      setImported(done);
      setContactsAt((n) => n + 1);
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  if (gone) {
    return (
      <section className="step page">
        <div className="card panel narrow">
          <p className="alert" role="alert">
            {gone}
          </p>
          <Link className="btn" style={{ marginTop: 16 }} href={`/${lang}/documents`}>
            {dict.back}
          </Link>
        </div>
      </section>
    );
  }
  if (!ready) {
    return (
      <section className="step page" aria-busy="true">
        <div className="card panel skeleton" style={{ minHeight: 420 }} />
      </section>
    );
  }

  const set = (patch: Partial<Draft>) => setDraft((current) => ({ ...current, ...patch }));
  const problems = new Map((score?.lines ?? []).filter((l) => l.problems.length > 0).map((l) => [l.text, l.problems]));
  const found = imported ? [imported.contacts.fullName, imported.contacts.email, imported.contacts.phone, ...imported.contacts.links].filter(Boolean) : [];

  return (
    <section className="step page wide">
      <BackLink href={`/${lang}/documents`}>{dict.back}</BackLink>
      {imported && imported.checks.length > 0 ? (
        <div className="card panel note-import">
          <h2>{dict.importChecks}</h2>
          <ul>
            {imported.checks.map((check) => (
              <li key={check.path}>
                <b>{dict.fields[check.path.split(".")[0] as keyof Texts["fields"]] ?? check.path}</b> : {check.words.join(", ")}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {imported && (imported.omitted ?? []).length > 0 ? (
        <div className="card panel note-import">
          <h2>{dict.importOmitted}</h2>
          <ul>
            {imported.omitted.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {found.length > 0 ? (
        <div className="card panel note-import">
          <p>
            {dict.contactsFound} : {found.join(" · ")}
          </p>
          <button className="btn small" type="button" onClick={() => void keepContacts()}>
            {dict.contactsKeep}
          </button>
        </div>
      ) : null}

      <div className="editor">
        <div className="editor-main">
        <form className="card panel" onSubmit={(event) => (event.preventDefault(), void save())} noValidate>
          <div className="formgrid">
            <Field label={dict.name} value={meta.name} max={120} onChange={(name) => setMeta({ ...meta, name })} />
            <label className="field">
              <span>{dict.language}</span>
              <select value={meta.language} onChange={(event) => setMeta({ ...meta, language: event.target.value as Locale })}>
                <option value="fr">Français</option>
                <option value="en">English</option>
              </select>
            </label>
            <label className="field">
              <span>{dict.country}</span>
              <select value={meta.country} onChange={(event) => setMeta({ ...meta, country: event.target.value as Country })}>
                {(["fr", "ca", "uk"] as const).map((country) => (
                  <option key={country} value={country}>
                    {dict.countries[country]}
                  </option>
                ))}
              </select>
            </label>
            <label className="field check">
              <input type="checkbox" checked={draft.first === "education"} onChange={(event) => set({ first: event.target.checked ? "education" : "experiences" })} />
              <span>{dict.educationFirst}</span>
            </label>
          </div>
          <div className="countrytips">
            <ul>
              {dict.tips[meta.country].items.map((tip) => (
                <li key={tip}>{tip}</li>
              ))}
            </ul>
            <a href={dict.tips[meta.country].url} target="_blank" rel="noopener noreferrer">
              {dict.tips[meta.country].source}
            </a>
          </div>

          <div className="formgrid">
            <Field label={dict.headline} value={draft.headline} max={200} onChange={(headline) => set({ headline })} />
            <Area label={dict.summary} value={draft.summary} max={1200} onChange={(summary) => set({ summary })} />
          </div>

          {(["experiences", "education", "projects"] as const).map((section) => (
            <Entries key={section} section={section} dict={dict} entries={draft[section]} problems={problems} onChange={(entries) => set({ [section]: entries })} />
          ))}

          <fieldset className="section">
            <legend>{dict.sections.skills}</legend>
            {draft.skills.map((group, index) => (
              <div className="formgrid" key={index}>
                <Field label={dict.skillGroup} value={group.name} max={60} onChange={(name) => set({ skills: draft.skills.map((g, i) => (i === index ? { ...g, name } : g)) })} />
                <Field label={dict.skillItems} value={group.items} max={1800} onChange={(items) => set({ skills: draft.skills.map((g, i) => (i === index ? { ...g, items } : g)) })} />
                <button className="linkbtn" type="button" onClick={() => set({ skills: draft.skills.filter((_, i) => i !== index) })}>
                  {dict.removeEntry}
                </button>
              </div>
            ))}
            <button className="btn ghost small" type="button" onClick={() => set({ skills: [...draft.skills, { name: "", items: "" }] })}>
              {dict.add.skills}
            </button>
          </fieldset>

          <fieldset className="section">
            <legend>{dict.sections.languages}</legend>
            {draft.languages.map((item, index) => (
              <div className="formgrid" key={index}>
                <Field label={dict.languageName} value={item.name} max={60} onChange={(name) => set({ languages: draft.languages.map((l, i) => (i === index ? { ...l, name } : l)) })} />
                <Field label={dict.level} value={item.level} max={40} placeholder="B2" onChange={(level) => set({ languages: draft.languages.map((l, i) => (i === index ? { ...l, level } : l)) })} />
                <button className="linkbtn" type="button" onClick={() => set({ languages: draft.languages.filter((_, i) => i !== index) })}>
                  {dict.removeEntry}
                </button>
              </div>
            ))}
            <button className="btn ghost small" type="button" onClick={() => set({ languages: [...draft.languages, { name: "", level: "" }] })}>
              {dict.add.languages}
            </button>
          </fieldset>

          <div className="formgrid">
            <Area label={dict.sections.certifications} value={draft.certifications} max={3000} hint={dict.oneLineEach} onChange={(certifications) => set({ certifications })} />
            <Field label={dict.sections.interests} value={draft.interests} max={300} onChange={(interests) => set({ interests })} />
          </div>
        </form>
        {reasons ? (
          <AdaptPanel lang={lang} dict={dict.adapt} reasons={reasons} errors={errors} client={client as AdaptApi} name={meta.name}
            language={meta.language} country={meta.country} draft={draft} onDraft={setDraft} />
        ) : null}
        </div>

        <aside>
          <div className="card panel sticky">
            <div className="scoreline">
              <span>{dict.note}</span>
              <strong data-testid="score">{score ? score.score : "…"}</strong>
              <small>{dict.outOf}</small>
            </div>
            {problem ? (
              <p className="alert" role="alert">
                {problem}
              </p>
            ) : null}
            <div className="row">
              <button className="btn" type="button" disabled={busy} onClick={() => void save()}>
                {dict.save}
              </button>
              <button className="btn ghost" type="button" disabled={busy} onClick={() => void download("pdf")}>
                {dict.pdf}
              </button>
              <button className="btn ghost" type="button" disabled={busy} onClick={() => void download("docx")}>
                {dict.word}
              </button>
            </div>
            <p className="sub">{unsaved ? dict.unsaved : dict.allSaved}</p>
            {id ? (
              <div className="deleterow">
                <DeleteButton
                  label={dict.remove}
                  confirmLabel={dict.confirmRemove}
                  cancelLabel={dict.cancel}
                  onConfirm={() =>
                    client.deleteResume(id).then(
                      () => (toast(dict.deleted), router.push(`/${lang}/documents`)),
                      (error: unknown) => setProblem(describeError(error, errors)),
                    )
                  }
                />
              </div>
            ) : null}
            {score && score.advice.length > 0 ? (
              <details open>
                <summary>{format(dict.toFix, { n: score.advice.length })}</summary>
                <ul className="advicelist">
                  {score.advice.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </details>
            ) : null}
            <details>
              <summary>{dict.preview}</summary>
              <Preview dict={dict} score={score} />
            </details>
          </div>
        </aside>
      </div>
    </section>
  );
}
