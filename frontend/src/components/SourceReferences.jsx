import { useState } from "react";

export default function SourceReferences({ sources }) {
  const [selectedId, setSelectedId] = useState(null);

  if (!sources || sources.length === 0) return null;

  const active = sources.find((s) => s.id === selectedId) || null;

  return (
    <div className="sources-wrap">
      <span className="sources-label">Sources</span>
      <div className="source-cards">
        {sources.map((src) => (
          <button
            key={src.id}
            type="button"
            className="source-card"
            onClick={() => setSelectedId(selectedId === src.id ? null : src.id)}
            title="Click to inspect source details"
          >
            <strong>{src.id}</strong> · {src.file} (p.{src.page})
          </button>
        ))}
      </div>
      {active && (
        <div className="source-detail">
          <strong>{active.section}</strong> · Page {active.page}
          {active.policy_codes ? ` · Codes: ${active.policy_codes}` : ""}
          {typeof active.score === "number" && active.score > 0
            ? ` · Match: ${(active.score * 100).toFixed(0)}%`
            : " · Keyword match"}
        </div>
      )}
    </div>
  );
}
