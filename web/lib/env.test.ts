import { describe, expect, it } from "vitest";

import { webEnv } from "./env";

const good = {
  AUTH_SECRET: "a".repeat(40),
  BETTER_AUTH_SECRET: "b".repeat(40),
  AUTH_DATABASE_URL: "postgres://127.0.0.1:5434/gethired",
};

describe("webEnv", () => {
  it("reads what the server needs, with local defaults for the rest", () => {
    expect(webEnv(good)).toEqual({
      apiUrl: "http://127.0.0.1:8000",
      siteUrl: "http://localhost:3000",
      authSecret: good.AUTH_SECRET,
      betterAuthSecret: good.BETTER_AUTH_SECRET,
      databaseUrl: good.AUTH_DATABASE_URL,
      trustProxyHeaders: false,
      gatewayTimeoutSeconds: 60,
    });
  });

  it("takes the addresses and the proxy trust from the environment", () => {
    const env = webEnv({ ...good, API_URL: "https://api.example/", SITE_URL: "https://gethired.example/", TRUST_PROXY_HEADERS: "true" });

    expect(env).toMatchObject({ apiUrl: "https://api.example", siteUrl: "https://gethired.example", trustProxyHeaders: true });
  });

  it("trusts the proxy only when it is asked in so many words", () => {
    expect(webEnv({ ...good, TRUST_PROXY_HEADERS: "1" }).trustProxyHeaders).toBe(false);
    expect(webEnv({ ...good, TRUST_PROXY_HEADERS: "TRUE" }).trustProxyHeaders).toBe(false);
  });

  it.each(["AUTH_SECRET", "BETTER_AUTH_SECRET", "AUTH_DATABASE_URL"])("names %s when it is missing", (name) => {
    expect(() => webEnv({ ...good, [name]: undefined })).toThrow(name);
  });

  it.each(["AUTH_SECRET", "BETTER_AUTH_SECRET"])("refuses a %s that is too short to be a secret", (name) => {
    expect(() => webEnv({ ...good, [name]: "short" })).toThrow(/32/);
  });

  it("never puts a secret in the message of its error", () => {
    expect(() => webEnv({ ...good, AUTH_SECRET: "tiny-secret-value" })).toThrow(expect.not.stringContaining("tiny-secret-value") as never);
  });

  it("refuses an address that is not http or https", () => {
    expect(() => webEnv({ ...good, API_URL: "file:///etc/passwd" })).toThrow(/API_URL/);
    expect(() => webEnv({ ...good, SITE_URL: "javascript:alert(1)" })).toThrow(/SITE_URL/);
  });

  it("lets a slow server wait longer than a minute, within what the platform allows", () => {
    expect(webEnv({ ...good, GATEWAY_TIMEOUT_SECONDS: "150" }).gatewayTimeoutSeconds).toBe(150);
  });

  it.each(["abc", "0", "5", "301", "-3", "1e3"])("refuses a gateway timeout of %s", (value) => {
    expect(() => webEnv({ ...good, GATEWAY_TIMEOUT_SECONDS: value })).toThrow(/GATEWAY_TIMEOUT_SECONDS/);
  });
});
