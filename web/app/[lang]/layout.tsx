import Link from "next/link";
import "@fontsource-variable/big-shoulders/index.css";
import "@fontsource-variable/hanken-grotesk/index.css";
import "../globals.css";

import type { Metadata } from "next";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { Header } from "@/components/Header";
import { Providers } from "@/components/Providers";
import { isLocale, locales } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

type Props = { children: ReactNode; params: Promise<{ lang: string }> };

export async function generateMetadata({ params }: Pick<Props, "params">): Promise<Metadata> {
  const { lang } = await params;
  if (!isLocale(lang)) return {};
  const { meta } = getDictionary(lang);
  return {
    title: meta.title,
    description: meta.description,
    alternates: { languages: Object.fromEntries(locales.map((locale) => [locale, `/${locale}`])) },
  };
}

// Before the page is drawn: the theme of the person (kept, or the system's), so that it never flashes.
const THEME_SCRIPT = `try{var t=localStorage.getItem("theme");if(t!=="light"&&t!=="dark"){t=matchMedia("(prefers-color-scheme: light)").matches?"light":"dark"}document.documentElement.dataset.theme=t}catch(e){}`;

export default async function LangLayout({ children, params }: Props) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  const nonce = (await headers()).get("x-nonce") ?? undefined;

  return (
    <html lang={lang} data-theme="dark" suppressHydrationWarning>
      <head>
        <meta name="color-scheme" content="dark light" />
        <script nonce={nonce} dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        <div className="bg" aria-hidden="true">
          <i className="glow g1" />
          <i className="glow g2" />
          <i className="grid" />
        </div>
        <a className="skip" href="#content">
          {dict.nav.skip}
        </a>
        <Providers nonce={nonce}>
          <Header lang={lang} dict={dict.nav} />
          <main id="content">{children}</main>
          <footer className="foot">
            {dict.footer.note} <Link href={`/${lang}/privacy`}>{dict.footer.privacy}</Link>
          </footer>
        </Providers>
      </body>
    </html>
  );
}
