import { describe, expect, it } from "vitest";

import { safeNext } from "./next";

describe("safeNext: where to go after signing in, never off the site", () => {
  it.each([
    ["/fr/cv/abc", "fr", "/fr/cv/abc"],
    ["/en/cv/abc/offer", "en", "/en/cv/abc/offer"],
    ["/fr", "fr", "/fr"],
    ["/fr/cv/abc?x=1", "fr", "/fr/cv/abc?x=1"],
  ])("keeps %s", (value, lang, expected) => {
    expect(safeNext(value, lang as "fr" | "en")).toBe(expected);
  });

  it.each([
    "https://evil.example/fr/cv",
    "//evil.example/fr",
    "/\\evil.example",
    "/en/cv/abc", // another language than the page's
    "/fr/../../etc",
    "/frozen",
    "javascript:alert(1)",
    "fr/cv/abc",
    "",
    "/fr/cv/a\nb",
    "/fr/" + "x".repeat(300),
  ])("falls back to the home page for %j", (value) => {
    expect(safeNext(value, "fr")).toBe("/fr");
  });

  it.each([null, undefined])("falls back for %s", (value) => {
    expect(safeNext(value, "en")).toBe("/en");
  });
});
