import { notFound } from "next/navigation";

import { CvView } from "@/components/cv/CvView";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function CvPage({ params }: { params: Promise<{ lang: string; id: string }> }) {
  const { lang, id } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return <CvView lang={lang} id={id} dict={dict.cv} home={dict.home} errors={dict.errors} rewrite={dict.rewrite} resumes={dict.resumes} />;
}
