"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { useToast } from "@/components/Toasts";
import { api } from "@/lib/api/browser";
import type { Me } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { authClient } from "@/lib/auth/client";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";
import { forgetWork } from "@/lib/storage";

import { ProfileForm } from "./ProfileForm";

/** The account: who is signed in, what is kept and until when, and the two ways out: erase the analyses
 * (the account stays), or delete the account (the analyses first, then the account itself). */
export function AccountView({ lang, dict, auth, errors }: { lang: Locale; dict: Dictionary["account"]; auth: Dictionary["auth"]; errors: Dictionary["errors"] }) {
  const router = useRouter();
  const toast = useToast();
  const session = authClient.useSession();
  const user = session.data?.user;
  const signedIn = Boolean(user && !user.isAnonymous);
  const [me, setMe] = useState<Me | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    api.getMe().then(
      (value) => !cancelled && setMe(value),
      (error: unknown) => !cancelled && setProblem(describeError(error, errors)),
    );
    return () => {
      cancelled = true;
    };
  }, [user, errors]);

  if (session.isPending) {
    return (
      <section className="step page" aria-busy="true">
        <div className="card panel skeleton" style={{ minHeight: 240, maxWidth: 720, margin: "0 auto" }} />
      </section>
    );
  }
  if (!signedIn) {
    return (
      <section className="step page">
        <div className="card panel" style={{ maxWidth: 560, margin: "0 auto" }}>
          <h1 style={{ fontSize: "2.6rem" }}>{dict.title}</h1>
          <p className="sub">{dict.signInFirst}</p>
          <div className="row">
            <Link className="btn" href={`/${lang}/signin?next=${encodeURIComponent(`/${lang}/account`)}`}>
              {auth.signInTitle}
            </Link>
            <Link className="btn ghost" href={`/${lang}/signup?next=${encodeURIComponent(`/${lang}/account`)}`}>
              {auth.noAccount}
            </Link>
          </div>
        </div>
      </section>
    );
  }

  const counts = me?.data;
  const total = counts ? counts.cvs + counts.offers + counts.matches : 0;
  const until = me?.expiresAt ? new Intl.DateTimeFormat(lang, { dateStyle: "long", timeStyle: "short" }).format(new Date(me.expiresAt)) : null;

  async function download() {
    setProblem(null);
    try {
      const blob = await api.exportData();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = "gethired-data.json";
      link.click();
      URL.revokeObjectURL(link.href);
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  async function signOut() {
    await authClient.signOut();
    forgetWork();
    router.push(`/${lang}`);
    router.refresh();
  }

  async function erase() {
    setProblem(null);
    try {
      await api.eraseMyData();
      forgetWork();
      setMe(await api.getMe());
      toast(dict.erased);
    } catch (error) {
      setProblem(describeError(error, errors));
    }
  }

  async function remove(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      await api.eraseEverything(); // first all that is kept, then the account: nothing is left behind
      const { error } = await authClient.deleteUser({ password });
      if (error) throw new Error("refused");
      forgetWork();
      toast(dict.deleted);
      router.push(`/${lang}`);
      router.refresh();
    } catch (error) {
      setProblem(error instanceof Error && error.message === "refused" ? auth.errors.INVALID_EMAIL_OR_PASSWORD : describeError(error, errors));
      setBusy(false);
    }
  }

  return (
    <section className="step page">
      <div style={{ maxWidth: 760, margin: "0 auto", display: "grid", gap: 24 }}>
        <div className="card panel" data-spot>
          <h1 style={{ fontSize: "2.8rem" }}>{dict.title}</h1>
          <div className="identity">
            <span className="avatar" aria-hidden="true">
              {(user?.email ?? "?").charAt(0).toUpperCase()}
            </span>
            <p>
              <span>{dict.signedInAs}</span>
              <strong>{user?.email}</strong>
            </p>
            <button className="btn ghost" type="button" onClick={signOut}>
              {dict.signOut}
            </button>
          </div>
        </div>

        <ProfileForm dict={dict} errors={errors} />

        <div className="card panel" data-spot>
          <h2>{dict.keptTitle}</h2>
          {counts ? (
            <p className="sub" aria-live="polite">
              {total === 0 ? dict.keptNone : format(dict.keptCounts, { cvs: counts.cvs, offers: counts.offers, matches: counts.matches })}
              {until && total > 0 ? ` ${format(dict.keptUntil, { date: until })}` : ""}
              <br />
              {format(dict.keptApplications, { applications: me!.durable.applications, resumes: me!.durable.resumes, letters: me!.durable.letters })}
            </p>
          ) : (
            <p className="sub">…</p>
          )}
          {problem ? (
            <p className="alert" role="alert">
              {problem}
            </p>
          ) : null}
        </div>

        <div className="card panel" data-spot>
          <h2>{dict.exportTitle}</h2>
          <p className="sub">{dict.exportText}</p>
          <button className="btn ghost" type="button" onClick={() => void download()}>
            {dict.exportButton}
          </button>
        </div>

        <div className="card panel" data-spot>
          <h2>{dict.eraseTitle}</h2>
          <p className="sub">{dict.eraseText}</p>
          <button className="btn ghost" type="button" onClick={erase} disabled={total === 0}>
            {dict.eraseButton}
          </button>
        </div>

        <div className="card panel" data-spot>
          <h2>{dict.deleteTitle}</h2>
          <p className="sub">{dict.deleteText}</p>
          {confirming ? (
            <form onSubmit={remove} className="dlg" style={{ padding: 0 }}>
              <div className="field">
                <label htmlFor="delete-password">{dict.deletePassword}</label>
                <input id="delete-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required />
              </div>
              <div className="row">
                <button className="btn" type="submit" disabled={busy} style={{ background: "var(--pen)", color: "#fff" }}>
                  {dict.deleteConfirm}
                </button>
                <button className="btn ghost" type="button" onClick={() => setConfirming(false)}>
                  {dict.cancel}
                </button>
              </div>
            </form>
          ) : (
            <button className="btn ghost" type="button" onClick={() => setConfirming(true)}>
              {dict.deleteButton}
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
