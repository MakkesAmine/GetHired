import { defaultLocale, isLocale, type Locale } from "@/lib/i18n/config";

export type MailKind = "verify" | "reset";

export interface Composed {
  subject: string;
  text: string;
  html: string;
}

/** The language of the page where the person was, read from the page the link will bring them back to
 * (`callbackURL`, which we set ourselves and which starts with `/fr` or `/en`). */
export function localeFromUrl(url: string): Locale {
  try {
    const callback = new URL(url).searchParams.get("callbackURL");
    if (!callback) return defaultLocale;
    const first = new URL(callback, "http://localhost").pathname.split("/")[1] ?? "";
    return isLocale(first) ? first : defaultLocale;
  } catch {
    return defaultLocale;
  }
}

const WORDS = {
  fr: {
    verify: {
      subject: "Confirmez votre adresse e-mail",
      intro: "Pour activer votre compte GetHired, confirmez votre adresse e-mail.",
      action: "Confirmer mon adresse",
    },
    reset: {
      subject: "Réinitialisez votre mot de passe",
      intro: "Vous avez demandé à changer votre mot de passe GetHired.",
      action: "Choisir un nouveau mot de passe",
    },
    hello: "Bonjour,",
    lasts: "Ce lien est valable une heure.",
    ignore: "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message : rien ne se passera.",
    fallback: "Si le bouton ne fonctionne pas, copiez cette adresse dans votre navigateur :",
  },
  en: {
    verify: {
      subject: "Confirm your email address",
      intro: "To activate your GetHired account, confirm your email address.",
      action: "Confirm my address",
    },
    reset: {
      subject: "Reset your password",
      intro: "You asked to change your GetHired password.",
      action: "Choose a new password",
    },
    hello: "Hello,",
    lasts: "This link is valid for one hour.",
    ignore: "If you did not ask for this, ignore this message: nothing will happen.",
    fallback: "If the button does not work, copy this address into your browser:",
  },
} as const;

const escapeHtml = (value: string) =>
  value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");

/** The message, as plain text and as a small page. Only the link is personal: the message names nobody. */
export function composeMail(kind: MailKind, locale: Locale, url: string): Composed {
  const words = WORDS[locale];
  const part = words[kind];
  const text = [words.hello, "", part.intro, url, "", words.lasts, words.ignore].join("\n");
  const link = escapeHtml(url);
  const html = `<!doctype html><html lang="${locale}"><body style="margin:0;padding:24px;background:#EDF1F4;font-family:Arial,Helvetica,sans-serif;color:#13202B">
<div style="max-width:520px;margin:0 auto;background:#ffffff;border-radius:16px;padding:32px">
<p style="margin:0 0 16px;font-size:22px;font-weight:700">GetHired</p>
<p style="margin:0 0 12px">${words.hello}</p>
<p style="margin:0 0 24px">${part.intro}</p>
<p style="margin:0 0 24px"><a href="${link}" style="display:inline-block;padding:14px 26px;border-radius:999px;background:#FFB000;color:#13202B;font-weight:700;text-decoration:none">${part.action}</a></p>
<p style="margin:0 0 8px;color:#475664;font-size:14px">${words.lasts} ${words.ignore}</p>
<p style="margin:16px 0 4px;color:#475664;font-size:13px">${words.fallback}</p>
<p style="margin:0;font-size:13px;word-break:break-all"><a href="${link}" style="color:#13202B">${link}</a></p>
</div></body></html>`;
  return { subject: part.subject, text, html };
}
