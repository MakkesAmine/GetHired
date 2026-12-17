import { notFound } from "next/navigation";

import { AccountOnly } from "@/components/AccountOnly";
import { ApplicationNew } from "@/components/applications/ApplicationForm";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

type Props = { params: Promise<{ lang: string }>; searchParams: Promise<Record<string, string | string[] | undefined>> };

export default async function Page({ params, searchParams }: Props) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const { match } = await searchParams;
  const matchId = typeof match === "string" ? match : undefined;
  const dict = getDictionary(lang);
  return (
    <AccountOnly lang={lang} next={`/${lang}/applications/new${matchId ? `?match=${matchId}` : ""}`} text={dict.applications.signInFirst} signUp={dict.auth.noAccount} signIn={dict.auth.signInTitle}>
      <ApplicationNew lang={lang} dict={dict.applications} errors={dict.errors} matchId={matchId} />
    </AccountOnly>
  );
}
