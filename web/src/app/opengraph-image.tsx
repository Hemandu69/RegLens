import { ImageResponse } from "next/og";

export const alt = "RegLens: ask what the RBI directions actually say";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

/** The site's link preview: the headline and the promise, on the paper colour. */
export default function Image() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", background: "#eef2ec", padding: 72, color: "#1e2a3a", borderTop: "14px solid #5a3e9e" }}>
        <div style={{ display: "flex", fontSize: 34, fontWeight: 800, color: "#5a3e9e" }}>RegLens</div>
        <div style={{ display: "flex", marginTop: 40, fontSize: 84, fontWeight: 800, lineHeight: 1.02, letterSpacing: -3 }}>
          Ask what the RBI directions actually say.
        </div>
        <div style={{ display: "flex", marginTop: "auto", fontSize: 32, color: "#4a5668" }}>
          Every line of the answer cites the paragraph it came from, dated.
        </div>
      </div>
    ),
    size,
  );
}
