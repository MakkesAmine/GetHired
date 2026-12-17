import { betterAuth } from "better-auth";
import { getMigrations } from "better-auth/db/migration";
import { anonymous } from "better-auth/plugins";
import { after } from "next/server";
import type { Pool } from "pg";

import { failureOf, sendMail, type MailMessage } from "@/lib/mail/send";
import { composeMail, localeFromPage, localeFromUrl, type MailKind } from "@/lib/mail/templates";

export interface AuthDeps {
  /** A pool whose connections have `search_path=auth`: the tables of Better Auth live in their own schema. */
  pool: Pool;
  secret: string;
  /** The public address of the site, with no path: `https://gethired.example`. */
  baseURL: string;
  trustedOrigins?: string[];
  /** Sends a message. Replaced in the tests. */
  send?: (message: MailMessage) => Promise<void>;
  /** Called once when a guest has signed in to an account: what the guest sent becomes the account's. */
  adopt?: (guestId: string, userId: string) => Promise<void>;
  /** Keeps a task alive after the answer has gone (a message is not waited for: waiting would tell
   * whether an address has an account, by how long the answer takes). */
  defer?: (task: Promise<unknown>) => void;
  /** Added after the others: Next.js needs `nextCookies()` last. */
  plugins?: Parameters<typeof betterAuth>[0]["plugins"];
}

const ONE_HOUR = 60 * 60;

function deferTask(task: Promise<unknown>) {
  try {
    after(() => task);
  } catch {
    // Not inside a request (a script, a test): the task is already running, nothing to extend.
  }
}

export function createAuth(deps: AuthDeps) {
  const send = deps.send ?? ((message: MailMessage) => sendMail(message));
  const defer = deps.defer ?? deferTask;

  /** Never waits, never throws, and never logs what the message holds: it holds a link that gives access. */
  const mail = (kind: MailKind, to: string, url: string, locale = localeFromUrl(url)) => {
    const composed = composeMail(kind, locale, url);
    defer(
      send({ to, ...composed }).catch((error: unknown) => {
        console.error("[mail] sending failed:", failureOf(error));
      }),
    );
  };

  return betterAuth({
    database: deps.pool,
    secret: deps.secret,
    baseURL: deps.baseURL,
    trustedOrigins: [deps.baseURL, ...(deps.trustedOrigins ?? [])],
    emailAndPassword: {
      enabled: true,
      requireEmailVerification: true,
      minPasswordLength: 10,
      resetPasswordTokenExpiresIn: ONE_HOUR,
      revokeSessionsOnPasswordReset: true,
      sendResetPassword: async ({ user, url }) => mail("reset", user.email, url),
      // Signing up with an address that has an account is answered like a first time: the screen reveals
      // nothing. The owner of the address is told by e-mail, or would wait for a message that never comes.
      onExistingUserSignUp: async ({ user }, request) => {
        const language = localeFromPage(request?.headers.get("referer"));
        mail("exists", user.email, `${deps.baseURL}/${language}/signin`, language);
      },
    },
    emailVerification: {
      sendOnSignUp: true,
      sendOnSignIn: true,
      autoSignInAfterVerification: true,
      expiresIn: ONE_HOUR,
      sendVerificationEmail: async ({ user, url }) => mail("verify", user.email, url),
    },
    user: { deleteUser: { enabled: true } },
    session: { expiresIn: 60 * 60 * 24 * 7 },
    rateLimit: {
      enabled: true,
      storage: "database", // not in memory: a deployment runs several copies of this code
      window: 60,
      max: 100,
      customRules: {
        "/sign-up/email": { window: 60, max: 5 },
        "/sign-in/email": { window: 60, max: 10 },
        "/send-verification-email": { window: 60, max: 3 },
        "/request-password-reset": { window: 60, max: 3 },
        "/reset-password": { window: 60, max: 5 },
        "/sign-in/anonymous": { window: 60, max: 10 }, // each one makes an account: not without end
      },
    },
    plugins: [
      anonymous({
        onLinkAccount: async ({ anonymousUser, newUser }) => {
          try {
            await deps.adopt?.(anonymousUser.user.id, newUser.user.id);
          } catch (error) {
            // Signing in matters more than keeping a guest's work: a failure is logged, never thrown.
            console.error("[auth] taking over a guest failed:", error instanceof Error ? error.name : "unknown error");
          }
        },
      }),
      ...(deps.plugins ?? []),
    ],
  });
}

export type Auth = ReturnType<typeof createAuth>;

/** Creates the schema and the tables that Better Auth needs, or brings them up to date. Safe to repeat. */
export async function ensureAuthSchema(auth: Auth, pool: Pool): Promise<void> {
  await pool.query("CREATE SCHEMA IF NOT EXISTS auth");
  const { runMigrations } = await getMigrations(auth.options);
  await runMigrations();
}
