"use client";

import { useEffect, useState, type FormEvent } from "react";

import { useToast } from "@/components/Toasts";
import { api } from "@/lib/api/browser";
import type { Profile } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import type { Dictionary } from "@/lib/i18n/dictionaries";

/** The contact details: added to documents after the language model has written them, never sent to it. */
export function ProfileForm({ dict, errors }: { dict: Dictionary["account"]; errors: Dictionary["errors"] }) {
  const toast = useToast();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [links, setLinks] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.getProfile().then(
      (found) => {
        if (cancelled) return;
        setProfile(found);
        setLinks(found.links.join("\n"));
      },
      (error: unknown) => !cancelled && setProblem(describeError(error, errors)),
    );
    return () => {
      cancelled = true;
    };
  }, [errors]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!profile) return;
    setBusy(true);
    setProblem(null);
    try {
      const saved = await api.saveProfile({ ...profile, links: links.split("\n").map((line) => line.trim()).filter(Boolean) });
      setProfile(saved);
      setLinks(saved.links.join("\n"));
      toast(dict.profileSaved);
    } catch (error) {
      setProblem(describeError(error, errors));
    } finally {
      setBusy(false);
    }
  }

  const field = (key: "fullName" | "email" | "phone" | "city", label: string, type = "text", max = 200, complete = "off") => (
    <label className="field">
      <span>{label}</span>
      <input
        type={type}
        value={profile?.[key] ?? ""}
        onChange={(event) => profile && setProfile({ ...profile, [key]: event.target.value })}
        maxLength={max}
        autoComplete={complete}
      />
    </label>
  );

  return (
    <form className="card panel" onSubmit={save} data-spot>
      <h2>{dict.profileTitle}</h2>
      <p className="sub">{dict.profileText}</p>
      <fieldset className="formgrid" disabled={!profile}>
        {field("fullName", dict.fullName, "text", 200, "name")}
        {field("email", dict.profileEmail, "email", 254, "email")}
        {field("phone", dict.phone, "tel", 40, "tel")}
        {field("city", dict.city, "text", 120, "address-level2")}
        <label className="field wide">
          <span>{dict.links}</span>
          <textarea rows={3} value={links} onChange={(event) => setLinks(event.target.value)} />
        </label>
      </fieldset>
      {problem ? (
        <p className="alert" role="alert">
          {problem}
        </p>
      ) : null}
      <button className="btn" type="submit" disabled={busy || !profile}>
        {dict.profileSave}
      </button>
    </form>
  );
}
