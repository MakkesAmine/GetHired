import { describe, expect, it } from "vitest";

import { composeMail, localeFromUrl } from "./templates";

const LINK = "https://gethired.example/api/auth/verify-email?token=abc.def&callbackURL=%2Ffr%2Fcv%2F123";

describe("localeFromUrl: the language of the page where the person was", () => {
  it.each([
    ["https://x.example/api/auth/verify-email?token=t&callbackURL=%2Fen%2Fcv%2F1", "en"],
    ["https://x.example/api/auth/verify-email?token=t&callbackURL=%2Ffr%2Fcv%2F1", "fr"],
    ["https://x.example/api/auth/reset-password/t?callbackURL=https%3A%2F%2Fx.example%2Fen%2Freset-password", "en"],
  ])("%s -> %s", (url, expected) => {
    expect(localeFromUrl(url)).toBe(expected);
  });

  it.each([
    "https://x.example/api/auth/verify-email?token=t",
    "https://x.example/api/auth/verify-email?token=t&callbackURL=%2Fde%2Fcv",
    "https://x.example/api/auth/verify-email?token=t&callbackURL=",
    "not a url",
  ])("falls back to French for %s", (url) => {
    expect(localeFromUrl(url)).toBe("fr");
  });
});

describe("composeMail", () => {
  it("says that an account already exists, without speaking of a link that expires", () => {
    const fr = composeMail("exists", "fr", "https://gethired.example/fr/signin");

    expect(fr.subject).toBe("Vous avez déjà un compte GetHired");
    expect(fr.text).toContain("https://gethired.example/fr/signin");
    expect(fr.text).not.toContain("une heure");
    expect(fr.html).not.toContain("une heure");
  });

  it("writes the verification message in each language, with the link in both the text and the page", () => {
    const fr = composeMail("verify", "fr", LINK);
    const en = composeMail("verify", "en", LINK);

    expect(fr.subject).toMatch(/Confirmez/);
    expect(en.subject).toMatch(/Confirm/);
    for (const mail of [fr, en]) {
      expect(mail.text).toContain(LINK);
      expect(mail.html).toContain(LINK.replaceAll("&", "&amp;"));
    }
  });

  it("writes the reset message, and says the link lasts an hour", () => {
    const mail = composeMail("reset", "fr", LINK);

    expect(mail.subject).toMatch(/mot de passe/i);
    expect(mail.text).toMatch(/une heure/);
    expect(composeMail("reset", "en", LINK).text).toMatch(/one hour/);
  });

  it("tells the person what to do if it was not them", () => {
    expect(composeMail("verify", "fr", LINK).text).toMatch(/ignorez ce message/i);
    expect(composeMail("reset", "en", LINK).text).toMatch(/ignore this message/i);
  });

  it("escapes what it puts in the page, so that a link cannot break out of it", () => {
    const hostile = 'https://x.example/?a="><script>alert(1)</script>';

    const mail = composeMail("verify", "en", hostile);

    expect(mail.html).not.toContain("<script>");
    expect(mail.html).toContain("&quot;&gt;&lt;script&gt;");
  });

  it("never names the person: only the link is personal", () => {
    expect(JSON.stringify(composeMail("verify", "fr", LINK))).not.toMatch(/@/);
  });
});
