import { useEffect, useRef, useState } from "react";

export default function App() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([]);
  const [isResponding, setIsResponding] = useState(false);

  const scrollRef = useRef(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, isResponding]);

  const sendMessage = async () => {
    const text = input.trim();
    if (!text || isResponding) return;

    const userMsg = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      citations: [],
    };

    // placeholder assistant message (we will stream into this)
    const assistantId = crypto.randomUUID();
    const assistantPlaceholder = {
      id: assistantId,
      role: "assistant",
      content: "",
      citations: [],
    };

    // IMPORTANT: build payload from the *current* messages + new user message
    const payloadMessages = [...messages, userMsg].map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    setInput("");
    setIsResponding(true);

    try {
      const response = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: payloadMessages }),
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status} ${response.statusText}`);
      }
      if (!response.body) {
        throw new Error("No response body for streaming");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();

      let buffer = "";
      let accumulated = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        // SSE events are separated by a blank line, but your backend sends:
        // "data: <json>\n\n"
        // We'll process line-by-line and only react to "data: " lines.
        let newlineIndex = buffer.indexOf("\n");
        while (newlineIndex !== -1) {
          const line = buffer.slice(0, newlineIndex).trimEnd();
          buffer = buffer.slice(newlineIndex + 1);

          // ignore comments/empty lines
          if (!line) {
            newlineIndex = buffer.indexOf("\n");
            continue;
          }

          if (line.startsWith("data: ")) {
            const jsonStr = line.slice(6);

            let data;
            try {
              data = JSON.parse(jsonStr);
            } catch {
              newlineIndex = buffer.indexOf("\n");
              continue;
            }

            // 1) streaming token chunk
            if (data.type === "message") {
              accumulated += data.content ?? "";
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, content: accumulated } : m
                )
              );
            }

            // 2) completed message
            else if (data.type === "completed_message") {
              accumulated = data.content ?? accumulated;
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, content: accumulated } : m
                )
              );
            }

            // 3) citations event
            else if (data.type === "citations") {
              const citations = Array.isArray(data.content) ? data.content : [];
              console.log("citations:", citations);

              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, citations } : m
                )
              );
            }

            // 4) stream end
            else if (data.type === "stream_end") {
              setIsResponding(false);
            }
          }

          newlineIndex = buffer.indexOf("\n");
        }
      }
    } catch (err) {
      console.error(err);

      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? { ...m, content: `Error: ${err?.message || "Unknown error"}` }
            : m
        )
      );
      setIsResponding(false);
    } finally {
      setIsResponding(false);
    }
  };

  return (
    <div
      style={{
        maxWidth: 900,
        margin: "24px auto",
        padding: "0 12px",
        fontFamily: "Arial, sans-serif",
      }}
    >
      <h1 style={{ marginBottom: 10 }}>My Chatbot (RAG Streaming + Citations)</h1>

      <div
        style={{
          border: "1px solid #ddd",
          borderRadius: 12,
          padding: 12,
          minHeight: 360,
          background: "#fafafa",
        }}
      >
        {messages.map((m) => (
          <div
            key={m.id}
            style={{
              margin: "10px 0",
              padding: "10px 12px",
              borderRadius: 10,
              background: m.role === "user" ? "#e8f2ff" : "#fff",
              border: "1px solid #eee",
            }}
          >
            <div style={{ fontWeight: 700, marginBottom: 6 }}>
              {m.role === "user" ? "You" : "Assistant"}
            </div>

            <div style={{ whiteSpace: "pre-wrap" }}>{m.content}</div>

            {/* Render citations if present */}
            {m.role === "assistant" &&
              Array.isArray(m.citations) &&
              m.citations.length > 0 && (
                <div
                  style={{
                    marginTop: 10,
                    paddingTop: 10,
                    borderTop: "1px dashed #ddd",
                    fontSize: 13,
                  }}
                >
                  <div style={{ fontWeight: 700, marginBottom: 6 }}>
                    Citations
                  </div>
                  <ul style={{ margin: 0, paddingLeft: 18 }}>
                    {m.citations.map((c, idx) => (
                      <li
                        key={`${c.source || "src"}-${c.title || "title"}-${idx}`}
                        style={{ marginBottom: 4 }}
                      >
                        <span>{c.title || "Untitled"}</span>
                        {" — "}
                        <span style={{ color: "#555" }}>
                          {c.source || "unknown"}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
          </div>
        ))}

        {isResponding && (
          <div style={{ color: "#666", fontStyle: "italic", marginTop: 8 }}>
            Assistant is typing...
          </div>
        )}

        <div ref={scrollRef} />
      </div>

      <div style={{ marginTop: 12, display: "flex", gap: 8 }}>
        <input
          style={{
            flex: 1,
            padding: 10,
            borderRadius: 10,
            border: "1px solid #ccc",
          }}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type your message..."
          onKeyDown={(e) => e.key === "Enter" && sendMessage()}
          disabled={isResponding}
        />
        <button
          onClick={sendMessage}
          disabled={isResponding}
          style={{
            padding: "10px 16px",
            borderRadius: 10,
            cursor: isResponding ? "not-allowed" : "pointer",
          }}
        >
          Send
        </button>
      </div>
    </div>
  );
}
