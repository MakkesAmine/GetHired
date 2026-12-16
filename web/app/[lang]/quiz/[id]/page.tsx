import { notFound } from "next/navigation";

import { QuizView } from "@/components/quiz/QuizView";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function QuizPage({ params }: { params: Promise<{ lang: string; id: string }> }) {
  const { lang, id } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return <QuizView lang={lang} id={id} dict={dict.quiz} errors={dict.errors} />;
}
