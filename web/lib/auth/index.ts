import { nextCookies } from "better-auth/next-js";
import { Pool } from "pg";

import { adoptGuestData } from "@/lib/api/adopt";
import { webEnv } from "@/lib/env";

import { createPurger } from "./purge";
import { createAuth, ensureAuthSchema, type Auth } from "./server";

// One instance for the whole process, also across the reloads of development (which would leak pools).
const holder = globalThis as unknown as { __gethiredAuth?: Promise<Auth>; __gethiredPurge?: () => Promise<void> };

/** Now and then, removes the accounts nobody comes back to. Called after a request: it never waits. */
export function cleanUp(): Promise<void> {
  return holder.__gethiredPurge?.() ?? Promise.resolve();
}

/** Better Auth, built on first use from the environment, with its tables brought up to date. */
export function getAuth(): Promise<Auth> {
  holder.__gethiredAuth ??= (async () => {
    const env = webEnv();
    const pool = new Pool({ connectionString: env.databaseUrl, options: "-c search_path=auth", max: 5 });
    const auth = createAuth({
      pool,
      secret: env.betterAuthSecret,
      baseURL: env.siteUrl,
      adopt: async (guestId, userId) => {
        await adoptGuestData(guestId, userId, { apiUrl: env.apiUrl, secret: env.authSecret });
      },
      plugins: [nextCookies()], // keeps the cookies of the actions of the server: always last
    });
    await ensureAuthSchema(auth, pool);
    holder.__gethiredPurge = createPurger(pool);
    return auth;
  })().catch((error: unknown) => {
    holder.__gethiredAuth = undefined; // try again on the next request, once the settings are right
    throw error;
  });
  return holder.__gethiredAuth;
}
