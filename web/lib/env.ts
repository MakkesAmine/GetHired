export interface WebEnv {
  /** Where the API listens (never exposed to the browser). */
  apiUrl: string;
  /** The public address of the site. */
  siteUrl: string;
  /** Signs the tokens for the API: the same value as the API's `AUTH_SECRET`. */
  authSecret: string;
  /** Signs the sessions of Better Auth. */
  betterAuthSecret: string;
  /** The database that holds the `auth` schema. */
  databaseUrl: string;
  trustProxyHeaders: boolean;
}

const MIN_SECRET_CHARACTERS = 32;

function address(env: Record<string, string | undefined>, name: string, fallback: string): string {
  const value = (env[name] || fallback).replace(/\/+$/, "");
  let protocol: string;
  try {
    protocol = new URL(value).protocol;
  } catch {
    throw new Error(`${name} is not an address`);
  }
  if (protocol !== "http:" && protocol !== "https:") throw new Error(`${name} must be an http or https address`);
  return value;
}

function secret(env: Record<string, string | undefined>, name: string): string {
  const value = env[name];
  if (!value) throw new Error(`${name} is missing`);
  // The message names the variable and the rule, never the value.
  if (value.length < MIN_SECRET_CHARACTERS) throw new Error(`${name} must have at least ${MIN_SECRET_CHARACTERS} characters`);
  return value;
}

/** What the server needs, checked when it is first used (never when the code is loaded: a build has no secrets). */
export function webEnv(env: Record<string, string | undefined> = process.env): WebEnv {
  const databaseUrl = env.AUTH_DATABASE_URL;
  if (!databaseUrl) throw new Error("AUTH_DATABASE_URL is missing");
  return {
    apiUrl: address(env, "API_URL", "http://127.0.0.1:8000"),
    siteUrl: address(env, "SITE_URL", "http://localhost:3000"),
    authSecret: secret(env, "AUTH_SECRET"),
    betterAuthSecret: secret(env, "BETTER_AUTH_SECRET"),
    databaseUrl,
    trustProxyHeaders: env.TRUST_PROXY_HEADERS === "true",
  };
}
