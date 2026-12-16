import { notFound } from "next/navigation";

import { AccountView } from "@/components/account/AccountView";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function AccountPage({ params }: { params: Promise<{ lang: string }> }) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return <AccountView lang={lang} dict={dict.account} auth={dict.auth} errors={dict.errors} />;
}
