import { useEffect, useState } from "react";
import ChatInput from "./components/ChatInput";
import ChatWindow from "./components/ChatWindow";
import ErrorMessage from "./components/ErrorMessage";
import Header from "./components/Header";
import { checkHealth, sendChatMessage } from "./services/api";

export default function App() {
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [isOnline, setIsOnline] = useState(true);

  useEffect(() => {
    checkHealth()
      .then((data) => setIsOnline(data.status === "ok"))
      .catch(() => setIsOnline(false));
  }, []);

  async function handleSend(question) {
    const trimmed = question.trim();
    if (!trimmed) {
      setError("Please enter a question.");
      return;
    }

    setError("");
    const userMsg = {
      id: `u-${Date.now()}`,
      role: "user",
      content: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setIsLoading(true);

    try {
      const data = await sendChatMessage({
        message: trimmed,
        conversationId,
      });
      if (data.conversation_id) {
        setConversationId(data.conversation_id);
      }
      const assistantMsg = {
        id: `a-${Date.now()}`,
        role: "assistant",
        status: data.status,
        content: data.answer,
        confidence: data.confidence,
        topScore: data.top_score,
        tables: data.tables || [],
        sources: data.sources || [],
      };
      setMessages((prev) => [...prev, assistantMsg]);
      setIsOnline(true);
    } catch (err) {
      setError(err.message || "Something went wrong. Please try again.");
    } finally {
      setIsLoading(false);
    }
  }

  function handleReset() {
    setMessages([]);
    setConversationId(null);
    setError("");
  }

  return (
    <div className="app-shell">
      <Header
        isOnline={isOnline}
        onReset={handleReset}
        hasMessages={messages.length > 0}
      />
      <ChatWindow
        messages={messages}
        isLoading={isLoading}
        onSelectSuggestion={handleSend}
      />
      <ErrorMessage message={error} onDismiss={() => setError("")} />
      <ChatInput onSend={handleSend} isLoading={isLoading} />
    </div>
  );
}
