import { notFound } from "next/navigation";

import { AccountOnly } from "@/components/AccountOnly";
import { DocumentsView } from "@/components/documents/DocumentsView";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function Page({ params }: { params: Promise<{ lang: string }> }) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return (
    <AccountOnly lang={lang} next={`/${lang}/documents`} text={dict.documents.signInFirst} signUp={dict.auth.noAccount} signIn={dict.auth.signInTitle}>
      <DocumentsView lang={lang} dict={dict.documents} errors={dict.errors} />
    </AccountOnly>
  );
}
