import type { AddressInfo } from "node:net";

import { simpleParser, type ParsedMail } from "mailparser";
import { SMTPServer } from "smtp-server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { failureOf, sendMail } from "./send";

let server: SMTPServer;
let received: ParsedMail[];
let smtpUrl: string;

beforeEach(async () => {
  received = [];
  server = new SMTPServer({
    authOptional: true,
    disabledCommands: ["STARTTLS", "AUTH"],
    onData(stream, _session, done) {
      simpleParser(stream).then((mail) => {
        received.push(mail);
        done();
      }, done);
    },
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  smtpUrl = `smtp://127.0.0.1:${(server.server.address() as AddressInfo).port}`;
});

afterEach(async () => {
  vi.restoreAllMocks();
  await new Promise<void>((resolve) => server.close(() => resolve()));
});

const message = { to: "camille@example.com", subject: "Confirmez votre adresse", text: "Bonjour\nhttps://x.example/a", html: "<p>Bonjour</p>" };

describe("sendMail", () => {
  it("delivers a real message to the SMTP server it is configured with", async () => {
    await sendMail(message, { smtpUrl, from: "GetHired <no-reply@example.com>", production: true });

    expect(received).toHaveLength(1);
    const [mail] = received;
    expect(mail?.subject).toBe(message.subject);
    expect(mail?.text?.trim()).toBe(message.text);
    expect(mail?.html).toBe(message.html);
    expect(mail?.from?.value).toEqual([{ name: "GetHired", address: "no-reply@example.com" }]);
    expect(mail?.to).toMatchObject({ text: "camille@example.com" });
  });

  it("keeps a long link in one piece", async () => {
    const link = "https://gethired.example/api/auth/verify-email?token=" + "a".repeat(400) + "&callbackURL=%2Ffr%2Fcv";

    await sendMail({ ...message, text: link }, { smtpUrl, from: "no-reply@example.com", production: true });

    expect(received[0]?.text?.trim()).toBe(link);
  });

  it.each([
    ["the address", { to: "a@example.com\r\nBcc: spy@example.com" }],
    ["the subject", { subject: "Hi\r\nBcc: spy@example.com" }],
  ])("refuses a line break in %s (nobody can add a recipient)", async (_name, bad) => {
    await expect(sendMail({ ...message, ...bad }, { smtpUrl, from: "no-reply@example.com", production: true })).rejects.toThrow(/line break/);
    expect(received).toHaveLength(0);
  });

  it("needs a sender once a server is set", async () => {
    await expect(sendMail(message, { smtpUrl, production: true })).rejects.toThrow(/MAIL_FROM/);
  });

  it("in development without a server, writes the message in the console instead of failing", async () => {
    const info = vi.spyOn(console, "info").mockImplementation(() => {});

    await sendMail(message, { production: false });

    expect(info).toHaveBeenCalledWith(expect.stringContaining(message.text));
    expect(received).toHaveLength(0);
  });

  it("in production without a server, fails: a link never goes to a log", async () => {
    const info = vi.spyOn(console, "info").mockImplementation(() => {});

    await expect(sendMail(message, { production: true })).rejects.toThrow(/not configured/);
    expect(info).not.toHaveBeenCalled();
  });

  it("fails clearly when the server cannot be reached", async () => {
    await expect(
      sendMail(message, { smtpUrl: "smtp://127.0.0.1:1", from: "no-reply@example.com", production: true }),
    ).rejects.toThrow();
  });
});


describe("failureOf: what may be written in a log when a message was not sent", () => {
  it("gives the codes, never the words of the server (they can hold an address)", () => {
    const refused = Object.assign(new Error("550 camille@example.com is not allowed"), { code: "EENVELOPE", responseCode: 550 });

    expect(failureOf(refused)).toBe("EENVELOPE 550");
  });

  it("falls back to the kind of error", () => {
    expect(failureOf(new TypeError("x"))).toBe("TypeError");
    expect(failureOf("something")).toBe("unknown error");
  });
});
