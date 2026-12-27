import SourceReferences from "./SourceReferences";

export default function ChatMessage({ message }) {
  const isUser = message.role === "user";
  const statusClass =
    !isUser && (message.status === "not_found" || message.status === "blocked")
      ? message.status.replace("_", "-")
      : "";

  return (
    <div className={`message-row ${isUser ? "user" : "assistant"} ${statusClass}`}>
      <div className="message-meta">
        <span>{isUser ? "You" : "FinBase Assistant"}</span>
        {!isUser && message.status === "not_found" && (
          <span className="badge not_found">Not in documents</span>
        )}
        {!isUser && message.status === "blocked" && (
          <span className="badge blocked">Blocked</span>
        )}
        {!isUser && message.status === "answered" && message.confidence && message.confidence !== "none" && (
          <span className={`badge ${message.confidence}`}>
            {message.confidence} match
          </span>
        )}
      </div>

      <div className="message-bubble">{message.content}</div>

      {!isUser && message.tables && message.tables.length > 0 && (
        <>
          {message.tables.map((tbl, idx) => (
            <div key={`${tbl.source_id}-${idx}`} className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    {tbl.columns.map((col, ci) => (
                      <th key={ci}>{col}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {tbl.rows.map((row, ri) => (
                    <tr key={ri}>
                      {row.map((cell, ci) => (
                        <td key={ci}>{cell}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </>
      )}

      {!isUser && <SourceReferences sources={message.sources} />}
    </div>
  );
}
