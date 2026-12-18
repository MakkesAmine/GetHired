import { signApiToken, type OwnerKind } from "@/lib/auth/token";

import { clientAddress, forwardedRequestHeaders, originAllowed, resolveTarget, returnedHeaders } from "./rules";

export interface GatewayOwner {
  id: string;
  kind: OwnerKind;
}

export interface GatewayDeps {
  /** Where the API listens: `http://127.0.0.1:8000`. */
  apiUrl: string;
  secret: string;
  /** The address of the site, as the browser writes it in `Origin`. */
  siteOrigin: string;
  /** True only when the platform in front of us rewrites `x-forwarded-for` (Vercel does). */
  trustProxyHeaders: boolean;
  /** How long a call may last, in milliseconds; a minute when it is not given. */
  timeoutMs?: number;
  /** Who is calling, from the session cookie. `null` when nobody is. */
  getOwner: (request: Request) => Promise<GatewayOwner | null>;
}

// A CV is 5 MB at most (the API refuses more); a little above that, so that the API says so, in its words.
const MAX_BODY_BYTES = 6 * 1024 * 1024;
const TIMEOUT_MS = 60_000;
const STREAM_TIMEOUT_MS = 5 * 60_000;

function failure(status: number, code: string, message: string, extra: Record<string, string> = {}): Response {
  const requestId = crypto.randomUUID();
  return Response.json(
    { error: { code, message, requestId } },
    { status, headers: { "cache-control": "no-store", "x-request-id": requestId, ...extra } },
  );
}

/** The one door between the browser and the API. The browser never holds a token: for each call, the server
 * signs a short one for the person the session names, passes the call on, and hands the answer back. */
export async function handleGatewayRequest(request: Request, segments: string[], deps: GatewayDeps): Promise<Response> {
  const target = resolveTarget(segments, request.method);
  if (!target.ok) return failure(target.status, target.code, "This address does not exist.");

  if (!originAllowed(request.method, request.headers, deps.siteOrigin)) {
    return failure(403, "forbidden_origin", "This request does not come from this site.");
  }

  const announced = Number(request.headers.get("content-length") ?? 0);
  if (announced > MAX_BODY_BYTES) return failure(413, "payload_too_large", "The file is too large.");

  const owner = await deps.getOwner(request);
  if (!owner) return failure(401, "authentication_required", "Sign in to use this address.");

  const hasBody = request.body !== null && request.method !== "GET" && request.method !== "HEAD";
  const url = `${deps.apiUrl}${target.path}${new URL(request.url).search}`;
  const ip = clientAddress(request.headers, deps.trustProxyHeaders);
  const timeout = segments.at(-1) === "events" ? STREAM_TIMEOUT_MS : (deps.timeoutMs ?? TIMEOUT_MS);

  const send = async () => {
    const token = await signApiToken({ secret: deps.secret, owner: owner.id, kind: owner.kind, ip });
    const init: RequestInit & { duplex?: "half" } = {
      method: request.method,
      headers: forwardedRequestHeaders(request.headers, token),
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(timeout)]),
      redirect: "manual",
    };
    if (hasBody) {
      init.body = request.body; // handed on as it arrives: the file is never held in memory here
      init.duplex = "half";
    }
    return fetch(url, init);
  };

  try {
    let upstream = await send();
    // A body that has gone cannot be sent again: only a read or a deletion is asked again.
    if (upstream.status === 401 && !hasBody && (await expired(upstream))) upstream = await send();
    const headers = returnedHeaders(upstream.headers);
    if (!headers.has("cache-control")) headers.set("cache-control", "no-store");
    if (upstream.headers.get("content-type")?.startsWith("text/event-stream")) headers.set("x-accel-buffering", "no");
    return new Response(upstream.body, { status: upstream.status, headers });
  } catch {
    return failure(502, "upstream_unavailable", "The service did not answer: try again in a moment.");
  }
}

async function expired(response: Response): Promise<boolean> {
  try {
    const body = (await response.clone().json()) as { error?: { code?: string } };
    return body.error?.code === "token_expired";
  } catch {
    return false;
  }
}
