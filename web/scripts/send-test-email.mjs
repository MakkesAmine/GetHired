// Sends one test message with the settings of web/.env.local, to the address you give.
//
//   node scripts/send-test-email.mjs you@example.com
//
// Prints only whether it worked (never the password).
import { readFileSync } from "node:fs";

import nodemailer from "nodemailer";

const [to, envFile = new URL("../.env.local", import.meta.url)] = process.argv.slice(2);
if (!to || !to.includes("@")) {
  console.error("Give the address to send the test to: node scripts/send-test-email.mjs you@example.com");
  process.exit(2);
}

const settings = Object.fromEntries(
  readFileSync(envFile, "utf8")
    .split(/\r?\n/)
    .filter((line) => line && !line.startsWith("#") && line.includes("="))
    .map((line) => [line.slice(0, line.indexOf("=")).trim(), line.slice(line.indexOf("=") + 1).trim()]),
);
const { SMTP_URL: smtpUrl, MAIL_FROM: from } = settings;
if (!smtpUrl || !from) {
  console.error("SMTP_URL and MAIL_FROM are not both set in web/.env.local: run scripts\\set_email.ps1 first.");
  process.exit(2);
}

const url = new URL(smtpUrl);
const secure = url.protocol === "smtps:";
const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
const transport = nodemailer.createTransport({
  host: url.hostname,
  port: Number(url.port) || (secure ? 465 : 587),
  secure,
  auth: url.username ? { user: decodeURIComponent(url.username), pass: decodeURIComponent(url.password) } : undefined,
  requireTLS: !secure && !local,
  connectionTimeout: 10_000,
});

try {
  await transport.sendMail({ from, to, subject: "GetHired: test", text: "The e-mail service of GetHired works." });
  console.log(`Sent to ${to} through ${url.hostname}. Check the inbox (and the spam folder).`);
} catch (error) {
  // The message of the server says why (wrong password, refused sender); it holds no secret.
  console.error(`Not sent: ${error.code ?? ""} ${error.responseCode ?? ""} ${error.message.split("\n")[0]}`);
  const hint = [
    [error.code === "EAUTH", "The key or password is refused: run scripts\\set_email.ps1 again (with -Resend for Resend)."],
    [/testing emails|own email/i.test(error.message), "No domain verified in Resend: only the address of your Resend account can receive."],
    [/domain is not verified/i.test(error.message), "The sender's domain is not verified in Resend: keep onboarding@resend.dev, or verify it."],
    [error.code === "ETIMEDOUT" || error.code === "ESOCKET", "The server could not be reached: check the connection, or a firewall on port 465."],
  ].find(([is]) => is);
  if (hint) console.error(hint[1]);
  process.exitCode = 1;
} finally {
  transport.close();
}
