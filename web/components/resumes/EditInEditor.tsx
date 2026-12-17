"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api } from "@/lib/api/browser";
import { describeError } from "@/lib/api/errors";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";

import { DRAFT_KEY } from "./ResumeEditor";

/** From the result of an analysed CV to the editor: the model fills the fields, the person reads them over. */
export function EditInEditor({ lang, cvId, dict, errors }: { lang: Locale; cvId: string; dict: Dictionary["resumes"]; errors: Dictionary["errors"] }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function open() {
    setBusy(true);
    setProblem(null);
    try {
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify(await api.resumeFromCv(cvId)));
      router.push(`/${lang}/resumes/new`);
    } catch (error) {
      setProblem(describeError(error, errors));
      setBusy(false);
    }
  }

  return (
    <>
      <button className="btn ghost" type="button" disabled={busy} onClick={() => void open()}>
        {busy ? dict.reading : dict.editFromCv}
      </button>
      {problem ? (
        <p className="alert" role="alert">
          {problem}
        </p>
      ) : null}
    </>
  );
}
