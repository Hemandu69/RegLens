import { ImageResponse } from "next/og";

import { getShared } from "./data";

export const alt = "A cited answer from RegLens";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

/** Link preview: the question, the first line of the answer and the paragraph it cites. */
export default async function Image({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const shared = await getShared(token, false);
  const question = shared?.question ?? "RegLens";
  const claim = shared?.claims[0];
  const para = claim ? shared?.sources.find((s) => s.label === claim.sources[0])?.para_no : null;
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", background: "#eef2ec", padding: 64, color: "#1e2a3a", borderTop: "14px solid #5a3e9e" }}>
        <div style={{ display: "flex", fontSize: 30, fontWeight: 800, color: "#5a3e9e" }}>RegLens</div>
        <div style={{ display: "flex", marginTop: 36, fontSize: 58, fontWeight: 800, lineHeight: 1.1, letterSpacing: -1.5 }}>
          {question.length > 110 ? `${question.slice(0, 107)}…` : question}
        </div>
        {claim && (
          <div style={{ display: "flex", marginTop: 34, fontSize: 32, lineHeight: 1.4, color: "#4a5668" }}>
            {claim.text.length > 170 ? `${claim.text.slice(0, 167)}…` : claim.text}
          </div>
        )}
        <div style={{ display: "flex", marginTop: "auto", alignItems: "center", fontSize: 26, color: "#7b8794" }}>
          {para && (
            <span style={{ display: "flex", marginRight: 20, padding: "6px 16px", borderRadius: 10, background: "#e6e0f5", color: "#5a3e9e", fontWeight: 700 }}>
              ¶ {para}
            </span>
          )}
          Every line cites the RBI paragraph it came from
        </div>
      </div>
    ),
    size,
  );
}
