"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { BackLink } from "@/components/BackLink";
import { DeleteButton } from "@/components/DeleteButton";
import { useToast } from "@/components/Toasts";
import { api as browserApi } from "@/lib/api/browser";
import type { Api, Letter, LetterTone, Profile } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { saveFile, slug } from "@/lib/download";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";

export type LetterApi = Pick<Api, "createLetter" | "getLetter" | "updateLetter" | "deleteLetter" | "letterFile" | "getProfile">;

type Texts = Dictionary["letters"];

export function LetterNew({ lang, cvId, offerId, dict, errors, client = browserApi }: {
  lang: Locale;
  cvId: string;
  offerId: string;
  dict: Texts;
  errors: Dictionary["errors"];
  client?: LetterApi;
}) {
  const router = useRouter();
  const [company, setCompany] = useState("");
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState<Locale>(lang);
  const [tone, setTone] = useState<LetterTone>("formal");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function write(event: FormEvent) {
    event.preventDefault();
    if (!company.trim() || !title.trim()) return setProblem(dict.required);
    setBusy(true);
    setProblem(null);
    try {
      const letter = await client.createLetter({ cvId, offerId, company: company.trim(), title: title.trim(), language, tone });
      router.push(`/${lang}/letters/${letter.id}`);
    } catch (error) {
      setProblem(describeError(error, errors));
      setBusy(false);
    }
  }

  return (
    <section className="step page">
      <form className="card panel narrow" onSubmit={write} noValidate aria-busy={busy}>
        <BackLink href={`/${lang}/documents`}>{dict.back}</BackLink>
        <h1>{dict.newTitle}</h1>
        <p className="sub">{dict.intro}</p>
        <div className="formgrid">
          <label className="field">
            <span>{dict.company}</span>
            <input value={company} onChange={(event) => setCompany(event.target.value)} maxLength={200} required />
          </label>
          <label className="field">
            <span>{dict.position}</span>
            <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={200} required />
          </label>
          <label className="field">
            <span>{dict.language}</span>
            <select value={language} onChange={(event) => setLanguage(event.target.value as Locale)}>
              <option value="fr">Français</option>
              <option value="en">English</option>
            </select>
          </label>
          <label className="field">
            <span>{dict.tone}</span>
            <select value={tone} onChange={(event) => setTone(event.target.value as LetterTone)}>
              <option value="formal">{dict.tones.formal}</option>
              <option value="warm">{dict.tones.warm}</option>
            </select>
          </label>
        </div>
        {problem ? (
          <p className="alert" role="alert">
            {problem}
          </p>
        ) : null}
        <button className="btn" type="submit" disabled={busy}>
          {busy ? dict.writing : dict.write}
        </button>
        {busy ? <div className="skeleton" style={{ height: 90, marginTop: 16, borderRadius: 14 }} /> : null}
      </form>
    </section>
  );
}

type Loaded = { kind: "loading" } | { kind: "ready"; letter: Letter } | { kind: "gone"; message: string };

export function LetterView({ lang, id, dict, errors, client = browserApi }: {
  lang: Locale;
  id: string;
  dict: Texts;
  errors: Dictionary["errors"];
  client?: LetterApi;
}) {
  const router = useRouter();
  const toast = useToast();
  const [loaded, setLoaded] = useState<Loaded>({ kind: "loading" });
  const [body, setBody] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    client.getLetter(id).then(
      (letter) => {
        if (cancelled) return;
        setBody(letter.body);
        setLoaded({ kind: "ready", letter });
      },
      (error: unknown) => !cancelled && setLoaded({ kind: "gone", message: describeError(error, errors) }),
    );
    client.getProfile().then(
      (found) => !cancelled && setProfile(found),
      () => {}, // the preview of the contact details is a help, not the letter
    );
    return () => {
      cancelled = true;
    };
  }, [client, id, errors]);

  if (loaded.kind === "loading") {
    return (
      <section className="step page" aria-busy="true">
        <div className="card panel skeleton narrow" style={{ minHeight: 360 }} />
      </section>
    );
  }
  if (loaded.kind === "gone") {
    return (
      <section className="step page">
        <div className="card panel narrow">
          <p className="alert" role="alert">
            {loaded.message}
          </p>
          <Link className="btn" style={{ marginTop: 16 }} href={`/${lang}/documents`}>
            {dict.back}
          </Link>
        </div>
      </section>
    );
  }

  const { letter } = loaded;
  // A warning stays only while its sentence is still in the text.
  const checks = letter.checks.filter((check) => body.includes(check.sentence));
  const contacts = profile ? [profile.fullName, profile.city, profile.email, profile.phone, ...profile.links].filter(Boolean) : [];

  async function attempt(work: () => Promise<void>) {
    setProblem(null);
    try {
      await work();
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  async function keep(): Promise<void> {
    if (body === letter.body) return;
    const updated = await client.updateLetter(id, { body });
    setLoaded({ kind: "ready", letter: updated });
    setBody(updated.body);
  }

  const download = (kind: "pdf" | "docx") =>
    attempt(async () => {
      await keep(); // what is downloaded is what is on screen
      saveFile(await client.letterFile(id, kind), `${dict.fileName}-${slug(letter.company) || "gethired"}.${kind}`);
    });

  return (
    <section className="step page">
      <div className="detail">
        <div className="card panel">
          <BackLink href={`/${lang}/documents`}>{dict.back}</BackLink>
          <h1>{letter.company}</h1>
          <p className="sub">{letter.title}</p>
          <label className="field">
            <span>{dict.body}</span>
            <textarea className="lettertext" lang={letter.language} value={body} onChange={(event) => setBody(event.target.value)} rows={18} maxLength={6000} />
          </label>
          {problem ? (
            <p className="alert" role="alert">
              {problem}
            </p>
          ) : null}
          <div className="row">
            <button className="btn" type="button" onClick={() => void download("pdf")}>
              {dict.pdf}
            </button>
            <button className="btn ghost" type="button" onClick={() => void download("docx")}>
              {dict.word}
            </button>
            <button className="btn ghost" type="button" disabled={body === letter.body || !body.trim()} onClick={() => void attempt(async () => (await keep(), toast(dict.saved)))}>
              {dict.save}
            </button>
            <button className="linkbtn" type="button" onClick={() => void attempt(async () => (await navigator.clipboard.writeText(body), toast(dict.copied)))}>
              {dict.copy}
            </button>
          </div>
        </div>

        <aside>
          <div className="card panel">
            <h2>{dict.checkTitle}</h2>
            {checks.length === 0 ? (
              <p className="checknote good">{dict.checkNone}</p>
            ) : (
              <ul className="checklist">
                {checks.map((check) => (
                  <li key={check.sentence}>
                    <q>{check.sentence}</q>
                    {check.reasons.map((reason) => (
                      <span key={`${reason.kind}${reason.found}`}>{format(dict.reasons[reason.kind], { found: reason.found })}</span>
                    ))}
                  </li>
                ))}
              </ul>
            )}
            {letter.removed > 0 ? <p className="sub">{format(dict.removed, { n: letter.removed })}</p> : null}
            <p className="sub">{dict.reread}</p>
          </div>

          <div className="card panel">
            <h2>{dict.contactsTitle}</h2>
            <p className="sub">{contacts.length > 0 ? contacts.join(" · ") : dict.contactsNone}</p>
            <Link className="linkbtn" href={`/${lang}/account`}>
              {dict.contactsEdit}
            </Link>
          </div>

          <div className="card panel">
            <DeleteButton
              label={dict.remove}
              confirmLabel={dict.confirmRemove}
              cancelLabel={dict.cancel}
              onConfirm={() =>
                attempt(async () => {
                  await client.deleteLetter(id);
                  toast(dict.deleted);
                  router.push(`/${lang}/documents`);
                })
              }
            />
          </div>
        </aside>
      </div>
    </section>
  );
}
