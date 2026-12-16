"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { api } from "@/lib/api/browser";
import { describeError } from "@/lib/api/errors";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";
import { rememberWork } from "@/lib/storage";

export const OFFER_MIN = 50;
export const OFFER_MAX = 20_000;

/** Paste the text of an offer: it is analysed, then compared with the CV, and the person lands on the match. */
export function OfferForm({ lang, cvId, dict, errors }: { lang: Locale; cvId: string; dict: Dictionary["offer"]; errors: Dictionary["errors"] }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const length = text.trim().length;
  const tooShort = length > 0 && length < OFFER_MIN;
  const tooLong = text.length > OFFER_MAX;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (length < OFFER_MIN || tooLong) return;
    setBusy(true);
    setProblem(null);
    try {
      const offer = await api.createOffer(text.trim());
      const match = await api.createMatch(cvId, offer.id, lang);
      rememberWork({ offerId: offer.id, matchId: match.id });
      router.push(`/${lang}/cv/${cvId}/match/${match.id}`);
    } catch (error) {
      setProblem(describeError(error, errors));
      setBusy(false);
    }
  }

  return (
    <section className="step page">
      <form className="card panel" data-spot onSubmit={submit} style={{ maxWidth: 860, margin: "0 auto" }}>
        <h1 style={{ fontSize: "clamp(2.2rem,5vw,3.2rem)", marginBottom: 6 }}>{dict.title}</h1>
        <p className="sub">{format(dict.hint, { min: OFFER_MIN, max: OFFER_MAX.toLocaleString(lang) })}</p>
        <label className="sr" htmlFor="offer">
          {dict.label}
        </label>
        <textarea id="offer" value={text} onChange={(event) => setText(event.target.value)} placeholder={dict.placeholder} aria-describedby="offer-count" maxLength={OFFER_MAX + 1000} />
        <div className="count" id="offer-count">
          <span>{format(dict.count, { n: text.length.toLocaleString(lang) })}</span>
          <span>{text.length > 0 && tooShort ? format(dict.tooShort, { min: OFFER_MIN }) : tooLong ? format(dict.tooLong, { max: OFFER_MAX.toLocaleString(lang) }) : `/ ${OFFER_MAX.toLocaleString(lang)}`}</span>
        </div>
        {problem ? (
          <p className="alert" role="alert">
            {problem}
          </p>
        ) : null}
        <button className="btn" type="submit" disabled={busy || length < OFFER_MIN || tooLong}>
          {busy ? dict.working : dict.submit}
        </button>
      </form>
    </section>
  );
}
