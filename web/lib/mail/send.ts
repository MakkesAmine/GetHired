import nodemailer from "nodemailer";

export interface MailMessage {
  to: string;
  subject: string;
  text: string;
  html: string;
}

export interface MailConfig {
  /** `smtp://user:password@host:587`, from any service that speaks SMTP. */
  smtpUrl?: string;
  /** The sender, as the person will see it. */
  from?: string;
  production: boolean;
}

export function mailConfigFromEnv(env: Record<string, string | undefined> = process.env): MailConfig {
  return { smtpUrl: env.SMTP_URL || undefined, from: env.MAIL_FROM || undefined, production: env.NODE_ENV === "production" };
}

/** Why a message was not sent, in words safe to log: the codes, never the server's sentence, which can
 * quote the address of the person (Resend does). `EAUTH 535`: the key; `EENVELOPE 550`: the recipient. */
export function failureOf(error: unknown): string {
  if (!(error instanceof Error)) return "unknown error";
  const { code, responseCode } = error as Error & { code?: unknown; responseCode?: unknown };
  const parts = [typeof code === "string" ? code : error.name, typeof responseCode === "number" ? responseCode : ""];
  return parts.filter(Boolean).join(" ");
}

const LOOPBACK = new Set(["localhost", "127.0.0.1", "::1", "[::1]"]);

/** Sends one message. Without a server, in development the message is written in the console (so the
 * link can be followed); in production it fails, because a link must never end up in a log. */
export async function sendMail(message: MailMessage, config: MailConfig = mailConfigFromEnv()): Promise<void> {
  if (/[\r\n]/.test(message.to) || /[\r\n]/.test(message.subject)) {
    throw new Error("a line break is not allowed in the address or the subject");
  }
  if (!config.smtpUrl) {
    if (config.production) throw new Error("mail is not configured: set SMTP_URL and MAIL_FROM");
    console.info(`[mail, development only] to ${message.to}: ${message.subject}\n${message.text}`);
    return;
  }
  if (!config.from) throw new Error("MAIL_FROM is required when SMTP_URL is set");
  const url = new URL(config.smtpUrl);
  if (url.protocol !== "smtp:" && url.protocol !== "smtps:") throw new Error("SMTP_URL must start with smtp:// or smtps://");
  const secure = url.protocol === "smtps:";
  const transport = nodemailer.createTransport({
    host: url.hostname,
    port: Number(url.port) || (secure ? 465 : 587),
    secure,
    auth: url.username ? { user: decodeURIComponent(url.username), pass: decodeURIComponent(url.password) } : undefined,
    requireTLS: !secure && !LOOPBACK.has(url.hostname), // a link and a password never cross the network in the clear
    connectionTimeout: 10_000,
    greetingTimeout: 10_000,
    socketTimeout: 20_000,
  });
  try {
    await transport.sendMail({ from: config.from, to: message.to, subject: message.subject, text: message.text, html: message.html });
  } finally {
    transport.close();
  }
}
