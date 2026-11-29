import { ImageResponse } from "next/og";

export const size = { width: 180, height: 180 };
export const contentType = "image/png";

/** Home-screen icon: the Lens mark on ink, same drawing as icon.svg. */
export default function AppleIcon() {
  const rays = [0, 30, 60, 90, 120, 150];
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", background: "#1e2a3a" }}>
        <svg width="180" height="180" viewBox="0 0 64 64">
          <g fill="none" strokeLinecap="round">
            {rays.map((r) => (
              <ellipse key={r} cx="27" cy="27" rx="12" ry="4.4" stroke="#b9a6f0" strokeWidth="1.6" transform={`rotate(${r} 27 27)`} />
            ))}
            <circle cx="27" cy="27" r="16.5" stroke="#eef2ec" strokeWidth="5" />
            <path d="M39.5 39.5 L52 52" stroke="#eef2ec" strokeWidth="7" />
          </g>
        </svg>
      </div>
    ),
    size,
  );
}
