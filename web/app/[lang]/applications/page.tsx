import { notFound } from "next/navigation";

import { AccountOnly } from "@/components/AccountOnly";
import { ApplicationsView } from "@/components/applications/ApplicationsView";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function Page({ params }: { params: Promise<{ lang: string }> }) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return (
    <AccountOnly lang={lang} next={`/${lang}/applications`} text={dict.applications.signInFirst} signUp={dict.auth.noAccount} signIn={dict.auth.signInTitle}>
      <ApplicationsView lang={lang} dict={dict.applications} errors={dict.errors} />
    </AccountOnly>
  );
}
