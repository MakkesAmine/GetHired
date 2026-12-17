"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { BackLink } from "@/components/BackLink";
import { DeleteButton } from "@/components/DeleteButton";
import { useToast } from "@/components/Toasts";
import { api as browserApi } from "@/lib/api/browser";
import type { Api, Application, ApplicationStatus } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { changedFields, STATUSES, type ApplicationFields } from "@/lib/applications";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";

export type DetailApi = Pick<Api, "createApplication" | "getApplication" | "updateApplication" | "deleteApplication">;

type Texts = Dictionary["applications"];

const EMPTY: ApplicationFields = {
  company: "", title: "", location: "", url: "", status: "to_apply", appliedOn: "", nextAction: "", nextActionOn: "",
  notes: "", offerText: "",
};

const fieldsOf = (application: Application): ApplicationFields => ({
  company: application.company,
  title: application.title,
  location: application.location,
  url: application.url,
  status: application.status,
  appliedOn: application.appliedOn ?? "",
  nextAction: application.nextAction,
  nextActionOn: application.nextActionOn ?? "",
  notes: application.notes,
  offerText: application.offerText,
});

const trimmed = (fields: ApplicationFields): ApplicationFields => ({
  ...fields,
  company: fields.company.trim(),
  title: fields.title.trim(),
  location: fields.location.trim(),
  url: fields.url.trim(),
  nextAction: fields.nextAction.trim(),
});

interface FieldsProps {
  dict: Texts;
  value: ApplicationFields;
  onChange: (value: ApplicationFields) => void;
}

function Fields({ dict, value, onChange }: FieldsProps) {
  const set = (key: keyof ApplicationFields) => (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    onChange({ ...value, [key]: event.target.value });
  return (
    <div className="formgrid">
      <label className="field">
        <span>{dict.company}</span>
        <input value={value.company} onChange={set("company")} maxLength={200} required />
      </label>
      <label className="field">
        <span>{dict.position}</span>
        <input value={value.title} onChange={set("title")} maxLength={200} required />
      </label>
      <label className="field">
        <span>{dict.location}</span>
        <input value={value.location} onChange={set("location")} maxLength={200} />
      </label>
      <label className="field">
        <span>{dict.url}</span>
        <input type="url" value={value.url} onChange={set("url")} maxLength={2000} placeholder="https://" />
      </label>
      <label className="field">
        <span>{dict.status}</span>
        <select value={value.status} onChange={set("status")}>
          {STATUSES.map((status) => (
            <option key={status} value={status}>
              {dict.statuses[status]}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span>{dict.appliedOn}</span>
        <input type="date" value={value.appliedOn} onChange={set("appliedOn")} />
      </label>
      <label className="field">
        <span>{dict.nextAction}</span>
        <input value={value.nextAction} onChange={set("nextAction")} maxLength={200} />
      </label>
      <label className="field">
        <span>{dict.nextActionOn}</span>
        <input type="date" value={value.nextActionOn} onChange={set("nextActionOn")} />
      </label>
      <label className="field wide">
        <span>{dict.notes}</span>
        <textarea value={value.notes} onChange={set("notes")} maxLength={5000} rows={4} />
      </label>
      <details className="wide" open={Boolean(value.offerText)}>
        <summary>{dict.offerText}</summary>
        <textarea aria-label={dict.offerText} value={value.offerText} onChange={set("offerText")} maxLength={20000} rows={8} />
      </details>
    </div>
  );
}

const Alert = ({ children }: { children: React.ReactNode }) => (
  <p className="alert" role="alert">
    {children}
  </p>
);

export function ApplicationNew({ lang, dict, errors, matchId, client = browserApi }: {
  lang: Locale;
  dict: Texts;
  errors: Dictionary["errors"];
  matchId?: string;
  client?: DetailApi;
}) {
  const router = useRouter();
  const [fields, setFields] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function create(event: FormEvent) {
    event.preventDefault();
    const sent = trimmed(fields);
    if (!sent.company || !sent.title) return setProblem(dict.required);
    setBusy(true);
    setProblem(null);
    const { appliedOn, nextActionOn, ...rest } = sent;
    try {
      const created = await client.createApplication({
        ...rest,
        ...(appliedOn ? { appliedOn } : {}),
        ...(nextActionOn ? { nextActionOn } : {}),
        ...(matchId ? { matchId } : {}),
      });
      router.push(`/${lang}/applications/${created.id}`);
    } catch (error) {
      setProblem(describeError(error, errors));
      setBusy(false);
    }
  }

  return (
    <section className="step page">
      <form className="card panel narrow" onSubmit={create} noValidate>
        <BackLink href={`/${lang}/applications`}>{dict.back}</BackLink>
        <h1>{dict.add}</h1>
        {matchId ? <p className="ok">{dict.fromMatch}</p> : null}
        <Fields dict={dict} value={fields} onChange={setFields} />
        {problem ? <Alert>{problem}</Alert> : null}
        <button className="btn" type="submit" disabled={busy}>
          {dict.create}
        </button>
      </form>
    </section>
  );
}

type Loaded = { kind: "loading" } | { kind: "ready"; application: Application } | { kind: "gone"; message: string };

export function ApplicationDetail({ lang, id, dict, errors, client = browserApi }: {
  lang: Locale;
  id: string;
  dict: Texts;
  errors: Dictionary["errors"];
  client?: DetailApi;
}) {
  const router = useRouter();
  const toast = useToast();
  const [loaded, setLoaded] = useState<Loaded>({ kind: "loading" });
  const [fields, setFields] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    client.getApplication(id).then(
      (application) => {
        if (cancelled) return;
        setFields(fieldsOf(application));
        setLoaded({ kind: "ready", application });
      },
      (error: unknown) => !cancelled && setLoaded({ kind: "gone", message: describeError(error, errors) }),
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
          <Alert>{loaded.message}</Alert>
          <Link className="btn" style={{ marginTop: 16 }} href={`/${lang}/applications`}>
            {dict.back}
          </Link>
        </div>
      </section>
    );
  }

  const { application } = loaded;

  async function save(event: FormEvent) {
    event.preventDefault();
    const next = trimmed(fields);
    if (!next.company || !next.title) return setProblem(dict.required);
    const changes = changedFields(fieldsOf(application), next);
    setProblem(null);
    if (Object.keys(changes).length === 0) return toast(dict.saved);
    setBusy(true);
    try {
      const updated = await client.updateApplication(id, changes);
      setLoaded({ kind: "ready", application: updated });
      setFields(fieldsOf(updated));
      toast(dict.saved);
    } catch (error) {
      setProblem(describeError(error, errors));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setProblem(null);
    try {
      await client.deleteApplication(id);
      toast(dict.removed);
      router.push(`/${lang}/applications`);
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  const moment = new Intl.DateTimeFormat(lang, { dateStyle: "medium", timeStyle: "short" });
  const name = (status: ApplicationStatus) => dict.statuses[status];

  return (
    <section className="step page">
      <div className="detail">
        <form className="card panel" onSubmit={save} noValidate>
          <BackLink href={`/${lang}/applications`}>{dict.back}</BackLink>
          <h1>{application.company}</h1>
          <p className="sub">{application.title}</p>
          <Fields dict={dict} value={fields} onChange={setFields} />
          {problem ? <Alert>{problem}</Alert> : null}
          <div className="row">
            <button className="btn" type="submit" disabled={busy}>
              {dict.save}
            </button>
            {application.url ? (
              <a className="btn ghost" href={application.url} target="_blank" rel="noopener noreferrer">
                {dict.openLink}
              </a>
            ) : null}
          </div>
        </form>

        <aside>
          {application.match ? (
            <div className="card panel">
              <p className="bigscore">{application.matchScore}</p>
              <Link className="btn ghost" href={`/${lang}/cv/${application.match.cvId}/match/${application.match.id}`}>
                {dict.seeMatch}
              </Link>
            </div>
          ) : application.matchScore !== null ? (
            <div className="card panel">
              <p className="sub">{format(dict.matchGone, { score: application.matchScore })}</p>
            </div>
          ) : null}

          <div className="card panel">
            <h2>{dict.history}</h2>
            <ol className="history">
              {application.events.map((event, index) => (
                <li key={index}>
                  <b>
                    {event.fromStatus
                      ? format(dict.moved, { from: name(event.fromStatus), to: name(event.toStatus) })
                      : format(dict.created, { status: name(event.toStatus) })}
                  </b>
                  <time dateTime={event.at}>{moment.format(new Date(event.at))}</time>
                </li>
              ))}
            </ol>
          </div>

          <div className="card panel">
            <DeleteButton label={dict.remove} confirmLabel={dict.confirmRemove} cancelLabel={dict.cancel} onConfirm={remove} />
          </div>
        </aside>
      </div>
    </section>
  );
}
