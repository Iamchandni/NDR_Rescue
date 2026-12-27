import { FormEvent, useState } from "react";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "";
type ChatMessage = { sender: "agent" | "customer"; text: string };

export default function Chat() {
  const [awb, setAwb] = useState("");
  const [tmsKey, setTmsKey] = useState("");
  const [conversationId, setConversationId] = useState("");
  const [text, setText] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const call = async (path: string, body: unknown) => {
    const response = await fetch(`${apiBase}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.detail ?? `Request failed (${response.status})`);
    return result;
  };

  const start = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await call("/api/eval/conversations", { awb, tms_api_key: tmsKey });
      setConversationId(result.conversation_id);
      setMessages(result.messages.map((item: { text: string }) => ({ sender: "agent", text: item.text })));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    setError("");
    const customerText = text.trim();
    setMessages((current) => [...current, { sender: "customer", text: customerText }]);
    setText("");
    try {
      const result = await call(`/api/eval/conversations/${conversationId}/messages`, { text: customerText });
      setMessages((current) => [...current, ...result.messages.map((item: { text: string }) => ({ sender: "agent", text: item.text }))]);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="chat-shell">
      <header className="chat-header"><a href="/">← Operations console</a><div className="chat-brand">D</div><div><strong>Dellivery Support</strong><small>Delivery assistance</small></div></header>
      {!conversationId ? <form className="chat-start" onSubmit={start}><h1>Start a pilot chat</h1><p>This page uses the local evaluation hook and mock TMS.</p><label>AWB<input required value={awb} onChange={(event) => setAwb(event.target.value)} /></label><label>Mock TMS key<input required type="password" value={tmsKey} onChange={(event) => setTmsKey(event.target.value)} /></label><button disabled={busy}>Start conversation</button></form> : <><section className="chat-thread" aria-live="polite">{messages.map((message, index) => <article className={`chat-bubble ${message.sender}`} key={index}>{message.text}</article>)}</section><form className="chat-compose" onSubmit={send}><input aria-label="Customer message" placeholder="Message" value={text} onChange={(event) => setText(event.target.value)} /><button disabled={busy || !text.trim()}>Send</button></form></>}
      {error && <p className="chat-error" role="alert">{error}</p>}
    </main>
  );
}
