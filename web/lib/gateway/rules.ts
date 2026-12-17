import { isIP } from "node:net";

/** The first part of the addresses of the API that the browser may reach, through the gateway. `health`
 * and everything else stay out: the browser has no use for them. */
const ALLOWED_ROOTS = new Set(["cv", "offers", "matches", "quizzes", "me", "profile", "applications", "rewrites", "letters", "resumes"]);
export const METHODS = new Set(["GET", "POST", "PUT", "PATCH", "DELETE"]);
const SEGMENT = /^[A-Za-z0-9_-]{1,64}$/;
const MAX_SEGMENTS = 6;

export type Target = { ok: true; path: string } | { ok: false; status: number; code: string };

const NOT_FOUND: Target = { ok: false, status: 404, code: "not_found" };
const NOT_ALLOWED: Target = { ok: false, status: 405, code: "method_not_allowed" };

/** The only things that may be removed, replaced or changed: everything else is read or created. */
function changeAllowed(verb: string, segments: string[]): boolean {
  const path = segments.join("/");
  const oneApplication = segments.length === 2 && segments[0] === "applications" && segments[1] !== "stats";
  const oneSet = segments.length === 2 && segments[0] === "rewrites";
  const oneLine = segments.length === 4 && segments[0] === "rewrites" && segments[2] === "lines";
  const oneLetter = segments.length === 2 && segments[0] === "letters";
  const oneResume = segments.length === 2 && segments[0] === "resumes" && !["score", "import", "from-cv", "adapt", "match"].includes(segments[1]!);
  if (verb === "DELETE") return path === "me/data" || path === "me/all" || oneApplication || oneSet || oneLetter || oneResume;
  if (verb === "PATCH") return oneApplication || oneLine || oneLetter;
  if (verb === "PUT") return path === "profile" || oneResume;
  return true;
}

/** Which address of the API a call to `/backend/...` means, or why it is refused. Only plain words,
 * numbers, dashes and underscores get through: no `..`, no encoded slash, no query smuggled in a segment. */
export function resolveTarget(segments: string[], method: string): Target {
  if (segments.length === 0 || segments.length > MAX_SEGMENTS) return NOT_FOUND;
  if (!segments.every((segment) => SEGMENT.test(segment))) return NOT_FOUND;
  if (!ALLOWED_ROOTS.has(segments[0]!)) return NOT_FOUND;
  // Taking over a guest is done by the server, when the person signs in: never on the browser's request.
  if (segments[0] === "me" && segments[1] === "adopt") return NOT_FOUND;
  const verb = method.toUpperCase();
  if (!METHODS.has(verb)) return NOT_ALLOWED;
  // What changes or removes is allowed address by address, never as a whole method.
  if (!changeAllowed(verb, segments)) return NOT_ALLOWED;
  return { ok: true, path: `/api/${segments.join("/")}` };
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

/** A route handler has no protection against a page on another site that makes the browser send a
 * request with the visitor's cookies. So what changes something must say it comes from our own pages. */
export function originAllowed(method: string, headers: Headers, siteOrigin: string): boolean {
  if (SAFE_METHODS.has(method.toUpperCase())) return true;
  if (headers.get("origin") !== siteOrigin) return false;
  const site = headers.get("sec-fetch-site");
  return site === null || site === "same-origin";
}

const FORWARDED = ["content-type", "content-length", "accept", "last-event-id"];

/** What goes to the API: a few headers of the browser, and our own authorization. The cookie, and any
 * authorization or address the browser wrote, never go. */
export function forwardedRequestHeaders(incoming: Headers, token: string): Headers {
  const out = new Headers();
  for (const name of FORWARDED) {
    const value = incoming.get(name);
    if (value !== null) out.set(name, value);
  }
  out.set("authorization", `Bearer ${token}`);
  return out;
}

const RETURNED = ["content-type", "cache-control", "retry-after", "x-request-id", "content-disposition"];

/** What comes back to the browser: the useful headers, and `Location` pointing at the gateway. */
export function returnedHeaders(incoming: Headers): Headers {
  const out = new Headers();
  for (const name of RETURNED) {
    const value = incoming.get(name);
    if (value !== null) out.set(name, value);
  }
  const location = incoming.get("location");
  if (location?.startsWith("/api/")) out.set("location", `/backend/${location.slice("/api/".length)}`);
  return out;
}

const MAX_ADDRESS_CHARACTERS = 64;

/** The address of the visitor, only when the platform in front of us is trusted to write the header
 * (otherwise anyone could pick the address that the limits count). */
export function clientAddress(headers: Headers, trustProxyHeaders: boolean): string | undefined {
  if (!trustProxyHeaders) return undefined;
  const first = headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  if (!first || first.length > MAX_ADDRESS_CHARACTERS || isIP(first) === 0) return undefined;
  return first;
}
