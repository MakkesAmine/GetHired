import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

import { decodeJwt, decodeProtectedHeader } from "jose";
import { describe, expect, it } from "vitest";

import { signApiToken } from "./token";

const SECRET = "test-secret-test-secret-test-secret-0123456789";
const NOW = 1_800_000_000;

const sign = (extra: Partial<Parameters<typeof signApiToken>[0]> = {}) =>
  signApiToken({ secret: SECRET, owner: "owner-1", kind: "user", now: NOW, ...extra });

describe("signApiToken", () => {
  it("signs HS256 with the claims the API requires", async () => {
    const token = await sign();

    expect(decodeProtectedHeader(token)).toMatchObject({ alg: "HS256" });
    expect(decodeJwt(token)).toEqual({
      sub: "owner-1",
      kind: "user",
      iss: "gethired-web",
      aud: "gethired-api",
      iat: NOW,
      exp: NOW + 120,
    });
  });

  it("carries the address only when there is one", async () => {
    expect(decodeJwt(await sign({ ip: "203.0.113.7" })).ip).toBe("203.0.113.7");
    expect(decodeJwt(await sign()).ip).toBeUndefined();
  });

  it("carries `adopt` for an account, never for a guest", async () => {
    expect(decodeJwt(await sign({ adopt: "visitor-1" })).adopt).toBe("visitor-1");
    await expect(sign({ kind: "guest", adopt: "visitor-1" })).rejects.toThrow(/guest/);
  });

  it.each(["", "   ", "x".repeat(129)])("refuses the owner %j", async (owner) => {
    await expect(sign({ owner })).rejects.toThrow(/owner/);
  });

  it("refuses an address that is too long, instead of sending a token the API would refuse", async () => {
    await expect(sign({ ip: "1".repeat(65) })).rejects.toThrow(/address/);
  });

  it("refuses a secret that is too short to be one", async () => {
    await expect(signApiToken({ secret: "short", owner: "o", kind: "user" })).rejects.toThrow(/secret/);
  });

  it("stays small enough for the API (2048 characters)", async () => {
    expect((await sign({ ip: "x".repeat(64), adopt: "y".repeat(128), owner: "z".repeat(128) })).length).toBeLessThan(2048);
  });
});

// The same bytes, checked by the real API code: what the interface signs, the API must accept.
const python = path.resolve(__dirname, "../../../.venv/Scripts/python.exe");
const contract = existsSync(python) ? it : it.skip;

function verifyWithTheApi(token: string, secret = SECRET) {
  const code = [
    "import os, json",
    "from api.auth import TokenVerifier",
    "o = TokenVerifier(os.environ['S'], 'gethired-web', 'gethired-api', leeway_seconds=10**9).verify(os.environ['T'])",
    "print(json.dumps({'id': o.id, 'kind': o.kind, 'ip': o.ip, 'adopt': o.adopt}))",
  ].join("\n");
  return spawnSync(python, ["-c", code], {
    cwd: path.resolve(__dirname, "../../.."),
    env: { ...process.env, S: secret, T: token, PYTHONPATH: path.resolve(__dirname, "../../..") },
    encoding: "utf8",
  });
}

describe("contract with the API", () => {
  contract("the real TokenVerifier accepts a user token with an address and a guest to adopt", async () => {
    const token = await sign({ ip: "203.0.113.7", adopt: "visitor-1" });

    const run = verifyWithTheApi(token);

    expect(run.stderr).toBe("");
    expect(JSON.parse(run.stdout)).toEqual({ id: "owner-1", kind: "user", ip: "203.0.113.7", adopt: "visitor-1" });
  });

  contract("the real TokenVerifier accepts a guest token", async () => {
    const run = verifyWithTheApi(await sign({ kind: "guest", owner: "visitor-1" }));

    expect(JSON.parse(run.stdout)).toMatchObject({ id: "visitor-1", kind: "guest", adopt: null });
  });

  contract("the real TokenVerifier refuses a token signed with another secret", async () => {
    const run = verifyWithTheApi(await sign(), "another-secret-another-secret-another-secret");

    expect(run.status).not.toBe(0);
  });
});
