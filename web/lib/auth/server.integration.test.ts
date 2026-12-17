// Needs a PostgreSQL database that it may fill and empty: TEST_AUTH_DATABASE_URL (a throwaway one).
// Everything else is real: Better Auth, its tables (in their own `auth` schema), its HTTP handler.
import { Pool } from "pg";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { MailMessage } from "@/lib/mail/send";

import { purgeStaleAccounts } from "./purge";
import { createAuth, ensureAuthSchema, type Auth } from "./server";

const URL_FOR_TESTS = process.env.TEST_AUTH_DATABASE_URL;
const BASE = "http://localhost:3000";
const PASSWORD = "correct horse battery staple";

describe.skipIf(!URL_FOR_TESTS)("Better Auth, set up for GetHired", () => {
  let pool: Pool;
  let auth: Auth;
  let mailbox: MailMessage[];
  let adoptions: Array<[string, string]>;
  let pending: Promise<unknown>[];
  let counter = 0;

  beforeAll(async () => {
    pool = new Pool({ connectionString: URL_FOR_TESTS, options: "-c search_path=auth" });
    await pool.query("CREATE SCHEMA IF NOT EXISTS auth");
    auth = createAuth({
      pool,
      secret: "test-secret-test-secret-test-secret-0123456789",
      baseURL: BASE,
      send: async (message) => void mailbox.push(message),
      adopt: async (guest, user) => void adoptions.push([guest, user]),
      defer: (task) => void pending.push(task),
    });
    await ensureAuthSchema(auth, pool);
  });

  afterAll(async () => {
    await pool?.end();
  });

  beforeEach(async () => {
    mailbox = [];
    adoptions = [];
    pending = [];
    await pool.query('TRUNCATE "user", "session", "account", "verification", "rateLimit" CASCADE');
  });

  /** A call to Better Auth, as the browser makes it (same origin, JSON, cookies, an address of its own). */
  async function call(path: string, init: { method?: string; body?: unknown; cookie?: string; ip?: string; referer?: string } = {}) {
    const headers: Record<string, string> = { origin: BASE, "x-forwarded-for": init.ip ?? `198.51.100.${++counter}` };
    if (init.body !== undefined) headers["content-type"] = "application/json";
    if (init.cookie) headers.cookie = init.cookie;
    if (init.referer) headers.referer = init.referer;
    const response = await auth.handler(
      new Request(`${BASE}${path}`, {
        method: init.method ?? (init.body === undefined ? "GET" : "POST"),
        headers,
        body: init.body === undefined ? undefined : JSON.stringify(init.body),
        redirect: "manual",
      }),
    );
    await Promise.all(pending.splice(0));
    return response;
  }

  const cookieOf = (response: Response) =>
    response.headers.getSetCookie().map((line) => line.split(";")[0]).filter((pair) => !pair?.endsWith("=")).join("; ");
  const hasSession = (response: Response) => response.headers.getSetCookie().some((line) => line.includes("session_token="));
  const linkIn = (message: MailMessage) => /https?:\/\/\S+/.exec(message.text)![0];

  async function signUp(email = "camille@example.com", page = "/fr/cv/abc", cookie?: string) {
    return call("/api/auth/sign-up/email", {
      body: { email, password: PASSWORD, name: "Camille", callbackURL: page },
      cookie,
    });
  }

  async function verified(email = "camille@example.com", cookie?: string) {
    await signUp(email, "/fr/cv/abc", cookie);
    return call(linkIn(mailbox.at(-1)!).replace(BASE, ""), { cookie });
  }

  describe("verifying the e-mail address", () => {
    it("sends the message in the language of the page, and does not sign the person in yet", async () => {
      const response = await signUp("camille@example.com", "/en/cv/abc");

      expect(response.status).toBe(200);
      expect(hasSession(response)).toBe(false);
      expect(mailbox).toHaveLength(1);
      expect(mailbox[0]).toMatchObject({ to: "camille@example.com", subject: expect.stringMatching(/Confirm/) });
      expect(linkIn(mailbox[0]!)).toContain("/api/auth/verify-email?token=");
    });

    it("refuses to sign in before the address is verified, and sends the link again", async () => {
      await signUp();
      mailbox.length = 0;

      const response = await call("/api/auth/sign-in/email", { body: { email: "camille@example.com", password: PASSWORD } });

      expect(response.status).toBe(403);
      expect(hasSession(response)).toBe(false);
      expect(mailbox).toHaveLength(1);
    });

    it("signs the person in when they follow the link, and lands them on the page they came from", async () => {
      const response = await verified();

      expect(response.status).toBe(302);
      expect(response.headers.get("location")).toContain("/fr/cv/abc");
      expect(hasSession(response)).toBe(true);
      const session = await auth.api.getSession({ headers: new Headers({ cookie: cookieOf(response) }) });
      expect(session?.user).toMatchObject({ email: "camille@example.com", emailVerified: true });
    });

    it("does not verify with a link that was altered", async () => {
      await signUp();
      const link = linkIn(mailbox[0]!).replace(/token=[^&]+/, "token=forged.token.value");

      const response = await call(link.replace(BASE, ""));

      expect(hasSession(response)).toBe(false);
      const { rows } = await pool.query('SELECT "emailVerified" FROM "user"');
      expect(rows[0].emailVerified).toBe(false);
    });

    it("lets a verified person sign in with their password, and not with another", async () => {
      await verified();

      const good = await call("/api/auth/sign-in/email", { body: { email: "camille@example.com", password: PASSWORD } });
      const bad = await call("/api/auth/sign-in/email", { body: { email: "camille@example.com", password: "wrong password!" } });

      expect(good.status).toBe(200);
      expect(hasSession(good)).toBe(true);
      expect(bad.status).toBe(401);
    });

    it("answers a second sign-up with the same address like a first one, and says nothing about the account", async () => {
      await verified();
      mailbox.length = 0;

      const again = await signUp("camille@example.com");
      const fresh = await signUp("nouvelle@example.com");

      expect(again.status).toBe(fresh.status);
      expect(Object.keys(await again.json()).sort()).toEqual(Object.keys(await fresh.json()).sort());
    });

    it("tells the owner of the address, in the language of the page, that the account already exists", async () => {
      await verified();
      mailbox.length = 0;

      await call("/api/auth/sign-up/email", {
        body: { email: "camille@example.com", password: PASSWORD, name: "x", callbackURL: "/en/verified" },
        referer: `${BASE}/en/signup`,
      });
      await Promise.all(pending);

      expect(mailbox).toHaveLength(1);
      expect(mailbox[0]!.to).toBe("camille@example.com");
      expect(mailbox[0]!.subject).toBe("You already have a GetHired account");
      expect(mailbox[0]!.text).toContain(`${BASE}/en/signin`);
    });
  });

  describe("forgotten password", () => {
    const ask = (email: string, page = "/fr/reset-password") =>
      call("/api/auth/request-password-reset", { body: { email, redirectTo: page } });

    it("gives the same answer whether the address has an account or not", async () => {
      await verified();
      mailbox.length = 0;

      const known = await ask("camille@example.com");
      const unknown = await ask("personne@example.com");

      expect(known.status).toBe(unknown.status);
      expect(await known.json()).toEqual(await unknown.json());
      expect(mailbox).toHaveLength(1);
      expect(mailbox[0]!.to).toBe("camille@example.com");
    });

    it("writes the message in the language of the page", async () => {
      await verified();
      mailbox.length = 0;

      await ask("camille@example.com", "/en/reset-password");

      expect(mailbox[0]!.subject).toMatch(/Reset/);
      expect(mailbox[0]!.text).toMatch(/one hour/);
    });

    it("changes the password, closes the sessions that were open, and the old password stops working", async () => {
      const first = await verified();
      const oldCookie = cookieOf(first);
      mailbox.length = 0;
      await ask("camille@example.com");
      const token = /reset-password\/([^?\s]+)/.exec(linkIn(mailbox[0]!))![1]!;

      const reset = await call("/api/auth/reset-password", { body: { newPassword: "a brand new passphrase", token } });

      expect(reset.status).toBe(200);
      expect(await auth.api.getSession({ headers: new Headers({ cookie: oldCookie }) })).toBeNull();
      const withOld = await call("/api/auth/sign-in/email", { body: { email: "camille@example.com", password: PASSWORD } });
      const withNew = await call("/api/auth/sign-in/email", { body: { email: "camille@example.com", password: "a brand new passphrase" } });
      expect([withOld.status, withNew.status]).toEqual([401, 200]);
    });

    it("does not accept the same reset link twice", async () => {
      await verified();
      mailbox.length = 0;
      await ask("camille@example.com");
      const token = /reset-password\/([^?\s]+)/.exec(linkIn(mailbox[0]!))![1]!;
      await call("/api/auth/reset-password", { body: { newPassword: "a brand new passphrase", token } });

      const again = await call("/api/auth/reset-password", { body: { newPassword: "another passphrase!", token } });

      expect(again.status).not.toBe(200);
    });
  });

  describe("a guest who creates an account", () => {
    async function guest() {
      const response = await call("/api/auth/sign-in/anonymous", { method: "POST", body: {} });
      const cookie = cookieOf(response);
      const session = await auth.api.getSession({ headers: new Headers({ cookie }) });
      return { cookie, id: session!.user.id };
    }

    it("is taken over once the address is verified: the data of the guest passes to the account", async () => {
      const visitor = await guest();

      await verified("camille@example.com", visitor.cookie);

      expect(adoptions).toHaveLength(1);
      const [guestId, userId] = adoptions[0]!;
      expect(guestId).toBe(visitor.id);
      const { rows } = await pool.query('SELECT id FROM "user" WHERE email = $1', ["camille@example.com"]);
      expect(userId).toBe(rows[0].id);
    });

    it("is no longer a guest afterwards: the guest account is gone", async () => {
      const visitor = await guest();

      await verified("camille@example.com", visitor.cookie);

      const { rows } = await pool.query('SELECT id FROM "user" WHERE id = $1', [visitor.id]);
      expect(rows).toHaveLength(0);
    });

    it("is not taken over when the link is opened somewhere else (nothing to take over: it starts again)", async () => {
      await guest();

      await verified("camille@example.com");

      expect(adoptions).toHaveLength(0);
    });

    it("a person who just signs in is a guest only until then: the session says which", async () => {
      const visitor = await guest();
      const session = await auth.api.getSession({ headers: new Headers({ cookie: visitor.cookie }) });

      expect(session?.user.isAnonymous).toBe(true);
    });
  });

  describe("when sending fails", () => {
    it("still answers the person the same way, and the error says nothing of the link", async () => {
      const error = vi.spyOn(console, "error").mockImplementation(() => {});
      const failing = createAuth({
        pool,
        secret: "test-secret-test-secret-test-secret-0123456789",
        baseURL: BASE,
        send: async () => {
          throw new Error("smtp down: https://secret.example/token=abc");
        },
        adopt: async () => {},
        defer: (task) => void pending.push(task),
      });

      const response = await failing.handler(
        new Request(`${BASE}/api/auth/sign-up/email`, {
          method: "POST",
          headers: { origin: BASE, "content-type": "application/json", "x-forwarded-for": "198.51.100.200" },
          body: JSON.stringify({ email: "camille@example.com", password: PASSWORD, name: "Camille", callbackURL: "/fr" }),
        }),
      );
      await Promise.all(pending.splice(0));

      expect(response.status).toBe(200);
      expect(error).toHaveBeenCalled();
      expect(JSON.stringify(error.mock.calls)).not.toContain("secret.example");
      error.mockRestore();
    });
  });

  describe("what is left behind", () => {
    const age = (email: string, days: number) =>
      pool.query('UPDATE "user" SET "createdAt" = now() - make_interval(days => $2) WHERE email = $1', [email, days]);

    it("removes guests older than a week and accounts never verified after a day, with their sessions", async () => {
      await call("/api/auth/sign-in/anonymous", { method: "POST", body: {} });
      const { rows } = await pool.query('SELECT email FROM "user"');
      await age(rows[0].email, 8);
      await signUp("never@example.com");
      await age("never@example.com", 2);
      await verified("kept@example.com");
      await age("kept@example.com", 40);
      await signUp("fresh@example.com");

      const removed = await purgeStaleAccounts(pool);

      expect(removed).toBe(2);
      const left = await pool.query('SELECT email FROM "user" ORDER BY email');
      expect(left.rows.map((row) => row.email)).toEqual(["fresh@example.com", "kept@example.com"]);
      const orphans = await pool.query('SELECT count(*)::int AS n FROM session s WHERE NOT EXISTS (SELECT 1 FROM "user" u WHERE u.id = s."userId")');
      expect(orphans.rows[0].n).toBe(0);
    });
  });

  describe("limits", () => {
    it("stops someone who creates guest after guest from the same address", async () => {
      const codes: number[] = [];
      for (let i = 0; i < 12; i++) {
        const response = await call("/api/auth/sign-in/anonymous", { method: "POST", body: {}, ip: "198.51.100.77" });
        codes.push(response.status);
      }

      expect(codes.slice(0, 10)).not.toContain(429);
      expect(codes).toContain(429);
    });

    it("stops someone who asks for message after message from the same address", async () => {
      await signUp();
      const ip = "198.51.100.250";
      const codes: number[] = [];
      for (let i = 0; i < 6; i++) {
        const response = await call("/api/auth/send-verification-email", {
          body: { email: "camille@example.com", callbackURL: "/fr" },
          ip,
        });
        codes.push(response.status);
      }

      expect(codes).toContain(429);
      expect(codes.slice(0, 3)).not.toContain(429);
    });
  });
});
