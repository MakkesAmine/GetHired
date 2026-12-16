import { notFound } from "next/navigation";

import { Hero } from "@/components/home/Hero";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function Home({ params }: { params: Promise<{ lang: string }> }) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return <Hero lang={lang} dict={dict.home} errors={dict.errors} />;
}
