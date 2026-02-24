import { PublicClientApplication } from "@azure/msal-browser";
import { useEffect, useRef, useState } from "react";

export default function App() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([]);
  const [isResponding, setIsResponding] = useState(false);
  const [conversationId, setConversationId] = useState("");
  const [userId, setUserId] = useState("demo-user");
  const [accessToken, setAccessToken] = useState("");
  const [authStatus, setAuthStatus] = useState("signed_out");
  const [signedInLabel, setSignedInLabel] = useState("");
  const msalAppRef = useRef(null);
  const streamAbortRef = useRef(null);

  const entraClientId = import.meta.env.VITE_ENTRA_CLIENT_ID || "";
  const entraTenantId = import.meta.env.VITE_ENTRA_TENANT_ID || "";
  const entraScope = import.meta.env.VITE_ENTRA_SCOPE || (entraClientId ? `api://${entraClientId}/access_as_user` : "");

  const [traceOnlyCurrentConversation, setTraceOnlyCurrentConversation] = useState(true);
  const [traces, setTraces] = useState([]);
  const [traceError, setTraceError] = useState("");
  const [conversations, setConversations] = useState([]);
  const [conversationsError, setConversationsError] = useState("");

  const [chatConfig, setChatConfig] = useState({
    chat_model: "(loading)",
    rag_available: false,
    chat_history_turns: 8,
    server_sessions: false,
    retrieval_mode: "hybrid",
    retrieval_top_k: 5,
    auth_required: false,
    auth_mode: "dev",
    assistant_style: "balanced",
  });

  const [runtimeControls, setRuntimeControls] = useState({
    retrieval_mode: "hybrid",
    top_k: 5,
    history_turns: 8,
    assistant_style: "balanced",
  });

  const [systemStatus, setSystemStatus] = useState({
    ready: null,
    checks: {},
    issues: [],
    error: "",
  });

  const readJsonResponse = async (res) => {
    const text = await res.text();
    if (!text.trim()) {
      return {};
    }
    try {
      return JSON.parse(text);
    } catch {
      const preview = text.slice(0, 120).replace(/\s+/g, " ").trim();
      throw new Error(`Expected JSON response but got: ${preview}`);
    }
  };

  useEffect(() => {
    msalAppRef.current = null;
  }, [entraClientId, entraTenantId]);

  useEffect(() => {
    return () => {
      if (streamAbortRef.current) {
        streamAbortRef.current.abort();
      }
    };
  }, []);

  const getMsalApp = () => {
    if (msalAppRef.current) {
      return msalAppRef.current;
    }
    if (!entraClientId || !entraTenantId) {
      return null;
    }

    msalAppRef.current = new PublicClientApplication({
      auth: {
        clientId: entraClientId,
        authority: `https://login.microsoftonline.com/${entraTenantId}`,
        redirectUri: window.location.origin,
      },
      cache: {
        cacheLocation: "localStorage",
      },
    });
    return msalAppRef.current;
  };

  const loadTraces = async ({ onlyCurrentConversation = traceOnlyCurrentConversation, conversation = conversationId } = {}) => {
    try {
      const params = new URLSearchParams({ limit: "20" });
      if (onlyCurrentConversation && conversation) {
        params.set("conversation_id", conversation);
      }

      const res = await fetch(`/traces?${params.toString()}`, {
        headers: withAuthHeaders(),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} ${res.statusText}`);
      }

      const data = await res.json();
      setTraces(Array.isArray(data.items) ? data.items : []);
      setTraceError("");
    } catch (err) {
      setTraceError(err.message || "Could not load traces");
      setTraces([]);
    }
  };


  const loadConversations = async () => {
    try {
      const res = await fetch("/conversations?limit=40", {
        headers: withAuthHeaders(),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} ${res.statusText}`);
      }

      const data = await readJsonResponse(res);
      setConversations(Array.isArray(data.items) ? data.items : []);
      setConversationsError("");
    } catch (err) {
      setConversationsError(err.message || "Could not load conversations");
      setConversations([]);
    }
  };


  const withAuthHeaders = (base = {}) => {
    if (accessToken.trim()) {
      return {
        ...base,
        Authorization: `Bearer ${accessToken.trim()}`,
      };
    }

    return {
      ...base,
      "X-User-Id": userId || "anonymous",
    };
  };

  const loadSystemStatus = async () => {
    try {
      const res = await fetch("/ready", {
        headers: withAuthHeaders(),
      });

      const data = await readJsonResponse(res);
      setSystemStatus({
        ready: Boolean(data.ready),
        checks: data.checks || {},
        issues: Array.isArray(data.issues) ? data.issues : [],
        error: "",
      });
    } catch (err) {
      setSystemStatus({
        ready: null,
        checks: {},
        issues: [],
        error: err.message || "Could not load /ready diagnostics",
      });
    }
  };

  useEffect(() => {
    const loadConfig = async () => {
      try {
        const res = await fetch("/chat-config", {
          headers: withAuthHeaders(),
        });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status} ${res.statusText}`);
        }
        const data = await res.json();
        const config = {
          chat_model: data.chat_model ?? "unknown",
          rag_available: Boolean(data.rag_available),
          chat_history_turns: Number(data.chat_history_turns ?? 8),
          server_sessions: Boolean(data.server_sessions),
          retrieval_mode: String(data.retrieval_mode || "hybrid"),
          retrieval_top_k: Number(data.retrieval_top_k ?? 5),
          auth_required: Boolean(data.auth_required),
          auth_mode: String(data.auth_mode || "dev"),
          assistant_style: String(data.assistant_style || "balanced"),
        };
        setChatConfig(config);
        setRuntimeControls({
          retrieval_mode: config.retrieval_mode,
          top_k: config.retrieval_top_k,
          history_turns: config.chat_history_turns,
          assistant_style: config.assistant_style,
        });

        try {
          const meRes = await fetch("/me", { headers: withAuthHeaders() });
          if (meRes.ok) {
            const me = await meRes.json();
            if (me.user_id) {
              setUserId(String(me.user_id));
            }
          }
        } catch {
          // noop: keep local user id fallback
        }
      } catch (err) {
        console.warn("Could not load chat config:", err);
      }
    };

    const bootstrapAuth = async () => {
      const app = getMsalApp();
      if (!app || !entraScope) {
        return;
      }

      try {
        await app.initialize();
        await app.handleRedirectPromise();
        const account = app.getActiveAccount() || app.getAllAccounts()[0];
        if (account) {
          app.setActiveAccount(account);
          await acquireMsalToken(account, app);
        }
      } catch (err) {
        console.warn("MSAL bootstrap failed:", err);
      }
    };

    bootstrapAuth();
    loadConfig();
    loadSystemStatus();
    loadConversations();
    loadTraces({ onlyCurrentConversation: false, conversation: "" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);


  const clearChat = async () => {
    try {
      await fetch("/chat/reset", {
        method: "POST",
        headers: withAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ conversation_id: conversationId || undefined }),
      });
    } catch (err) {
      console.warn("Reset endpoint unavailable:", err);
    } finally {
      setMessages([]);
      setConversationId("");
      loadConversations();
      loadTraces({ onlyCurrentConversation: false, conversation: "" });
    }
  };

  const acquireMsalToken = async (account, appOverride = null) => {
    const app = appOverride || getMsalApp();
    if (!app || !entraScope || !account) return;

    try {
      const tokenResult = await app.acquireTokenSilent({
        account,
        scopes: [entraScope],
      });
      setAccessToken(tokenResult.accessToken || "");
      setAuthStatus("signed_in");
      setSignedInLabel(account.username || account.name || account.localAccountId || "entra-user");
    } catch {
      const tokenResult = await app.acquireTokenPopup({
        account,
        scopes: [entraScope],
      });
      setAccessToken(tokenResult.accessToken || "");
      setAuthStatus("signed_in");
      setSignedInLabel(account.username || account.name || account.localAccountId || "entra-user");
    }
  };

  const signInWithEntra = async () => {
    const app = getMsalApp();
    if (!app || !entraScope) {
      console.warn("Entra sign-in is unavailable. Check Entra env vars and MSAL script load.");
      setAuthStatus("error");
      return;
    }

    try {
      await app.initialize();
      const login = await app.loginPopup({ scopes: [entraScope] });
      const account = login.account || app.getActiveAccount() || app.getAllAccounts()[0];
      if (account) {
        app.setActiveAccount(account);
        await acquireMsalToken(account, app);
      }
    } catch (err) {
      console.warn("Entra sign-in failed:", err);
      setAuthStatus("error");
    }
  };

  const signOut = async () => {
    const app = getMsalApp();
    if (app) {
      const account = app.getActiveAccount() || app.getAllAccounts()[0];
      if (account) {
        try {
          await app.logoutPopup({ account });
        } catch {
          // fallback to local clear
        }
      }
    }

    setAccessToken("");
    setAuthStatus("signed_out");
    setSignedInLabel("");
  };

  const sendMessage = async () => {
    const text = input.trim();
    if (!text || isResponding) return;

    const userMsg = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      citations: [],
    };

    const assistantId = crypto.randomUUID();
    const assistantPlaceholder = {
      id: assistantId,
      role: "assistant",
      content: "",
      citations: [],
      ragUsed: false,
      warning: "",
    };

    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    setInput("");
    setIsResponding(true);

    const controller = new AbortController();
    streamAbortRef.current = controller;

    try {
      const payload = {
        conversation_id: conversationId || undefined,
        retrieval_mode: runtimeControls.retrieval_mode,
        top_k: Number(runtimeControls.top_k),
        history_turns: Number(runtimeControls.history_turns),
        assistant_style: runtimeControls.assistant_style,
        messages: [{ role: "user", content: text }],
      };

      const response = await fetch("/chat", {
        method: "POST",
        headers: withAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(payload),
        signal: controller.signal,
      });

      if (!response.ok) {
        const errorText = (await response.text()).trim();
        let detail = "";
        if (errorText) {
          try {
            const parsed = JSON.parse(errorText);
            detail = parsed?.detail ? String(parsed.detail) : errorText;
          } catch {
            detail = errorText;
          }
        }
        const suffix = detail ? `: ${detail}` : "";
        throw new Error(`HTTP ${response.status} ${response.statusText}${suffix}`);
      }

      if (!response.body) {
        throw new Error("No response body for streaming");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();

      let buffer = "";
      let accumulated = "";
      let currentConversationId = conversationId;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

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

            if (data.type === "conversation_id") {
              const nextConversationId = String(data.content || "");
              currentConversationId = nextConversationId;
              setConversationId(nextConversationId);
            } else if (data.type === "message") {
              accumulated += data.content ?? "";
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, content: accumulated } : m
                )
              );
            } else if (data.type === "completed_message") {
              accumulated = data.content ?? accumulated;
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, content: accumulated } : m
                )
              );
            } else if (data.type === "citations") {
              const citations = Array.isArray(data.content) ? data.content : [];
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, citations } : m
                )
              );
            } else if (data.type === "rag_used") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, ragUsed: Boolean(data.content) } : m
                )
              );
            } else if (data.type === "rag_warning") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, warning: data.content ?? "RAG warning" } : m
                )
              );
            } else if (data.type === "stream_end") {
              setIsResponding(false);
              loadConversations();
              loadTraces({
                onlyCurrentConversation: traceOnlyCurrentConversation,
                conversation: currentConversationId,
              });
            }
          }

          boundary = buffer.indexOf("\n");
        }
      }
    } catch (err) {
      if (err?.name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? {
                ...m,
                content: m.content?.trim() ? `${m.content}\n\n[Response stopped by user]` : "[Response stopped by user]",
              }
              : m
          )
        );
        return;
      }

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
      streamAbortRef.current = null;
      setIsResponding(false);
    }
  };

  const stopResponse = () => {
    if (streamAbortRef.current) {
      streamAbortRef.current.abort();
    }
  };

  const startNewConversation = () => {
    setConversationId("");
    setMessages([]);
    loadTraces({ onlyCurrentConversation: false, conversation: "" });
  };

  const openConversation = async (targetConversationId) => {
    const safeId = String(targetConversationId || "").trim();
    if (!safeId || isResponding) return;

    try {
      const res = await fetch(`/conversations/${encodeURIComponent(safeId)}`, {
        headers: withAuthHeaders(),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} ${res.statusText}`);
      }

      const data = await readJsonResponse(res);
      const history = Array.isArray(data.messages) ? data.messages : [];
      const hydrated = history.map((m, idx) => ({
        id: `${safeId}-${m.role}-${idx}`,
        role: m.role,
        content: m.content,
        citations: [],
        ragUsed: false,
        warning: "",
      }));
      setMessages(hydrated);
      setConversationId(safeId);
      loadTraces({ onlyCurrentConversation: true, conversation: safeId });
    } catch (err) {
      console.warn("Could not open conversation:", err);
    }
  };

  const signInDisabledReason = !entraClientId || !entraTenantId
    ? "Set VITE_ENTRA_CLIENT_ID and VITE_ENTRA_TENANT_ID."
    : !entraScope
      ? "Set VITE_ENTRA_SCOPE."
      : "";
  const isSignInDisabled = isResponding || Boolean(signInDisabledReason);

  return (
    <div style={{ maxWidth: 980, margin: "24px auto", fontFamily: "Arial, sans-serif" }}>
      <h1>My Chatbot (Streaming + Citations)</h1>

      <div style={{ border: "1px solid #ddd", borderRadius: 10, padding: "10px 12px", marginBottom: 12, background: "#f7fbff", fontSize: 14 }}>
        <div><strong>Model:</strong> {chatConfig.chat_model}</div>
        <div><strong>RAG configured:</strong> {chatConfig.rag_available ? "Yes" : "No"}</div>
        <div><strong>Memory window:</strong> last {chatConfig.chat_history_turns || "?"} user turns</div>
        <div><strong>Server sessions:</strong> {chatConfig.server_sessions ? "Yes" : "No"}</div>
        <div><strong>Retrieval mode:</strong> {chatConfig.retrieval_mode}</div>
        <div><strong>Default Top K:</strong> {chatConfig.retrieval_top_k}</div>
        <div><strong>User ID:</strong> {userId || "anonymous"}</div>
        <div><strong>Auth required:</strong> {chatConfig.auth_required ? "Yes" : "No"}</div>
        <div><strong>Auth mode:</strong> {chatConfig.auth_mode}</div>
        <div><strong>Assistant style:</strong> {chatConfig.assistant_style}</div>
        <div><strong>Auth status:</strong> {authStatus}{signedInLabel ? ` (${signedInLabel})` : ""}</div>
        <div><strong>Conversation ID:</strong> {conversationId || "(not started yet)"}</div>
      </div>

      <div style={{ border: "1px solid #ddd", borderRadius: 10, padding: "10px 12px", marginBottom: 12, background: "#fff", fontSize: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
          <strong>System Status</strong>
          <button onClick={loadSystemStatus} style={{ padding: "4px 10px", borderRadius: 8, cursor: "pointer" }}>
            Refresh
          </button>
        </div>

        <div>
          <strong>Ready:</strong>{" "}
          {systemStatus.ready === null ? "Unknown" : systemStatus.ready ? "Yes" : "No"}
        </div>

        {systemStatus.error ? <div style={{ color: "#b94a48", marginTop: 6 }}>{systemStatus.error}</div> : null}

        {Object.keys(systemStatus.checks || {}).length > 0 ? (
          <div style={{ marginTop: 6, color: "#444" }}>
            <div><strong>Checks</strong></div>
            <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
              {Object.entries(systemStatus.checks).map(([name, ok]) => (
                <li key={name}>{name}: {ok ? "ok" : "not ok"}</li>
              ))}
            </ul>
          </div>
        ) : null}

        {Array.isArray(systemStatus.issues) && systemStatus.issues.length > 0 ? (
          <div style={{ marginTop: 6 }}>
            <div><strong>Issues</strong></div>
            <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
              {systemStatus.issues.map((issue, idx) => (
                <li key={`${issue}-${idx}`} style={{ color: "#b94a48" }}>{issue}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>

      <div style={{ border: "1px solid #ddd", borderRadius: 10, padding: 12, marginBottom: 12, background: "#fff" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
          <div style={{ fontWeight: 700 }}>Conversations</div>
          <div style={{ display: "flex", gap: 8 }}>
            <button onClick={startNewConversation} disabled={isResponding} style={{ padding: "6px 10px", borderRadius: 8, cursor: "pointer" }}>New chat</button>
            <button onClick={loadConversations} disabled={isResponding} style={{ padding: "6px 10px", borderRadius: 8, cursor: "pointer" }}>Refresh</button>
          </div>
        </div>
        {conversationsError ? <div style={{ color: "#b94a48", fontSize: 13, marginBottom: 8 }}>{conversationsError}</div> : null}
        <div style={{ display: "grid", gap: 8 }}>
          {conversations.length === 0 ? (
            <div style={{ color: "#666", fontSize: 13 }}>No saved conversations yet.</div>
          ) : (
            conversations.map((c) => {
              const active = c.conversation_id === conversationId;
              return (
                <button
                  key={c.conversation_id}
                  onClick={() => openConversation(c.conversation_id)}
                  disabled={isResponding}
                  style={{
                    textAlign: "left",
                    padding: "8px 10px",
                    borderRadius: 8,
                    border: active ? "1px solid #4285f4" : "1px solid #ddd",
                    background: active ? "#eef5ff" : "#fafafa",
                    cursor: "pointer",
                  }}
                >
                  <div style={{ fontSize: 12, color: "#666" }}>{c.last_message_at || "-"}</div>
                  <div style={{ fontWeight: 700, fontSize: 13 }}>{c.conversation_id}</div>
                  <div style={{ fontSize: 13, color: "#555", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                    {(c.last_role || "assistant")}: {c.last_content || "(empty)"}
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>

      <div style={{ border: "1px solid #ddd", borderRadius: 10, padding: 12, marginBottom: 12, background: "#fff" }}>
        <div style={{ fontWeight: 700, marginBottom: 8 }}>Runtime Controls</div>
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <label style={{ fontSize: 14 }}>
            User ID
            <input
              type="text"
              value={userId}
              onChange={(e) => setUserId(e.target.value)}
              style={{ marginLeft: 8 }}
              disabled={isResponding || Boolean(accessToken.trim()) || authStatus === "signed_in"}
            />
          </label>

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <button
              onClick={signInWithEntra}
              disabled={isSignInDisabled}
              title={signInDisabledReason || undefined}
              style={{ padding: "6px 10px", borderRadius: 8, cursor: isSignInDisabled ? "not-allowed" : "pointer" }}
            >
              Sign in (Entra)
            </button>
            <button
              onClick={signOut}
              disabled={isResponding || (!accessToken && authStatus !== "signed_in")}
              style={{ padding: "6px 10px", borderRadius: 8, cursor: "pointer" }}
            >
              Sign out
            </button>
            {signInDisabledReason ? <span style={{ fontSize: 12, color: "#8a6d3b" }}>{signInDisabledReason}</span> : null}
          </div>
          <label style={{ fontSize: 14 }}>
            Retrieval mode
            <select
              value={runtimeControls.retrieval_mode}
              onChange={(e) => setRuntimeControls((prev) => ({ ...prev, retrieval_mode: e.target.value }))}
              style={{ marginLeft: 8 }}
              disabled={isResponding}
            >
              <option value="hybrid">hybrid</option>
              <option value="vector">vector</option>
            </select>
          </label>

          <label style={{ fontSize: 14 }}>
            Top K
            <input
              type="number"
              min={1}
              max={20}
              value={runtimeControls.top_k}
              onChange={(e) => setRuntimeControls((prev) => ({ ...prev, top_k: e.target.value }))}
              style={{ width: 70, marginLeft: 8 }}
              disabled={isResponding}
            />
          </label>

          <label style={{ fontSize: 14 }}>
            History turns
            <input
              type="number"
              min={1}
              max={20}
              value={runtimeControls.history_turns}
              onChange={(e) => setRuntimeControls((prev) => ({ ...prev, history_turns: e.target.value }))}
              style={{ width: 70, marginLeft: 8 }}
              disabled={isResponding}
            />
          </label>

          <label style={{ fontSize: 14 }}>
            Assistant style
            <select
              value={runtimeControls.assistant_style}
              onChange={(e) => setRuntimeControls((prev) => ({ ...prev, assistant_style: e.target.value }))}
              style={{ marginLeft: 8 }}
              disabled={isResponding}
            >
              <option value="balanced">balanced</option>
              <option value="concise">concise</option>
              <option value="mentor">mentor</option>
            </select>
          </label>
        </div>
      </div>

      <div style={{ border: "1px solid #ddd", borderRadius: 10, padding: 12, minHeight: 320, background: "#fafafa" }}>
        {messages.map((m) => (
          <div key={m.id} style={{ margin: "10px 0", padding: "10px 12px", borderRadius: 8, background: m.role === "user" ? "#e8f2ff" : "#fff", border: "1px solid #eee" }}>
            <div style={{ fontWeight: 700, marginBottom: 6 }}>{m.role === "user" ? "You" : "Assistant"}</div>
            <div style={{ whiteSpace: "pre-wrap" }}>{m.content}</div>
            {m.role === "assistant" && m.warning ? <div style={{ marginTop: 8, color: "#8a6d3b", fontSize: 13 }}>{m.warning}</div> : null}
            {m.role === "assistant" && <div style={{ marginTop: 8, fontSize: 12, color: "#666" }}>Retrieval used: {m.ragUsed ? "Yes" : "No"}</div>}
            {m.role === "assistant" && Array.isArray(m.citations) && m.citations.length > 0 && (
              <div style={{ marginTop: 10, fontSize: 13 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>Citations</div>
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {m.citations.map((c, idx) => (
                    <li key={`${c.source || "src"}-${c.title || "title"}-${idx}`} style={{ marginBottom: 6 }}>
                      <div>
                        <span>{c.title || "Untitled"}</span>
                        {" — "}
                        <span style={{ color: "#555" }}>{c.source || "unknown"}</span>
                        {c.score !== undefined && c.score !== null ? (
                          <span style={{ color: "#777" }}>{` (score: ${Number(c.score).toFixed(3)})`}</span>
                        ) : null}
                      </div>
                      {c.snippet ? <div style={{ marginTop: 2, color: "#444" }}>{c.snippet}</div> : null}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ))}

        {isResponding && <div style={{ color: "#666", fontStyle: "italic", marginTop: 8 }}>Assistant is typing...</div>}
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
        <button onClick={sendMessage} disabled={isResponding} style={{ padding: "10px 16px", borderRadius: 8, cursor: "pointer" }}>
          Send
        </button>
        <button
          onClick={stopResponse}
          disabled={!isResponding}
          style={{ padding: "10px 16px", borderRadius: 8, cursor: isResponding ? "pointer" : "not-allowed" }}
        >
          Stop
        </button>
        <button
          onClick={clearChat}
          disabled={isResponding || messages.length === 0}
          style={{ padding: "10px 16px", borderRadius: 8, cursor: "pointer" }}
        >
          Clear Chat
        </button>
      </div>

      <details style={{ marginTop: 16, border: "1px solid #ddd", borderRadius: 10, padding: 12, background: "#fff" }}>
        <summary style={{ fontWeight: 700, cursor: "pointer" }}>Trace Explorer</summary>

        <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 10, marginBottom: 10 }}>
          <label style={{ fontSize: 14 }}>
            <input
              type="checkbox"
              checked={traceOnlyCurrentConversation}
              onChange={(e) => setTraceOnlyCurrentConversation(e.target.checked)}
              style={{ marginRight: 6 }}
            />
            Only current conversation
          </label>
          <button
            onClick={() => loadTraces({ onlyCurrentConversation: traceOnlyCurrentConversation, conversation: conversationId })}
            style={{ padding: "6px 10px", borderRadius: 8, cursor: "pointer" }}
          >
            Refresh
          </button>
        </div>

        {traceError ? <div style={{ color: "#b94a48", marginBottom: 8, fontSize: 13 }}>{traceError}</div> : null}

        <div style={{ overflowX: "auto" }}>
          <table style={{ borderCollapse: "collapse", width: "100%", fontSize: 13 }}>
            <thead>
              <tr style={{ background: "#f3f6fa" }}>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>Time</th>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>Conversation</th>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>Mode</th>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>Top K</th>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>History turns</th>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>RAG used</th>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>Docs</th>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>Citations</th>
                <th style={{ textAlign: "left", padding: 8, borderBottom: "1px solid #ddd" }}>Latency (ms)</th>
              </tr>
            </thead>
            <tbody>
              {traces.length === 0 ? (
                <tr>
                  <td colSpan={9} style={{ padding: 8, color: "#666" }}>No traces yet.</td>
                </tr>
              ) : (
                traces.map((t, idx) => (
                  <tr key={`${t.conversation_id}-${t.created_at}-${idx}`}>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0" }}>{t.created_at || "-"}</td>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0", maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis" }}>{t.conversation_id || "-"}</td>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0" }}>{t.retrieval_mode || "-"}</td>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0" }}>{t.top_k ?? "-"}</td>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0" }}>{t.history_turns ?? "-"}</td>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0" }}>{t.rag_used ? "Yes" : "No"}</td>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0" }}>{t.retrieved_docs_count ?? "-"}</td>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0" }}>{t.citations_count ?? "-"}</td>
                    <td style={{ padding: 8, borderBottom: "1px solid #f0f0f0" }}>{t.latency_ms ?? "-"}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
