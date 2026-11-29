/*
  Guilloche: the engraved line patterns of banknotes and stamp paper, which say "this is
  genuine". Generated from math, not copied: each ring is a hypotrochoid (the path of a pen
  on a wheel rolling inside another wheel), the same curves rose-engine lathes cut.
*/

type Ring = { R: number; r: number; d: number; turn?: number; opacity?: number; width?: number };

function gcd(a: number, b: number): number {
  return b === 0 ? a : gcd(b, a % b);
}

/** Closed hypotrochoid as an SVG path, centred on (cx, cy), scaled to `size`. */
function hypotrochoid(ring: Ring, cx: number, cy: number, size: number): string {
  const { R, r, d, turn = 0 } = ring;
  const loops = r / gcd(R, r); // revolutions until the curve closes
  const steps = Math.min(2400, 360 * loops);
  const k = (R - r) / r;
  const scale = size / (R - r + d);
  const cos0 = Math.cos(turn);
  const sin0 = Math.sin(turn);
  let path = "";
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * 2 * Math.PI * loops;
    const x = (R - r) * Math.cos(t) + d * Math.cos(k * t);
    const y = (R - r) * Math.sin(t) - d * Math.sin(k * t);
    const px = cx + scale * (x * cos0 - y * sin0);
    const py = cy + scale * (x * sin0 + y * cos0);
    path += `${i === 0 ? "M" : "L"}${px.toFixed(2)} ${py.toFixed(2)}`;
  }
  return path + "Z";
}

// lobes = R / gcd(R, r), loops = r / gcd(R, r). Banknote guilloche is many fine, close lines;
// two outer rings with slightly different reach make the moire shimmer seen on notes.
const ROSETTE: Ring[] = [
  { R: 96, r: 34, d: 46, opacity: 0.5, width: 0.75 }, // 48 lobes
  { R: 96, r: 34, d: 41, turn: 0.033, opacity: 0.4, width: 0.65 },
  { R: 84, r: 30, d: 30, turn: 0.11, opacity: 0.38, width: 0.65 }, // 14 lobes
  { R: 63, r: 24, d: 21, opacity: 0.7, width: 0.8 }, // 21 lobes, violet band
  { R: 45, r: 16, d: 12, turn: 0.2, opacity: 0.5, width: 0.6 }, // 45 lobes
  { R: 24, r: 9, d: 6, opacity: 0.75, width: 0.75 }, // 8 lobes
];

/** The hero rosette. `engrave` plays the one-time drawing animation. */
export function Rosette({
  size = 520,
  engrave = false,
  className = "",
}: {
  size?: number;
  engrave?: boolean;
  className?: string;
}) {
  const c = size / 2;
  return (
    <svg
      viewBox={`0 0 ${size} ${size}`}
      className={`${engrave ? "engrave" : ""} ${className}`}
      aria-hidden="true"
      focusable="false"
    >
      <circle cx={c} cy={c} r={c - 4} fill="none" stroke="var(--guilloche)" strokeOpacity={0.25} strokeWidth={0.6} />
      <circle cx={c} cy={c} r={c - 10} fill="none" stroke="var(--guilloche)" strokeOpacity={0.18} strokeWidth={0.4} />
      <g>
        {ROSETTE.map((ring, i) => (
          <path
            key={i}
            d={hypotrochoid(ring, c, c, c - 14)}
            fill="none"
            stroke={i === 3 ? "var(--stamp)" : "var(--guilloche)"}
            strokeOpacity={ring.opacity}
            strokeWidth={ring.width}
          />
        ))}
      </g>
    </svg>
  );
}

/** A small rosette for marks and spinners. */
export function Seal({ size = 40, className = "" }: { size?: number; className?: string }) {
  const c = size / 2;
  return (
    <svg viewBox={`0 0 ${size} ${size}`} className={className} aria-hidden="true" focusable="false">
      <path
        d={hypotrochoid({ R: 15, r: 6, d: 5 }, c, c, c - 2)}
        fill="none"
        stroke="currentColor"
        strokeWidth={Math.max(0.6, size / 60)}
      />
      <path
        d={hypotrochoid({ R: 8, r: 3, d: 2.5, turn: 0.3 }, c, c, c * 0.45)}
        fill="none"
        stroke="currentColor"
        strokeWidth={Math.max(0.5, size / 80)}
        strokeOpacity={0.7}
      />
    </svg>
  );
}

/** Banknote-edge waves: a band of interfering sine lines, for section edges. */
export function WaveBand({ className = "" }: { className?: string }) {
  const width = 1200;
  const height = 64;
  const lines = Array.from({ length: 9 }, (_, i) => {
    let d = "";
    for (let x = 0; x <= width; x += 6) {
      const y =
        height / 2 +
        Math.sin(x / 38 + i * 0.7) * (10 + i * 1.6) * Math.cos(x / 210 - i * 0.3) +
        (i - 4) * 2.2;
      d += `${x === 0 ? "M" : "L"}${x} ${y.toFixed(2)}`;
    }
    return d;
  });
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      className={className}
      aria-hidden="true"
      focusable="false"
    >
      {lines.map((d, i) => (
        <path
          key={i}
          d={d}
          fill="none"
          stroke={i % 3 === 1 ? "var(--stamp)" : "var(--guilloche)"}
          strokeOpacity={0.22}
          strokeWidth={0.6}
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </svg>
  );
}

/**
 * A franking postmark for the weekly digest: double ring, the words set round the edge,
 * the week in the middle, and a guilloche wave cancel beside it. Inked like the stamps.
 */
export function Postmark({ top, bottom, className = "" }: { top: string; bottom: string; className?: string }) {
  return (
    <svg viewBox="0 0 260 170" className={`inked ${className}`} role="img" aria-label={`${top} ${bottom}`}>
      <defs>
        <path id="pm-arc" d="M 30 85 A 55 55 0 1 1 140 85 A 55 55 0 1 1 30 85" />
      </defs>
      <g fill="none" stroke="currentColor">
        <circle cx="85" cy="85" r="72" strokeWidth="2.4" />
        <circle cx="85" cy="85" r="66" strokeWidth="1" />
        <circle cx="85" cy="85" r="40" strokeWidth="1" />
        {[0, 1, 2, 3, 4].map((i) => (
          <path
            key={i}
            strokeWidth="1.6"
            d={`M 168 ${50 + i * 17} q 11 -9 22 0 t 22 0 t 22 0 t 22 0`}
          />
        ))}
      </g>
      <text fill="currentColor" fontSize="11.5" fontWeight="700" letterSpacing="2.2">
        <textPath href="#pm-arc" startOffset="2%">
          REGLENS WEEKLY · RBI RULES DIGEST ·
        </textPath>
      </text>
      <text x="85" y="82" textAnchor="middle" fill="currentColor" fontSize="15" fontWeight="800">
        {top}
      </text>
      <text x="85" y="100" textAnchor="middle" fill="currentColor" fontSize="12" fontWeight="600">
        {bottom}
      </text>
    </svg>
  );
}
