const KEY = "gethired:v1:work"; // the version is in the name: a change of shape starts clean
const IDENTIFIER = /^[A-Za-z0-9_-]{1,64}$/;

export interface Work {
  cvId?: string;
  offerId?: string;
  matchId?: string;
}

const FIELDS = ["cvId", "offerId", "matchId"] as const;

/** What the browser keeps to pick up where the person was: only the identifiers (random, nothing personal).
 * The API has no list of a person's CVs. An identifier that has expired is answered with 404 and forgotten. */
export function recallWork(): Work | null {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return null;
    const work: Work = {};
    for (const field of FIELDS) {
      const value = (parsed as Record<string, unknown>)[field];
      if (value === undefined) continue;
      if (typeof value !== "string" || !IDENTIFIER.test(value)) return null;
      work[field] = value;
    }
    return work.cvId ? work : null;
  } catch {
    return null;
  }
}

/** Adds to what is remembered. A new CV starts again: the offer of the old one does not belong to it. */
export function rememberWork(update: Work): void {
  try {
    const current = update.cvId ? null : recallWork();
    localStorage.setItem(KEY, JSON.stringify({ ...current, ...update, savedAt: Date.now() }));
  } catch {
    // Storage blocked or full: the site works the same, it just does not remember.
  }
}

export function forgetWork(): void {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Nothing to forget if nothing can be kept.
  }
}
