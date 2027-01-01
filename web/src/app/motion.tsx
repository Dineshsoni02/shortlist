"use client";

import { MotionConfig } from "motion/react";

/** One place that makes every animation respect the system's reduced-motion setting. */
export function Motion({ children }: { children: React.ReactNode }) {
  return (
    <MotionConfig reducedMotion="user" transition={{ duration: 0.2 }}>
      {children}
    </MotionConfig>
  );
}
