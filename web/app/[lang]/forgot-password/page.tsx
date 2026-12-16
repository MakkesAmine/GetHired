import { notFound } from "next/navigation";

import { ForgotForm } from "@/components/auth/AuthForms";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function Page({ params }: { params: Promise<{ lang: string }> }) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  return <ForgotForm lang={lang} texts={getDictionary(lang).auth} />;
}
