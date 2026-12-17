import { notFound } from "next/navigation";

import { AccountOnly } from "@/components/AccountOnly";
import { ResumeEditor } from "@/components/resumes/ResumeEditor";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function Page({ params }: { params: Promise<{ lang: string }> }) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return (
    <AccountOnly lang={lang} next={`/${lang}/resumes/new`} text={dict.documents.signInFirst} signUp={dict.auth.noAccount} signIn={dict.auth.signInTitle}>
      <ResumeEditor lang={lang} dict={dict.resumes} errors={dict.errors} reasons={dict.letters.reasons} />
    </AccountOnly>
  );
}
