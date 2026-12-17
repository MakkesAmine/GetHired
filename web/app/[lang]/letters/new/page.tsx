import { notFound } from "next/navigation";

import { AccountOnly } from "@/components/AccountOnly";
import { LetterNew } from "@/components/letters/Letters";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

type Props = { params: Promise<{ lang: string }>; searchParams: Promise<Record<string, string | string[] | undefined>> };

const identifier = (value: string | string[] | undefined) =>
  typeof value === "string" && /^[A-Za-z0-9-]{1,64}$/.test(value) ? value : undefined;

export default async function Page({ params, searchParams }: Props) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const query = await searchParams;
  const cvId = identifier(query.cv);
  const offerId = identifier(query.offer);
  if (!cvId || !offerId) notFound();
  const dict = getDictionary(lang);
  return (
    <AccountOnly lang={lang} next={`/${lang}/letters/new?cv=${cvId}&offer=${offerId}`} text={dict.documents.signInFirst} signUp={dict.auth.noAccount} signIn={dict.auth.signInTitle}>
      <LetterNew lang={lang} cvId={cvId} offerId={offerId} dict={dict.letters} errors={dict.errors} />
    </AccountOnly>
  );
}
