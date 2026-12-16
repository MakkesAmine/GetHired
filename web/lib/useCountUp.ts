"use client";

import { useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";

/** A number that climbs to its target (easing out), for the score. With reduced motion it is the target at once. */
export function useCountUp(target: number | null, duration = 1500): number {
  const reduce = useReducedMotion();
  const [value, setValue] = useState(0);
  useEffect(() => {
    if (target === null || reduce) return;
    const start = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      const k = Math.min(1, (now - start) / duration);
      setValue(Math.round(target * (1 - Math.pow(1 - k, 3))));
      if (k < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration, reduce]);
  if (target === null) return 0;
  return reduce ? target : value;
}
