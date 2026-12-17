import { notFound } from "next/navigation";

import { MatchView } from "@/components/match/MatchView";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

export default async function MatchPage({ params }: { params: Promise<{ lang: string; id: string; matchId: string }> }) {
  const { lang, id, matchId } = await params;
  if (!isLocale(lang)) notFound();
  const dict = getDictionary(lang);
  return <MatchView lang={lang} cvId={id} matchId={matchId} dict={dict.match} home={dict.home} cv={dict.cv} errors={dict.errors} letters={dict.letters} />;
}
