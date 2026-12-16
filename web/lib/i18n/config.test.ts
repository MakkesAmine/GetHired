import { describe, expect, it } from "vitest";

import { defaultLocale, isLocale, negotiateLocale } from "./config";

describe("negotiateLocale", () => {
  it.each([
    ["en-US,en;q=0.9,fr;q=0.8", "en"],
    ["fr-CH, fr;q=0.9, en;q=0.8", "fr"],
    ["en;q=0.5, fr;q=0.7", "fr"],
    ["EN", "en"],
    ["en;q=0, fr", "fr"],
    ["de, en;q=0.4", "en"],
  ])("%s -> %s", (header, expected) => {
    expect(negotiateLocale(header)).toBe(expected);
  });

  it.each([null, undefined, "", "*", "de", "q=1", ";;;", "fr;q=abc,,,"])(
    "falls back to the default for %j",
    (header) => {
      expect(negotiateLocale(header)).toBe(defaultLocale);
    },
  );

  it("never throws on an absurdly long header", () => {
    expect(negotiateLocale("x,".repeat(50_000))).toBe(defaultLocale);
  });
});

describe("isLocale", () => {
  it("accepts only the two languages of the site", () => {
    expect(isLocale("fr")).toBe(true);
    expect(isLocale("en")).toBe(true);
    expect(isLocale("de")).toBe(false);
    expect(isLocale("FR")).toBe(false);
    expect(isLocale("")).toBe(false);
  });
});
