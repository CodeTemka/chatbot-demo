import { useState } from "react";

export default function App() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([]);
  const [isResponding, setIsResponding] = useState(false);

  const sendMessage = async () => {
    const text = input.trim();
    if (!text || isResponding) return;

    const userMsg = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      citations: [],
    };

    // Add user message + placeholder assistant message
    const assistantId = crypto.randomUUID();
    const assistantPlaceholder = {
      id: assistantId,
      role: "assistant",
      content: "",
      citations: [],
    };

    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    setInput("");
    setIsResponding(true);

    try {
      const payload = {
        messages: [...messages, userMsg].map((m) => ({
          role: m.role,
          content: m.content,
        })),
      };

      const response = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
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

        // process stream line-by-line
        let boundary = buffer.indexOf("\n");
        while (boundary !== -1) {
          const line = buffer.slice(0, boundary).trim();
          buffer = buffer.slice(boundary + 1);

          if (line.startsWith("data: ")) {
            const jsonStr = line.slice(6);

            let data;
            try {
              data = JSON.parse(jsonStr);
            } catch {
              boundary = buffer.indexOf("\n");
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

          boundary = buffer.indexOf("\n");
        }
      }
    } catch (err) {
      console.error(err);

      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? { ...m, content: `Error: ${err.message || "Unknown error"}` }
            : m
        )
      );
      setIsResponding(false);
    } finally {
      setIsResponding(false);
    }
  };

  return (
    <div style={{ maxWidth: 850, margin: "24px auto", fontFamily: "Arial, sans-serif" }}>
      <h1>My Chatbot (Streaming + Citations)</h1>

      <div
        style={{
          border: "1px solid #ddd",
          borderRadius: 10,
          padding: 12,
          minHeight: 320,
          background: "#fafafa",
        }}
      >
        {messages.map((m) => (
          <div
            key={m.id}
            style={{
              margin: "10px 0",
              padding: "10px 12px",
              borderRadius: 8,
              background: m.role === "user" ? "#e8f2ff" : "#fff",
              border: "1px solid #eee",
            }}
          >
            <div style={{ fontWeight: 700, marginBottom: 6 }}>
              {m.role === "user" ? "You" : "Assistant"}
            </div>

            <div style={{ whiteSpace: "pre-wrap" }}>{m.content}</div>

            {/* Render citations if present */}
            {m.role === "assistant" && Array.isArray(m.citations) && m.citations.length > 0 && (
              <div style={{ marginTop: 10, fontSize: 13 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>Citations</div>
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {m.citations.map((c, idx) => (
                    <li key={`${c.source || "src"}-${c.title || "title"}-${idx}`}>
                      <span>{c.title || "Untitled"}</span>
                      {" — "}
                      <span style={{ color: "#555" }}>{c.source || "unknown"}</span>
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
      </div>

      <div style={{ marginTop: 12, display: "flex", gap: 8 }}>
        <input
          style={{ flex: 1, padding: 10, borderRadius: 8, border: "1px solid #ccc" }}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type your message..."
          onKeyDown={(e) => e.key === "Enter" && sendMessage()}
          disabled={isResponding}
        />
        <button
          onClick={sendMessage}
          disabled={isResponding}
          style={{ padding: "10px 16px", borderRadius: 8, cursor: "pointer" }}
        >
          Send
        </button>
      </div>
    </div>
  );
}
