import type { ResumeData, ResumeEntry } from "@/lib/api/client";

/** The form of a CV keeps what is typed as it is typed: lines and lists stay text until saved. */
export interface EntryDraft {
  title: string;
  organisation: string;
  city: string;
  start: string;
  end: string;
  lines: string; // one line per bullet
}

export interface Draft {
  headline: string;
  summary: string;
  experiences: EntryDraft[];
  education: EntryDraft[];
  projects: EntryDraft[];
  skills: { name: string; items: string }[]; // items separated by commas
  languages: { name: string; level: string }[];
  certifications: string; // one per line
  interests: string;
  first: "experiences" | "education";
}

export type FullData = Required<ResumeData>;

export const emptyEntry = (): EntryDraft => ({ title: "", organisation: "", city: "", start: "", end: "", lines: "" });

export const emptyDraft = (): Draft => ({
  headline: "", summary: "", experiences: [], education: [], projects: [], skills: [], languages: [],
  certifications: "", interests: "", first: "experiences",
});

const lines = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean);
const items = (text: string) => text.split(",").map((item) => item.trim()).filter(Boolean);

const entry = (draft: EntryDraft): Required<ResumeEntry> => ({
  title: draft.title.trim(), organisation: draft.organisation.trim(), city: draft.city.trim(),
  start: draft.start.trim(), end: draft.end.trim(), lines: lines(draft.lines),
});

const written = (value: Required<ResumeEntry>) => Object.values(value).some((part) => part.length > 0);

export function toData(draft: Draft): FullData {
  return {
    headline: draft.headline.trim(),
    summary: draft.summary.trim(),
    experiences: draft.experiences.map(entry).filter(written),
    education: draft.education.map(entry).filter(written),
    projects: draft.projects.map(entry).filter(written),
    skills: draft.skills.map((group) => ({ name: group.name.trim(), items: items(group.items) })).filter((group) => group.items.length > 0),
    languages: draft.languages.map((l) => ({ name: l.name.trim(), level: l.level.trim() })).filter((l) => l.name),
    certifications: lines(draft.certifications),
    interests: draft.interests.trim(),
    first: draft.first,
  };
}

const entryDraft = (value: Partial<ResumeEntry>): EntryDraft => ({
  title: value.title ?? "", organisation: value.organisation ?? "", city: value.city ?? "",
  start: value.start ?? "", end: value.end ?? "", lines: (value.lines ?? []).join("\n"),
});

export function toDraft(data: Partial<ResumeData>): Draft {
  return {
    headline: data.headline ?? "",
    summary: data.summary ?? "",
    experiences: (data.experiences ?? []).map(entryDraft),
    education: (data.education ?? []).map(entryDraft),
    projects: (data.projects ?? []).map(entryDraft),
    skills: (data.skills ?? []).map((group) => ({ name: group.name ?? "", items: (group.items ?? []).join(", ") })),
    languages: (data.languages ?? []).map((l) => ({ name: l.name ?? "", level: l.level ?? "" })),
    certifications: (data.certifications ?? []).join("\n"),
    interests: data.interests ?? "",
    first: data.first ?? "experiences",
  };
}
