"use client";

import { LazyMotion, MotionConfig } from "motion/react";
import type { ReactNode } from "react";

import { ToastProvider } from "./Toasts";

const loadFeatures = () => import("./motion-features").then((module) => module.default);

/** Animation for the whole site. `reducedMotion="user"` switches off movement (not opacity) for the people
 * whose system asks for less: the engine does it everywhere at once, so no screen has to remember. */
export function Providers({ children, nonce }: { children: ReactNode; nonce?: string }) {
  return (
    // The nonce lets the engine write its own `<style>` under the content security policy of the page.
    <MotionConfig reducedMotion="user" nonce={nonce}>
      <LazyMotion features={loadFeatures} strict>
        <ToastProvider>{children}</ToastProvider>
      </LazyMotion>
    </MotionConfig>
  );
}
