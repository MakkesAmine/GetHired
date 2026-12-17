import { notFound } from "next/navigation";

import { AccountOnly } from "@/components/AccountOnly";
import { DashboardView } from "@/components/dashboard/DashboardView";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function Page({ params }: { params: Promise<{ lang: string }> }) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return (
    <AccountOnly lang={lang} next={`/${lang}/dashboard`} text={dict.applications.signInFirst} signUp={dict.auth.noAccount} signIn={dict.auth.signInTitle}>
      <DashboardView lang={lang} dict={dict.dashboard} applications={dict.applications} errors={dict.errors} />
    </AccountOnly>
  );
}
