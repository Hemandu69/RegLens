"use client";

import { useEffect, useRef } from "react";

const fmt = (n: number) => n.toLocaleString("en-IN");

/**
 * A figure that counts up from zero the first time it scrolls into view. The real number
 * is rendered on the server (so it's right without JavaScript or with reduced motion);
 * the animation only rewrites the text while it runs.
 */
export function CountUp({ value, duration = 1400 }: { value: number; duration?: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const rect = el.getBoundingClientRect();
    if (rect.top < window.innerHeight) return; // already on screen: don't make it jump
    el.textContent = fmt(0);
    let frame = 0;
    const io = new IntersectionObserver(
      ([e]) => {
        if (!e.isIntersecting) return;
        io.disconnect();
        const start = performance.now();
        const tick = (now: number) => {
          const t = Math.min(1, (now - start) / duration);
          el.textContent = fmt(Math.round(value * (1 - Math.pow(1 - t, 3))));
          if (t < 1) frame = requestAnimationFrame(tick);
        };
        frame = requestAnimationFrame(tick);
      },
      { threshold: 0.4 },
    );
    io.observe(el);
    return () => {
      io.disconnect();
      cancelAnimationFrame(frame);
      el.textContent = fmt(value);
    };
  }, [value, duration]);
  return (
    <span ref={ref} className="figures tabular-nums">
      {fmt(value)}
    </span>
  );
}
