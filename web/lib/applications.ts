import type { ApplicationStatus } from "@/lib/api/client";

/** The order of an application's life: the columns of the board, and the choices of a status. */
export const STATUSES: ApplicationStatus[] = ["to_apply", "sent", "followed_up", "interview", "offer", "rejected", "abandoned"];
const CLOSED = new Set<ApplicationStatus>(["rejected", "abandoned"]);

/** What a form holds: dates as `yyyy-mm-dd`, or empty. */
export interface ApplicationFields {
  company: string;
  title: string;
  location: string;
  url: string;
  status: ApplicationStatus;
  appliedOn: string;
  nextAction: string;
  nextActionOn: string;
  notes: string;
  offerText: string;
}

const DATES = new Set<keyof ApplicationFields>(["appliedOn", "nextActionOn"]);

/** The day where the person is (`toISOString` would give the day in UTC). */
export function todayIso(now: Date = new Date()): string {
  const two = (value: number) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}

export type Due = "overdue" | "today" | "later" | "none" | "closed";

export function dueState(date: string | null | undefined, status: ApplicationStatus, today: string): Due {
  if (!date) return "none";
  if (CLOSED.has(status)) return "closed";
  if (date < today) return "overdue";
  return date === today ? "today" : "later";
}

const plain = (value: string) => value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

export function matchesSearch(application: { company: string; title: string }, query: string): boolean {
  const wanted = plain(query.trim());
  return !wanted || plain(`${application.company} ${application.title}`).includes(wanted);
}

/** The fields that were changed, ready to send: an emptied date is sent as nothing (`null`). */
export function changedFields(before: ApplicationFields, after: ApplicationFields): Record<string, string | null> {
  const changes: Record<string, string | null> = {};
  for (const key of Object.keys(after) as (keyof ApplicationFields)[]) {
    if (before[key] !== after[key]) changes[key] = DATES.has(key) && after[key] === "" ? null : after[key];
  }
  return changes;
}
