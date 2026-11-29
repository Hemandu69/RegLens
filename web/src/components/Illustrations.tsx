/*
  Drawn in the same ink-line style as the engraving: the RegLens mascot (a magnifying glass
  whose lens is a guilloche rosette), and the tied government file.
*/

const INK = "var(--ink)";
const BUFF = "#e6d6a8"; // the khaki-buff of Indian office file covers
const BUFF_DEEP = "#cdb983";

type Mood = "curious" | "reading" | "puzzled";

/** "Lens", the mascot. Purely decorative: always aria-hidden. */
export function LensMascot({ mood = "curious", className = "" }: { mood?: Mood; className?: string }) {
  const eyes = {
    curious: { lx: 46, ly: 52, rx: 70, ry: 52, px: 1.6, py: -1.6 },
    reading: { lx: 46, ly: 56, rx: 70, ry: 56, px: -1.2, py: 2.2 },
    puzzled: { lx: 46, ly: 55, rx: 70, ry: 53, px: 0, py: 0 },
  }[mood];
  return (
    <svg viewBox="0 0 132 150" className={className} aria-hidden="true" focusable="false">
      {/* handle */}
      <g transform="rotate(42 92 104)">
        <rect x="84" y="88" width="16" height="52" rx="7" fill={BUFF} stroke={INK} strokeWidth="3" />
        <path d="M86 104h12M86 112h12M86 120h12" stroke={BUFF_DEEP} strokeWidth="2" />
      </g>
      {/* lens */}
      <circle cx="58" cy="58" r="44" fill="var(--sheet)" stroke={INK} strokeWidth="5" />
      <circle cx="58" cy="58" r="37" fill="none" stroke="var(--guilloche)" strokeOpacity="0.35" strokeWidth="0.8" />
      {Array.from({ length: 12 }, (_, i) => (
        <ellipse
          key={i}
          cx="58"
          cy="58"
          rx="34"
          ry="13"
          fill="none"
          stroke="var(--guilloche)"
          strokeOpacity="0.16"
          strokeWidth="0.7"
          transform={`rotate(${i * 15} 58 58)`}
        />
      ))}
      <path d="M30 34 A36 36 0 0 1 52 22" fill="none" stroke="#ffffff" strokeWidth="4" strokeLinecap="round" opacity="0.9" />
      {/* face */}
      <ellipse cx={eyes.lx} cy={eyes.ly} rx="6" ry="7.5" fill="#fff" stroke={INK} strokeWidth="2" />
      <ellipse cx={eyes.rx} cy={eyes.ry} rx="6" ry="7.5" fill="#fff" stroke={INK} strokeWidth="2" />
      <circle cx={eyes.lx + eyes.px} cy={eyes.ly + eyes.py} r="3" fill={INK} />
      <circle cx={eyes.rx + eyes.px} cy={eyes.ry + eyes.py} r="3" fill={INK} />
      {mood === "puzzled" ? (
        <>
          <path d="M38 40q8-6 15-1" fill="none" stroke={INK} strokeWidth="2.4" strokeLinecap="round" />
          <path d="M63 42q8 2 14 0" fill="none" stroke={INK} strokeWidth="2.4" strokeLinecap="round" />
          <path d="M48 76q5-4 10 0t10 0" fill="none" stroke={INK} strokeWidth="2.6" strokeLinecap="round" />
        </>
      ) : mood === "reading" ? (
        <>
          <path d="M39 44q7-3 14 0M63 44q7-3 14 0" fill="none" stroke={INK} strokeWidth="2.2" strokeLinecap="round" />
          <ellipse cx="58" cy="76" rx="3.4" ry="2.6" fill={INK} />
        </>
      ) : (
        <>
          <path d="M39 41q7-5 14-1M63 40q7-4 14 1" fill="none" stroke={INK} strokeWidth="2.2" strokeLinecap="round" />
          <path d="M47 72q11 10 22 0" fill="none" stroke={INK} strokeWidth="2.6" strokeLinecap="round" />
          <circle cx="40" cy="68" r="3.5" fill="var(--stamp)" opacity="0.18" />
          <circle cx="77" cy="68" r="3.5" fill="var(--stamp)" opacity="0.18" />
        </>
      )}
    </svg>
  );
}

/** A government file tied with red tape: the empty state. */
export function TiedFile({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 260 180" className={className} aria-hidden="true" focusable="false">
      {/* papers inside */}
      <rect x="40" y="28" width="168" height="124" rx="3" fill="var(--sheet)" stroke={INK} strokeWidth="2" transform="rotate(-3 124 90)" />
      <rect x="46" y="24" width="168" height="124" rx="3" fill="#fbfcf9" stroke={INK} strokeWidth="2" transform="rotate(2 130 86)" />
      {Array.from({ length: 6 }, (_, i) => (
        <path key={i} d={`M66 ${48 + i * 14}h${i % 2 ? 98 : 120}`} stroke="var(--ink-faint)" strokeOpacity="0.5" strokeWidth="2" strokeLinecap="round" transform="rotate(2 130 86)" />
      ))}
      {/* file cover */}
      <path d="M28 64h66l10-12h126a6 6 0 0 1 6 6v104a6 6 0 0 1-6 6H28a6 6 0 0 1-6-6V70a6 6 0 0 1 6-6z" fill={BUFF} stroke={INK} strokeWidth="2.5" />
      <path d="M36 82h196" stroke={BUFF_DEEP} strokeWidth="2" />
      <rect x="150" y="96" width="62" height="34" rx="2" fill="#f4ecd2" stroke={BUFF_DEEP} strokeWidth="1.6" />
      <path d="M158 106h46M158 114h32M158 122h40" stroke={BUFF_DEEP} strokeWidth="1.6" strokeLinecap="round" />
      {/* red tape */}
      <path d="M22 118h214" stroke="var(--redtape)" strokeWidth="5" />
      <path d="M118 64v104" stroke="var(--redtape)" strokeWidth="5" />
      <path d="M118 118c-18-16-30-10-26 0s22 6 26 0c4 6 22 10 26 0s-8-16-26 0z" fill="var(--redtape)" stroke="#7e1a20" strokeWidth="1.5" />
      <path d="M116 120l-10 22M120 120l12 20" stroke="var(--redtape)" strokeWidth="4" strokeLinecap="round" />
      {/* tag on a string */}
      <path d="M132 140c14 6 26 10 40 8" fill="none" stroke={INK} strokeWidth="1.4" />
      <path d="M172 140l26-6 6 18-26 6z" fill="#fbfcf9" stroke={INK} strokeWidth="2" />
      <circle cx="178" cy="146" r="2" fill={INK} />
    </svg>
  );
}

/** Logo glyph: a lens with a rosette in it. */
export function LensMark({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true" focusable="false">
      <path d="M21 21l7.5 7.5" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round" />
      <circle cx="13" cy="13" r="10" fill="none" stroke="currentColor" strokeWidth="2.6" />
      {Array.from({ length: 6 }, (_, i) => (
        <ellipse key={i} cx="13" cy="13" rx="7" ry="2.6" fill="none" stroke="var(--stamp)" strokeWidth="0.8" transform={`rotate(${i * 30} 13 13)`} />
      ))}
    </svg>
  );
}
