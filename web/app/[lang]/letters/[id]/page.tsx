import { notFound } from "next/navigation";

import { AccountOnly } from "@/components/AccountOnly";
import { LetterView } from "@/components/letters/Letters";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function Page({ params }: { params: Promise<{ lang: string; id: string }> }) {
  const { lang, id } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return (
    <AccountOnly lang={lang} next={`/${lang}/letters/${id}`} text={dict.documents.signInFirst} signUp={dict.auth.noAccount} signIn={dict.auth.signInTitle}>
      <LetterView lang={lang} id={id} dict={dict.letters} errors={dict.errors} />
    </AccountOnly>
  );
}
