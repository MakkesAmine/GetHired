import { describe, expect, it } from "vitest";

import { locate, switchLocale } from "./steps";

describe("locate: which step of the path the person is on", () => {
  it.each([
    ["/fr", 1, undefined],
    ["/en/", 1, undefined],
    ["/fr/cv/abc", 1, "abc"],
    ["/fr/cv/abc/offer", 2, "abc"],
    ["/en/cv/abc/match/m-1", 3, "abc"],
    ["/fr/quiz/q-1", 4, undefined],
    ["/fr/signup", null, undefined],
    ["/fr/account", null, undefined],
    ["/xx", null, undefined],
  ])("%s", (pathname, step, cvId) => {
    expect(locate(pathname)).toEqual({ step, cvId });
  });
});

describe("switchLocale: the same page in the other language", () => {
  it("replaces the first segment and keeps the rest", () => {
    expect(switchLocale("/fr/cv/abc/offer", "en")).toBe("/en/cv/abc/offer");
    expect(switchLocale("/en", "fr")).toBe("/fr");
    expect(switchLocale("/", "en")).toBe("/en");
  });
});
