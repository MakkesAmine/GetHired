import { createServer, type IncomingMessage, type Server } from "node:http";
import type { AddressInfo } from "node:net";

import { decodeJwt } from "jose";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { adoptGuestData } from "./adopt";

const SECRET = "test-secret-test-secret-test-secret-0123456789";
let upstream: Server;
let seen: Array<{ method: string; url: string; headers: IncomingMessage["headers"] }>;
let status: number;
let apiUrl: string;

beforeEach(async () => {
  seen = [];
  status = 200;
  upstream = createServer((request, response) => {
    seen.push({ method: request.method!, url: request.url!, headers: request.headers });
    response.writeHead(status, { "content-type": "application/json" }).end('{"moved":{"cvs":1,"offers":1,"matches":1,"quizzes":0}}');
  });
  await new Promise<void>((resolve) => upstream.listen(0, "127.0.0.1", resolve));
  apiUrl = `http://127.0.0.1:${(upstream.address() as AddressInfo).port}`;
});

afterEach(async () => {
  upstream.closeAllConnections();
  await new Promise<void>((resolve) => upstream.close(() => resolve()));
});

describe("adoptGuestData", () => {
  it("asks the API, as the new account, to take over what the guest sent", async () => {
    const moved = await adoptGuestData("guest-1", "user-1", { apiUrl, secret: SECRET });

    expect(moved).toEqual({ cvs: 1, offers: 1, matches: 1, quizzes: 0 });
    expect(seen).toHaveLength(1);
    expect(seen[0]).toMatchObject({ method: "POST", url: "/api/me/adopt" });
    expect(decodeJwt((seen[0]!.headers.authorization as string).replace("Bearer ", ""))).toMatchObject({
      sub: "user-1",
      kind: "user",
      adopt: "guest-1",
    });
  });

  it("fails when the API refuses, so that the caller can log it", async () => {
    status = 500;

    await expect(adoptGuestData("guest-1", "user-1", { apiUrl, secret: SECRET })).rejects.toThrow(/500/);
  });

  it("fails when the API cannot be reached", async () => {
    await expect(adoptGuestData("guest-1", "user-1", { apiUrl: "http://127.0.0.1:1", secret: SECRET })).rejects.toThrow();
  });
});
