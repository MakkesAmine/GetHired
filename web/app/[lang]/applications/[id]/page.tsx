import { notFound } from "next/navigation";

import { AccountOnly } from "@/components/AccountOnly";
import { ApplicationDetail } from "@/components/applications/ApplicationForm";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function Page({ params }: { params: Promise<{ lang: string; id: string }> }) {
  const { lang, id } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return (
    <AccountOnly lang={lang} next={`/${lang}/applications/${id}`} text={dict.applications.signInFirst} signUp={dict.auth.noAccount} signIn={dict.auth.signInTitle}>
      <ApplicationDetail lang={lang} id={id} dict={dict.applications} errors={dict.errors} />
    </AccountOnly>
  );
}
