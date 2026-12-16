"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";

import { authClient } from "@/lib/auth/client";
import { safeNext } from "@/lib/auth/next";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";

type Texts = Dictionary["auth"];

/** What to tell the person about a refusal of the sign-in service, from its code (never from its message). */
function whyRefused(error: { code?: string; status?: number } | null | undefined, texts: Texts): string {
  const table = texts.errors as Record<string, string>;
  if (error?.status === 429) return table.TOO_MANY_REQUESTS!;
  return (error?.code && table[error.code]) || table.generic!;
}

function Field({ id, label, hint, children }: { id: string; label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {hint ? <p className="hint">{hint}</p> : null}
    </div>
  );
}

function PasswordField({ id, texts, value, onChange, autoComplete, withHint }: {
  id: string;
  texts: Texts;
  value: string;
  onChange: (value: string) => void;
  autoComplete: string;
  withHint?: boolean;
}) {
  const [shown, setShown] = useState(false);
  return (
    <Field id={id} label={texts.password} hint={withHint ? texts.passwordHint : undefined}>
      <div className="pwwrap">
        <input
          id={id}
          type={shown ? "text" : "password"}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          autoComplete={autoComplete}
          minLength={10}
          maxLength={128}
          required
        />
        <button type="button" onClick={() => setShown(!shown)} aria-label={shown ? texts.hidePassword : texts.showPassword} aria-pressed={shown}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
            <circle cx="12" cy="12" r="3" />
            {shown ? null : <path d="M4 4l16 16" />}
          </svg>
        </button>
      </div>
    </Field>
  );
}

const Alert = ({ children }: { children: ReactNode }) => (
  <p className="alert" role="alert">
    {children}
  </p>
);

interface Common {
  lang: Locale;
  texts: Texts;
  next?: string | null;
}

/** Create an account. The address is then verified: the person is told to look in their inbox, with a button to
 * ask again after thirty seconds. A guest who signs up keeps what they sent: it passes to the account. */
export function SignUpForm({ lang, texts, next }: Common) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const target = safeNext(next, lang);
  const callbackURL = `/${lang}/verified?next=${encodeURIComponent(target)}`;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    const { error } = await authClient.signUp.email({ email: email.trim(), password, name: email.trim().split("@")[0] || "GetHired", callbackURL });
    setBusy(false);
    if (error) return setProblem(whyRefused(error, texts));
    setSentTo(email.trim());
  }

  if (sentTo) return <VerifySent email={sentTo} lang={lang} texts={texts} callbackURL={callbackURL} />;
  return (
    <div className="card authpage">
      <form className="dlg" onSubmit={submit} noValidate={false}>
        <h1 style={{ fontSize: "2.6rem" }}>{texts.signUpTitle}</h1>
        <p className="hint">{texts.signUpLead}</p>
        <div className="keep">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 12.5l5 5L20 6.5" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span>{texts.keep}</span>
        </div>
        <Field id="email" label={texts.email}>
          <input id="email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" required maxLength={254} />
        </Field>
        <PasswordField id="password" texts={texts} value={password} onChange={setPassword} autoComplete="new-password" withHint />
        {problem ? <Alert>{problem}</Alert> : null}
        <button className="btn" type="submit" disabled={busy}>
          {busy ? texts.working : texts.signUpSubmit}
        </button>
        <Link className="linkbtn" href={`/${lang}/signin${next ? `?next=${encodeURIComponent(target)}` : ""}`}>
          {texts.haveAccount}
        </Link>
      </form>
    </div>
  );
}

export function VerifySent({ email, lang, texts, callbackURL }: { email: string; lang: Locale; texts: Texts; callbackURL: string }) {
  const [seconds, setSeconds] = useState(30);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    if (seconds <= 0) return;
    const timer = setTimeout(() => setSeconds((value) => value - 1), 1000);
    return () => clearTimeout(timer);
  }, [seconds]);

  async function again() {
    setNote(null);
    const { error } = await authClient.sendVerificationEmail({ email, callbackURL });
    setNote(error ? whyRefused(error, texts) : texts.resent);
    if (!error) setSeconds(30);
  }

  return (
    <div className="card authpage">
      <div className="dlg" style={{ textAlign: "center", justifyItems: "center" }}>
        <svg className="envelope" viewBox="0 0 96 96" fill="none" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="10" y="22" width="76" height="54" rx="9" />
          <path d="M12 28l36 28 36-28" />
        </svg>
        <h1 style={{ fontSize: "2.4rem" }} lang={lang}>
          {texts.verifyTitle}
        </h1>
        <p>{format(texts.verifyLead, { email })}</p>
        <p className="hint">{texts.verifyHint}</p>
        <button className="btn ghost" type="button" onClick={again} disabled={seconds > 0}>
          {seconds > 0 ? format(texts.resendIn, { seconds }) : texts.resend}
        </button>
        {note ? (
          <p role="status" className="hint">
            {note}
          </p>
        ) : null}
      </div>
    </div>
  );
}

export function SignInForm({ lang, texts, next }: Common) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const target = safeNext(next, lang);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    const { error } = await authClient.signIn.email({ email: email.trim(), password, callbackURL: target });
    if (error) {
      setBusy(false);
      return setProblem(whyRefused(error, texts));
    }
    router.push(target);
    router.refresh();
  }

  return (
    <div className="card authpage">
      <form className="dlg" onSubmit={submit}>
        <h1 style={{ fontSize: "2.6rem" }}>{texts.signInTitle}</h1>
        <p className="hint">{texts.signInLead}</p>
        <Field id="email" label={texts.email}>
          <input id="email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" required maxLength={254} />
        </Field>
        <PasswordField id="password" texts={texts} value={password} onChange={setPassword} autoComplete="current-password" />
        {problem ? <Alert>{problem}</Alert> : null}
        <button className="btn" type="submit" disabled={busy}>
          {busy ? texts.working : texts.signInSubmit}
        </button>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <Link className="linkbtn" href={`/${lang}/forgot-password`}>
            {texts.forgot}
          </Link>
          <Link className="linkbtn" href={`/${lang}/signup${next ? `?next=${encodeURIComponent(target)}` : ""}`}>
            {texts.noAccount}
          </Link>
        </div>
      </form>
    </div>
  );
}

export function ForgotForm({ lang, texts }: Common) {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    const { error } = await authClient.requestPasswordReset({ email: email.trim(), redirectTo: `/${lang}/reset-password` });
    setBusy(false);
    if (error) return setProblem(whyRefused(error, texts));
    setSent(true); // the same answer whether the address has an account or not
  }

  return (
    <div className="card authpage">
      <form className="dlg" onSubmit={submit}>
        <h1 style={{ fontSize: "2.4rem" }}>{texts.forgotTitle}</h1>
        <p className="hint">{texts.forgotLead}</p>
        {sent ? (
          <p className="ok" role="status">
            {texts.forgotSent}
          </p>
        ) : (
          <>
            <Field id="email" label={texts.email}>
              <input id="email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" required maxLength={254} />
            </Field>
            {problem ? <Alert>{problem}</Alert> : null}
            <button className="btn" type="submit" disabled={busy}>
              {busy ? texts.working : texts.forgotSubmit}
            </button>
          </>
        )}
        <Link className="linkbtn" href={`/${lang}/signin`}>
          {texts.signInTitle}
        </Link>
      </form>
    </div>
  );
}

export function ResetForm({ lang, texts, token, failed }: Common & { token: string | null; failed: boolean }) {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [problem, setProblem] = useState<string | null>(failed || !token ? texts.resetInvalid : null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!token) return;
    setBusy(true);
    setProblem(null);
    const { error } = await authClient.resetPassword({ newPassword: password, token });
    setBusy(false);
    if (error) return setProblem(whyRefused(error, texts));
    setDone(true);
    setTimeout(() => router.push(`/${lang}/signin`), 1800);
  }

  return (
    <div className="card authpage">
      <form className="dlg" onSubmit={submit}>
        <h1 style={{ fontSize: "2.4rem" }}>{texts.resetTitle}</h1>
        <p className="hint">{texts.resetLead}</p>
        {done ? (
          <p className="ok" role="status">
            {texts.resetDone}
          </p>
        ) : (
          <>
            {token && !failed ? <PasswordField id="password" texts={texts} value={password} onChange={setPassword} autoComplete="new-password" withHint /> : null}
            {problem ? <Alert>{problem}</Alert> : null}
            {token && !failed ? (
              <button className="btn" type="submit" disabled={busy}>
                {busy ? texts.working : texts.resetSubmit}
              </button>
            ) : (
              <Link className="btn" href={`/${lang}/forgot-password`}>
                {texts.forgotSubmit}
              </Link>
            )}
          </>
        )}
      </form>
    </div>
  );
}

/** Where the link of the e-mail lands: confirmed (and signed in), then on to the page the person came from. */
export function Verified({ lang, texts, next, failed }: Common & { failed: boolean }) {
  const router = useRouter();
  const target = safeNext(next, lang);
  useEffect(() => {
    if (failed) return;
    const timer = setTimeout(() => {
      router.replace(target);
      router.refresh();
    }, 1400);
    return () => clearTimeout(timer);
  }, [failed, router, target]);

  return (
    <div className="card authpage">
      <div className="dlg">
        {failed ? (
          <>
            <Alert>{texts.verifiedInvalid}</Alert>
            <Link className="btn" href={`/${lang}/signin`}>
              {texts.signInTitle}
            </Link>
          </>
        ) : (
          <p className="ok" role="status">
            {texts.verified}
          </p>
        )}
      </div>
    </div>
  );
}
