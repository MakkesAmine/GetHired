import { describe, expect, it } from "vitest";

import { buildCsp, securityHeaders } from "./csp";

const directive = (csp: string, name: string) =>
  csp.split(";").map((part) => part.trim()).find((part) => part.startsWith(name + " "));

describe("buildCsp", () => {
  const csp = buildCsp({ nonce: "abc12345", development: false });

  it("lets only our own scripts and the ones that carry the nonce run, and no inline script", () => {
    expect(directive(csp, "script-src")).toBe("script-src 'self' 'nonce-abc12345' 'strict-dynamic'");
    expect(csp).not.toMatch(/script-src[^;]*'unsafe-inline'/);
    expect(csp).not.toMatch(/script-src[^;]*'unsafe-eval'/);
  });

  it("keeps styles to the nonce, and allows only the style attributes that React writes", () => {
    expect(directive(csp, "style-src-elem")).toBe("style-src-elem 'self' 'nonce-abc12345'");
    expect(directive(csp, "style-src-attr")).toBe("style-src-attr 'unsafe-inline'");
  });

  it("shuts everything else", () => {
    expect(directive(csp, "default-src")).toBe("default-src 'self'");
    expect(directive(csp, "object-src")).toBe("object-src 'none'");
    expect(directive(csp, "base-uri")).toBe("base-uri 'none'");
    expect(directive(csp, "frame-ancestors")).toBe("frame-ancestors 'none'");
    expect(directive(csp, "form-action")).toBe("form-action 'self'");
    expect(directive(csp, "connect-src")).toBe("connect-src 'self'");
    expect(directive(csp, "img-src")).toBe("img-src 'self' data: blob:");
  });

  it("allows inline styles (for hot reload) in development only", () => {
    const dev = buildCsp({ nonce: "nonce1234", development: true });

    expect(directive(dev, "style-src-elem")).toBe("style-src-elem 'self' 'unsafe-inline'");
    expect(csp).not.toMatch(/style-src(-elem)? [^;]*'unsafe-inline'/);
  });

  it("allows eval and the reload socket in development only", () => {
    const dev = buildCsp({ nonce: "nonce1234", development: true });

    expect(directive(dev, "script-src")).toContain("'unsafe-eval'");
    expect(directive(dev, "connect-src")).toContain("ws:");
    expect(csp).not.toContain("ws:");
  });

  it("refuses a nonce that could break out of the header", () => {
    expect(() => buildCsp({ nonce: "a'; script-src *", development: false })).toThrow(/nonce/);
    expect(() => buildCsp({ nonce: "", development: false })).toThrow(/nonce/);
  });
});

describe("securityHeaders", () => {
  it("adds the headers that every page needs", () => {
    const headers = securityHeaders({ nonce: "abc12345", development: false });

    expect(headers["x-content-type-options"]).toBe("nosniff");
    expect(headers["referrer-policy"]).toBe("strict-origin-when-cross-origin");
    expect(headers["permissions-policy"]).toBe("camera=(), microphone=(), geolocation=(), payment=()");
    expect(headers["content-security-policy"]).toContain("nonce-abc12345");
    expect(headers["strict-transport-security"]).toBe("max-age=63072000; includeSubDomains");
  });

  it("does not pin HTTPS in development: localhost is plain http", () => {
    expect(securityHeaders({ nonce: "nonce1234", development: true })["strict-transport-security"]).toBeUndefined();
  });
});
