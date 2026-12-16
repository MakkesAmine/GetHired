import { describe, expect, it } from "vitest";

import { localeRedirect } from "./redirect";

describe("localeRedirect: every page lives under /fr or /en", () => {
  it.each([
    ["/fr", "fr,en;q=0.5"],
    ["/en/cv/123", "fr"],
    ["/fr/account", undefined],
  ])("%s already has a language: no redirect", (pathname, acceptLanguage) => {
    expect(localeRedirect(pathname, "", acceptLanguage, undefined)).toBeNull();
  });

  it("sends the root to the language the browser asks for", () => {
    expect(localeRedirect("/", "", "en-GB,en;q=0.8", undefined)).toBe("/en");
    expect(localeRedirect("/", "", "fr-FR,fr;q=0.9", undefined)).toBe("/fr");
    expect(localeRedirect("/", "", undefined, undefined)).toBe("/fr");
  });

  it("keeps the path and the query", () => {
    expect(localeRedirect("/cv/abc", "?x=1", "en", undefined)).toBe("/en/cv/abc?x=1");
  });

  it("prefers the language the person chose with the switch (cookie) to the one of the browser", () => {
    expect(localeRedirect("/", "", "en", "fr")).toBe("/fr");
    expect(localeRedirect("/", "", "fr", "en")).toBe("/en");
  });

  it("ignores a cookie that is not one of our languages", () => {
    expect(localeRedirect("/", "", "en", "de")).toBe("/en");
  });

  it("does not take /english or /frozen for a language", () => {
    expect(localeRedirect("/english", "", "fr", undefined)).toBe("/fr/english");
    expect(localeRedirect("/frozen", "", "fr", undefined)).toBe("/fr/frozen");
  });
});
