"use client";

import { useSyncExternalStore } from "react";

import { recallWork } from "./storage";

const subscribe = (notify: () => void) => {
  addEventListener("storage", notify);
  return () => removeEventListener("storage", notify);
};

/** The CV this browser last worked on, or `null`. Nothing on the server, the real value once in the browser. */
export const useLastCv = (): string | null =>
  useSyncExternalStore(subscribe, () => recallWork()?.cvId ?? null, () => null);
