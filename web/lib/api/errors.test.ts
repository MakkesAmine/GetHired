import { describe, expect, it } from "vitest";

import { ApiError, describeError, parseError } from "./errors";

const TEXTS = {
  generic: "Une erreur est survenue.",
  network: "Pas de connexion.",
  rate_limited: "Trop de demandes : réessayez dans {seconds} s.",
  file_too_large: "Fichier trop lourd (5 Mo au plus).",
  internal_error: "Erreur de notre côté.",
  reference: "Référence : {id}",
};

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });

describe("parseError", () => {
  it("reads the code, the message and the request number of the API's error", async () => {
    const error = await parseError(json(413, { error: { code: "file_too_large", message: "Too big", requestId: "r-1" } }));

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 413, code: "file_too_large", requestId: "r-1" });
  });

  it("reads the wait to respect from Retry-After", async () => {
    const error = await parseError(json(429, { error: { code: "rate_limited", message: "Slow down" } }, { "retry-after": "17" }));

    expect(error.retryAfter).toBe(17);
  });

  it.each(["abc", "-3", ""])("ignores a Retry-After of %j", async (value) => {
    const error = await parseError(json(429, { error: { code: "rate_limited", message: "x" } }, { "retry-after": value }));

    expect(error.retryAfter).toBeUndefined();
  });

  it("names a body that is not ours by its status, and invents nothing", async () => {
    const error = await parseError(new Response("<html>Bad gateway</html>", { status: 502 }));

    expect(error).toMatchObject({ status: 502, code: "http_502" });
    expect(error.message).not.toContain("html");
  });
});

describe("describeError", () => {
  it("says it in the words of the page, from the code", () => {
    expect(describeError(new ApiError(413, "file_too_large", "x"), TEXTS)).toBe("Fichier trop lourd (5 Mo au plus).");
  });

  it("puts the wait in a request that was refused for going too fast", () => {
    expect(describeError(new ApiError(429, "rate_limited", "x", undefined, 17), TEXTS)).toBe("Trop de demandes : réessayez dans 17 s.");
  });

  it("falls back to the general message for a code it does not know", () => {
    expect(describeError(new ApiError(400, "something_new", "x"), TEXTS)).toBe("Une erreur est survenue.");
  });

  it("gives the request number of an error of ours, so that it can be found in the logs", () => {
    expect(describeError(new ApiError(500, "internal_error", "x", "r-9"), TEXTS)).toBe("Erreur de notre côté. Référence : r-9");
  });

  it("says the network is down when the call itself failed", () => {
    expect(describeError(new TypeError("Failed to fetch"), TEXTS)).toBe("Pas de connexion.");
  });

  it("never shows the text of an exception", () => {
    expect(describeError(new Error("ECONNREFUSED 10.0.0.5:8000 secret"), TEXTS)).toBe("Une erreur est survenue.");
  });
});
