import { useState } from "react";

export default function ChatInput({ onSend, isLoading }) {
  const [text, setText] = useState("");

  function handleSubmit(e) {
    e.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || isLoading) return;
    onSend(trimmed);
    setText("");
  }

  return (
    <footer className="input-bar">
      <form className="input-form" onSubmit={handleSubmit}>
        <input
          type="text"
          className="chat-input"
          placeholder="Ask your question..."
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={isLoading}
          maxLength={1000}
          aria-label="Customer question"
        />
        <button
          type="submit"
          className="btn-send"
          disabled={isLoading || !text.trim()}
        >
          Send
        </button>
      </form>
      <p className="input-hint">
        Grounded in FinBase policy PDFs. Do not enter sensitive personal data like passwords or card CVVs.
      </p>
    </footer>
  );
}
