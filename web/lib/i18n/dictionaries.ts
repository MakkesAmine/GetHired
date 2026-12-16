import en from "@/messages/en";
import fr, { type Dictionary } from "@/messages/fr";

import type { Locale } from "./config";

export type { Dictionary };

const dictionaries: Record<Locale, Dictionary> = { fr, en };

export const getDictionary = (locale: Locale): Dictionary => dictionaries[locale];
