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
  /** How long a call to the API may last. A free server that is slow needs more than a minute. */
  gatewayTimeoutSeconds: number;
}

const MIN_SECRET_CHARACTERS = 32;
const DEFAULT_GATEWAY_TIMEOUT_SECONDS = 60;
// Vercel stops a function after 300 seconds (Hobby plan): leave it a few seconds to answer.
const MIN_GATEWAY_TIMEOUT_SECONDS = 10;
const MAX_GATEWAY_TIMEOUT_SECONDS = 290;

function seconds(env: Record<string, string | undefined>, name: string, fallback: number): number {
  const text = env[name];
  if (text === undefined || text === "") return fallback;
  const value = /^\d+$/.test(text) ? Number(text) : Number.NaN;
  if (!(value >= MIN_GATEWAY_TIMEOUT_SECONDS && value <= MAX_GATEWAY_TIMEOUT_SECONDS)) {
    throw new Error(`${name} must be a whole number of seconds between ${MIN_GATEWAY_TIMEOUT_SECONDS} and ${MAX_GATEWAY_TIMEOUT_SECONDS}`);
  }
  return value;
}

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
    gatewayTimeoutSeconds: seconds(env, "GATEWAY_TIMEOUT_SECONDS", DEFAULT_GATEWAY_TIMEOUT_SECONDS),
  };
}
