import { notFound } from "next/navigation";

import { ResetForm } from "@/components/auth/AuthForms";
import { isLocale } from "@/lib/i18n/config";
import { getDictionary } from "@/lib/i18n/dictionaries";

type Props = {
  params: Promise<{ lang: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

const first = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

export default async function Page({ params, searchParams }: Props) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const query = await searchParams;
  const texts = getDictionary(lang).auth;
  return <ResetForm lang={lang} texts={texts} token={first(query.token) ?? null} failed={Boolean(first(query.error))} />;
}
