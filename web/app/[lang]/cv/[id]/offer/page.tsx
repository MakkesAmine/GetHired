import { notFound } from "next/navigation";

import { OfferForm } from "@/components/offer/OfferForm";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function OfferPage({ params }: { params: Promise<{ lang: string; id: string }> }) {
  const { lang, id } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return <OfferForm lang={lang} cvId={id} dict={dict.offer} errors={dict.errors} />;
}
