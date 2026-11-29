"use client";

import { useEffect } from "react";

/** Brings the cited paragraph into view once the document has rendered. */
export function ScrollToTarget({ id }: { id: string }) {
  useEffect(() => {
    const el = document.getElementById(id);
    if (!el) return;
    // Jump straight there: directions run to tens of thousands of pixels, and a smooth
    // scroll that long leaves the reader looking at the wrong paragraph for seconds.
    const centre = () => el.scrollIntoView({ behavior: "instant", block: "center" });
    centre();
    el.focus({ preventScroll: true });
    // Web fonts arriving late reflow everything above the target; centre it again once they land.
    let cancelled = false;
    void document.fonts.ready.then(() => {
      if (!cancelled) centre();
    });
    return () => {
      cancelled = true;
    };
  }, [id]);
  return null;
}
