import type { Pool } from "pg";

// A guest's data is kept 24 h; the account that holds it serves nothing after a week (the length of a session).
const GUEST_DAYS = 7;
// A link to verify the address lasts an hour; after a day, the address was never confirmed by anyone. Removing
// it also frees the address for its real owner (someone cannot keep it by signing up first).
const UNVERIFIED_HOURS = 24;

/** Removes what nobody will come back to: old guest accounts and accounts whose address was never verified.
 * Their sessions and passwords go with them (the tables are linked so). Returns how many accounts went. */
export async function purgeStaleAccounts(pool: Pool): Promise<number> {
  const result = await pool.query(
    `DELETE FROM "user"
     WHERE ("isAnonymous" IS TRUE AND "createdAt" < now() - make_interval(days => $1))
        OR ("isAnonymous" IS NOT TRUE AND "emailVerified" = false AND "createdAt" < now() - make_interval(hours => $2))`,
    [GUEST_DAYS, UNVERIFIED_HOURS],
  );
  return result.rowCount ?? 0;
}

/** Cleans up at most once per interval, from a request: there is no scheduler where this runs. A failure
 * is logged by its kind only, and never breaks the request that triggered it. */
export function createPurger(pool: Pool, { intervalMs = 60 * 60 * 1000, clock = () => Date.now() } = {}) {
  let next = 0;
  return async (): Promise<void> => {
    if (clock() < next) return;
    next = clock() + intervalMs;
    try {
      await purgeStaleAccounts(pool);
    } catch (error) {
      console.error("[auth] clean-up failed:", error instanceof Error ? error.name : "unknown error");
      next = clock() + intervalMs;
    }
  };
}
