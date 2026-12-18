import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";

import { decodeJwt } from "jose";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { handleGatewayRequest, type GatewayDeps } from "./forward";

const SECRET = "test-secret-test-secret-test-secret-0123456789";
const SITE = "https://gethired.example";

interface Seen {
  method: string;
  url: string;
  headers: IncomingMessage["headers"];
  body: Buffer;
}

let upstream: Server;
let seen: Seen[];
let reply: (request: IncomingMessage, response: ServerResponse, count: number) => void;
let deps: GatewayDeps;

beforeEach(async () => {
  seen = [];
  reply = (_request, response) => {
    response.writeHead(200, { "content-type": "application/json" }).end('{"ok":true}');
  };
  upstream = createServer((request, response) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => {
      seen.push({ method: request.method!, url: request.url!, headers: request.headers, body: Buffer.concat(chunks) });
      reply(request, response, seen.length);
    });
  });
  await new Promise<void>((resolve) => upstream.listen(0, "127.0.0.1", resolve));
  deps = {
    apiUrl: `http://127.0.0.1:${(upstream.address() as AddressInfo).port}`,
    secret: SECRET,
    siteOrigin: SITE,
    trustProxyHeaders: false,
    getOwner: async () => ({ id: "owner-1", kind: "user" }),
  };
});

afterEach(async () => {
  upstream.closeAllConnections();
  await new Promise<void>((resolve) => upstream.close(() => resolve()));
});

const get = (path: string, headers: Record<string, string> = {}) =>
  new Request(`${SITE}/backend/${path}`, { headers: { cookie: "session=secret", ...headers } });

const post = (path: string, body: BodyInit, headers: Record<string, string> = {}) =>
  new Request(`${SITE}/backend/${path}`, { method: "POST", body, headers: { origin: SITE, ...headers } });

describe("handleGatewayRequest", () => {
  it("passes a read to the API with a signed token, and never the cookie of the browser", async () => {
    const response = await handleGatewayRequest(get("cv/abc"), ["cv", "abc"], deps);

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ ok: true });
    expect(seen).toHaveLength(1);
    expect(seen[0]!.url).toBe("/api/cv/abc");
    expect(seen[0]!.headers.cookie).toBeUndefined();
    const claims = decodeJwt((seen[0]!.headers.authorization as string).replace("Bearer ", ""));
    expect(claims).toMatchObject({ sub: "owner-1", kind: "user", iss: "gethired-web", aud: "gethired-api" });
  });

  it("signs the token for the person the session names, guest or not", async () => {
    deps.getOwner = async () => ({ id: "visitor-9", kind: "guest" });

    await handleGatewayRequest(get("me"), ["me"], deps);

    expect(decodeJwt((seen[0]!.headers.authorization as string).replace("Bearer ", ""))).toMatchObject({
      sub: "visitor-9",
      kind: "guest",
    });
  });

  it("keeps the query string of the call", async () => {
    await handleGatewayRequest(get("me?x=1"), ["me"], deps);

    expect(seen[0]!.url).toBe("/api/me?x=1");
  });

  it("answers 401 without a session, and does not call the API", async () => {
    deps.getOwner = async () => null;

    const response = await handleGatewayRequest(get("cv/abc"), ["cv", "abc"], deps);

    expect(response.status).toBe(401);
    expect((await response.json()).error.code).toBe("authentication_required");
    expect(seen).toHaveLength(0);
  });

  it.each([
    [["health"], "GET"],
    [["me", "adopt"], "POST"],
    [["cv", ".."], "GET"],
  ])("refuses %j (%s) without calling the API", async (segments, method) => {
    const request = new Request(`${SITE}/backend/${segments.join("/")}`, { method, headers: { origin: SITE } });

    const response = await handleGatewayRequest(request, segments, deps);

    expect(response.status).toBe(404);
    expect(seen).toHaveLength(0);
  });

  it("refuses a change that does not come from our own pages", async () => {
    const request = new Request(`${SITE}/backend/offers`, {
      method: "POST",
      body: "{}",
      headers: { origin: "https://evil.example", "content-type": "application/json" },
    });

    const response = await handleGatewayRequest(request, ["offers"], deps);

    expect(response.status).toBe(403);
    expect((await response.json()).error.code).toBe("forbidden_origin");
    expect(seen).toHaveLength(0);
  });

  it("carries the address of the visitor only when the platform is trusted", async () => {
    await handleGatewayRequest(get("me", { "x-forwarded-for": "203.0.113.7" }), ["me"], deps);
    await handleGatewayRequest(get("me", { "x-forwarded-for": "203.0.113.7" }), ["me"], { ...deps, trustProxyHeaders: true });

    const [untrusted, trusted] = seen.map((s) => decodeJwt((s.headers.authorization as string).replace("Bearer ", "")));
    expect(untrusted!.ip).toBeUndefined();
    expect(trusted!.ip).toBe("203.0.113.7");
  });

  it("passes a file of 5 MB through, byte for byte", async () => {
    const file = Buffer.alloc(5 * 1024 * 1024, "x");
    file.write("%PDF-1.4", 0);
    const form = new FormData();
    form.append("file", new Blob([file]), "cv.pdf");
    form.append("language", "fr");
    const request = post("cv", form);
    const sent = Buffer.from(await request.clone().arrayBuffer());

    const response = await handleGatewayRequest(request, ["cv"], deps);

    expect(response.status).toBe(200);
    expect(seen[0]!.method).toBe("POST");
    expect(seen[0]!.headers["content-type"]).toMatch(/^multipart\/form-data; boundary=/);
    expect(sent.length).toBeGreaterThan(file.length);
    expect(seen[0]!.body.equals(sent)).toBe(true);
  });

  it("refuses a body that announces itself as far too large, before reading it", async () => {
    const request = post("cv", "x", { "content-length": String(50 * 1024 * 1024), "content-type": "text/plain" });

    const response = await handleGatewayRequest(request, ["cv"], deps);

    expect(response.status).toBe(413);
    expect(seen).toHaveLength(0);
  });

  it("rewrites the Location of a creation so that it points at the gateway", async () => {
    reply = (_request, response) => {
      response.writeHead(201, { "content-type": "application/json", location: "/api/cv/abc" }).end("{}");
    };

    const response = await handleGatewayRequest(post("cv", "{}", { "content-type": "application/json" }), ["cv"], deps);

    expect(response.status).toBe(201);
    expect(response.headers.get("location")).toBe("/backend/cv/abc");
  });

  it("returns the errors of the API as they are, with their status and the wait to respect", async () => {
    reply = (_request, response) => {
      response
        .writeHead(429, { "content-type": "application/json", "retry-after": "17", "x-request-id": "r-1" })
        .end('{"error":{"code":"rate_limited"}}');
    };

    const response = await handleGatewayRequest(get("me"), ["me"], deps);

    expect(response.status).toBe(429);
    expect(response.headers.get("retry-after")).toBe("17");
    expect(response.headers.get("x-request-id")).toBe("r-1");
  });

  it("signs another token and asks again, once, when the API says the token has expired", async () => {
    reply = (_request, response, count) => {
      if (count === 1) response.writeHead(401, { "content-type": "application/json" }).end('{"error":{"code":"token_expired"}}');
      else response.writeHead(200, { "content-type": "application/json" }).end('{"ok":true}');
    };

    const response = await handleGatewayRequest(get("me"), ["me"], deps);

    expect(response.status).toBe(200);
    expect(seen).toHaveLength(2);
  });

  it("does not ask again forever", async () => {
    reply = (_request, response) => {
      response.writeHead(401, { "content-type": "application/json" }).end('{"error":{"code":"token_expired"}}');
    };

    const response = await handleGatewayRequest(get("me"), ["me"], deps);

    expect(response.status).toBe(401);
    expect(seen).toHaveLength(2);
  });

  it("says 502 with a request number when the API cannot be reached, and nothing of the address", async () => {
    const response = await handleGatewayRequest(get("me"), ["me"], { ...deps, apiUrl: "http://127.0.0.1:1" });

    const body = await response.json();
    expect(response.status).toBe(502);
    expect(body.error).toMatchObject({ code: "upstream_unavailable" });
    expect(body.error.requestId).toEqual(expect.any(String));
    expect(JSON.stringify(body)).not.toContain("127.0.0.1");
  });

  it("gives up on a slow API after the time it was given, and says so in the same words as any outage", async () => {
    reply = () => {}; // never answers
    const started = Date.now();

    const response = await handleGatewayRequest(get("cv/abc"), ["cv", "abc"], { ...deps, timeoutMs: 150 });

    expect(response.status).toBe(502);
    expect(Date.now() - started).toBeLessThan(5_000);
  });

  it("waits for a slow API as long as it was allowed to", async () => {
    reply = (_request, res) => {
      setTimeout(() => res.writeHead(200, { "content-type": "application/json" }).end('{"ok":true}'), 300);
    };

    const response = await handleGatewayRequest(get("cv/abc"), ["cv", "abc"], { ...deps, timeoutMs: 5_000 });

    expect(response.status).toBe(200);
  });

  it("hands over a live stream as it comes, without waiting for the end", async () => {
    let finish!: () => void;
    const finished = new Promise<void>((resolve) => (finish = resolve));
    reply = (_request, response) => {
      response.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
      response.write("event: ready\ndata: {}\n\n");
      finished.then(() => response.end("event: done\ndata: {}\n\n"));
    };

    const response = await handleGatewayRequest(get("quizzes/abc/events", { accept: "text/event-stream" }), ["quizzes", "abc", "events"], deps);
    const reader = response.body!.getReader();
    const first = await reader.read();

    expect(new TextDecoder().decode(first.value)).toContain("event: ready");
    expect(response.headers.get("content-type")).toBe("text/event-stream");
    finish();
    const rest = await reader.read();
    expect(new TextDecoder().decode(rest.value)).toContain("event: done");
  });
});
