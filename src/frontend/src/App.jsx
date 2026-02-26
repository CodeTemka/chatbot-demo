import { useEffect, useRef, useState } from "react";
import "./App.css";

const STORAGE_USER_KEY = "chatbot_demo_public_user_id";
const DEFAULT_FAILURE_MESSAGE = "Something went wrong while generating a response. Please try again.";
const RETRIEVAL_WARNING_MESSAGE = "Knowledge base is unavailable right now. Responses may use model knowledge only.";

const createSafeId = (prefix) => {
  const entropy =
    typeof crypto !== "undefined" && crypto.randomUUID
      ? crypto.randomUUID().replace(/-/g, "")
      : `${Date.now().toString(16)}${Math.random().toString(16).slice(2)}`;

  return `${prefix}-${entropy.slice(0, 14)}`;
};

const getOrCreateBrowserUserId = () => {
  if (typeof window === "undefined" || !window.localStorage) {
    return createSafeId("anon");
  }

  const existing = window.localStorage.getItem(STORAGE_USER_KEY);
  if (existing && existing.trim()) {
    return existing;
  }

  const generated = createSafeId("anon");
  window.localStorage.setItem(STORAGE_USER_KEY, generated);
  return generated;
};

export default function App() {
  const [userId] = useState(() => getOrCreateBrowserUserId());
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [conversationId, setConversationId] = useState("");
  const [isResponding, setIsResponding] = useState(false);
  const [isRagEnabled, setIsRagEnabled] = useState(false);
  const [serviceStatus, setServiceStatus] = useState("checking");
  const [note, setNote] = useState("");
  const [errorBanner, setErrorBanner] = useState("");
  const streamAbortRef = useRef(null);

  const withUserHeaders = (base = {}) => ({
    ...base,
    "X-User-Id": userId,
  });

  useEffect(() => {
    const loadConfig = async () => {
      try {
        const response = await fetch("/chat-config", {
          headers: withUserHeaders(),
        });
        if (!response.ok) {
          setServiceStatus("degraded");
          return;
        }

        const payload = await response.json();
        setIsRagEnabled(Boolean(payload.rag_available));
        setServiceStatus("online");
      } catch {
        setServiceStatus("degraded");
      }
    };

    loadConfig();

    return () => {
      if (streamAbortRef.current) {
        streamAbortRef.current.abort();
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const beginNewChat = async () => {
    const previousConversationId = conversationId;
    setConversationId("");
    setMessages([]);
    setNote("");
    setErrorBanner("");

    if (!previousConversationId) {
      return;
    }

    try {
      await fetch("/chat/reset", {
        method: "POST",
        headers: withUserHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ conversation_id: previousConversationId }),
      });
    } catch {
      // Keep this silent in the public UI; local state has already been reset.
    }
  };

  const stopResponse = () => {
    if (streamAbortRef.current) {
      streamAbortRef.current.abort();
    }
  };

  const sendMessage = async () => {
    const text = input.trim();
    if (!text || isResponding) {
      return;
    }

    const userMessage = {
      id: createSafeId("user"),
      role: "user",
      content: text,
      citations: [],
      ragUsed: false,
    };

    const assistantId = createSafeId("assistant");
    const assistantPlaceholder = {
      id: assistantId,
      role: "assistant",
      content: "",
      citations: [],
      ragUsed: false,
    };

    setMessages((prev) => [...prev, userMessage, assistantPlaceholder]);
    setInput("");
    setIsResponding(true);
    setErrorBanner("");
    setNote("");

    const controller = new AbortController();
    streamAbortRef.current = controller;

    try {
      const response = await fetch("/chat", {
        method: "POST",
        headers: withUserHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          conversation_id: conversationId || undefined,
          messages: [{ role: "user", content: text }],
        }),
        signal: controller.signal,
      });

      if (!response.ok) {
        if (response.status === 401 || response.status === 403) {
          throw new Error("You are not authorized to use this chatbot.");
        }
        throw new Error(DEFAULT_FAILURE_MESSAGE);
      }

      if (!response.body) {
        throw new Error(DEFAULT_FAILURE_MESSAGE);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let accumulated = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }

        buffer += decoder.decode(value, { stream: true });
        let boundary = buffer.indexOf("\n");

        while (boundary !== -1) {
          const line = buffer.slice(0, boundary).trim();
          buffer = buffer.slice(boundary + 1);

          if (line.startsWith("data: ")) {
            const raw = line.slice(6);

            let event = null;
            try {
              event = JSON.parse(raw);
            } catch {
              boundary = buffer.indexOf("\n");
              continue;
            }

            if (event.type === "conversation_id") {
              setConversationId(String(event.content || ""));
            } else if (event.type === "message") {
              accumulated += String(event.content || "");
              setMessages((prev) =>
                prev.map((entry) =>
                  entry.id === assistantId ? { ...entry, content: accumulated } : entry
                )
              );
            } else if (event.type === "completed_message") {
              accumulated = String(event.content || accumulated);
              setMessages((prev) =>
                prev.map((entry) =>
                  entry.id === assistantId ? { ...entry, content: accumulated } : entry
                )
              );
            } else if (event.type === "citations") {
              const citations = Array.isArray(event.content) ? event.content : [];
              setMessages((prev) =>
                prev.map((entry) =>
                  entry.id === assistantId ? { ...entry, citations } : entry
                )
              );
            } else if (event.type === "rag_used") {
              setMessages((prev) =>
                prev.map((entry) =>
                  entry.id === assistantId ? { ...entry, ragUsed: Boolean(event.content) } : entry
                )
              );
            } else if (event.type === "rag_warning") {
              setNote(RETRIEVAL_WARNING_MESSAGE);
            }
          }

          boundary = buffer.indexOf("\n");
        }
      }
    } catch (error) {
      if (error?.name === "AbortError") {
        setMessages((prev) =>
          prev.map((entry) =>
            entry.id === assistantId
              ? {
                  ...entry,
                  content: entry.content ? `${entry.content}\n\n[Response stopped]` : "[Response stopped]",
                }
              : entry
          )
        );
      } else {
        const message = error?.message || DEFAULT_FAILURE_MESSAGE;
        setErrorBanner(message);
        setMessages((prev) =>
          prev.map((entry) =>
            entry.id === assistantId
              ? { ...entry, content: message }
              : entry
          )
        );
      }
    } finally {
      streamAbortRef.current = null;
      setIsResponding(false);
    }
  };

  const statusLabel =
    serviceStatus === "online"
      ? "Assistant online"
      : serviceStatus === "degraded"
        ? "Assistant degraded"
        : "Checking service";

  return (
    <div className="page">
      <div className="shape shape-left" />
      <div className="shape shape-right" />
      <main className="chat-shell">
        <header className="hero">
          <p className="eyebrow">Chatbot Demo</p>
          <h1>Ask questions, get clear answers</h1>
          <p className="subtitle">
            Built for simple public use with streaming responses and optional source citations.
          </p>
          <div className="pill-row">
            <span className={`pill ${serviceStatus === "online" ? "ok" : "warn"}`}>{statusLabel}</span>
            <span className="pill soft">{isRagEnabled ? "Knowledge base on" : "Knowledge base off"}</span>
            <span className="pill soft">Private browser session id</span>
          </div>
        </header>

        <section className="privacy-note">
          Avoid sharing secrets or personal data. Internal diagnostics are hidden in this public view.
        </section>

        {note ? <section className="notice">{note}</section> : null}
        {errorBanner ? <section className="error-banner">{errorBanner}</section> : null}

        <section className="thread" aria-live="polite">
          {messages.length === 0 ? (
            <div className="empty-state">
              <h2>Start a conversation</h2>
              <p>Try: "What can you help with?" or ask about your indexed content.</p>
            </div>
          ) : (
            messages.map((message) => (
              <article key={message.id} className={`message message-${message.role}`}>
                <div className="message-role">{message.role === "user" ? "You" : "Assistant"}</div>
                <div className="message-content">{message.content}</div>
                {message.role === "assistant" && Array.isArray(message.citations) && message.citations.length > 0 ? (
                  <ul className="citation-list">
                    {message.citations.map((citation, index) => (
                      <li
                        key={`${citation.source || "source"}-${citation.title || "title"}-${index}`}
                        className="citation-item"
                      >
                        <span className="citation-title">{citation.title || "Untitled"}</span>
                        <span className="citation-source">{citation.source || "Unknown source"}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </article>
            ))
          )}
          {isResponding ? <div className="typing-indicator">Assistant is typing...</div> : null}
        </section>

        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            sendMessage();
          }}
        >
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                sendMessage();
              }
            }}
            className="composer-input"
            placeholder="Type your message..."
            disabled={isResponding}
            rows={3}
          />

          <div className="composer-actions">
            <button type="button" className="button muted" onClick={beginNewChat} disabled={isResponding}>
              New chat
            </button>
            <div className="action-right">
              <button type="button" className="button muted" onClick={stopResponse} disabled={!isResponding}>
                Stop
              </button>
              <button type="submit" className="button primary" disabled={isResponding || !input.trim()}>
                Send
              </button>
            </div>
          </div>
        </form>
      </main>
    </div>
  );
}
