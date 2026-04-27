import { useState, useEffect, useRef, useCallback } from "react";

const GATEWAY = import.meta.env.VITE_GATEWAY_URL || "http://localhost:8080";
const WS_URL  = GATEWAY.replace(/^http/, "ws") + "/ws";

type Level = "DEBUG" | "INFO" | "WARN" | "ERROR" | "FATAL";

interface LogEntry {
  id:      number;
  ts:      string;
  host:    string;
  service: string;
  level:   Level;
  message: string;
  payload: Record<string, unknown>;
}

const LEVEL_COLORS: Record<Level, string> = {
  DEBUG: "#6b7280",
  INFO:  "#2563eb",
  WARN:  "#d97706",
  ERROR: "#dc2626",
  FATAL: "#7c3aed",
};

function LevelBadge({ level }: { level: Level }) {
  return (
    <span style={{
      color:      LEVEL_COLORS[level] || "#6b7280",
      fontWeight: 600,
      fontSize:   "0.7rem",
      minWidth:   "3.5rem",
      display:    "inline-block",
    }}>
      {level}
    </span>
  );
}

function LogRow({ entry, onClick }: { entry: LogEntry; onClick: () => void }) {
  return (
    <div
      onClick={onClick}
      style={{
        display:       "grid",
        gridTemplateColumns: "160px 56px 110px 1fr",
        gap:           "0.5rem",
        padding:       "4px 12px",
        cursor:        "pointer",
        fontSize:      "0.75rem",
        fontFamily:    "'IBM Plex Mono', monospace",
        borderBottom:  "1px solid #1e293b",
      }}
      onMouseEnter={e => (e.currentTarget.style.background = "#0f172a")}
      onMouseLeave={e => (e.currentTarget.style.background = "transparent")}
    >
      <span style={{ color: "#64748b" }}>{new Date(entry.ts).toLocaleTimeString()}</span>
      <LevelBadge level={entry.level} />
      <span style={{ color: "#94a3b8", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{entry.service}</span>
      <span style={{ color: "#e2e8f0", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{entry.message}</span>
    </div>
  );
}

function DetailPanel({ entry, onClose }: { entry: LogEntry; onClose: () => void }) {
  return (
    <div style={{
      position:   "fixed", right: 0, top: 0, bottom: 0, width: "400px",
      background: "#0d1117", borderLeft: "1px solid #1e293b",
      overflowY:  "auto", padding: "1.5rem", zIndex: 100,
    }}>
      <button
        onClick={onClose}
        style={{ background: "none", border: "none", color: "#94a3b8", cursor: "pointer", fontSize: "1.2rem", marginBottom: "1rem" }}
      >✕</button>
      <div style={{ fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.75rem", color: "#e2e8f0" }}>
        {[
          ["time",    new Date(entry.ts).toISOString()],
          ["host",    entry.host],
          ["service", entry.service],
          ["level",   entry.level],
          ["message", entry.message],
        ].map(([k, v]) => (
          <div key={k} style={{ marginBottom: "0.5rem" }}>
            <span style={{ color: "#64748b" }}>{k}: </span>
            <span style={{ color: LEVEL_COLORS[entry.level as Level] || "#e2e8f0" }}>{v}</span>
          </div>
        ))}
        <div style={{ marginTop: "1rem" }}>
          <span style={{ color: "#64748b" }}>payload:</span>
          <pre style={{ color: "#a5f3fc", marginTop: "0.5rem", whiteSpace: "pre-wrap", wordBreak: "break-all" }}>
            {JSON.stringify(entry.payload, null, 2)}
          </pre>
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const [logs,     setLogs]     = useState<LogEntry[]>([]);
  const [services, setServices] = useState<string[]>([]);
  const [filter,   setFilter]   = useState({ q: "", service: "", level: "" });
  const [live,     setLive]     = useState(true);
  const [selected, setSelected] = useState<LogEntry | null>(null);
  const [connected, setConnected] = useState(false);
  const bottomRef  = useRef<HTMLDivElement>(null);
  const wsRef      = useRef<WebSocket | null>(null);

  // Fetch services list
  useEffect(() => {
    fetch(`${GATEWAY}/api/services`)
      .then(r => r.json())
      .then(setServices)
      .catch(() => {});
  }, []);

  // WebSocket live tail
  useEffect(() => {
    if (!live) return;
    const ws = new WebSocket(WS_URL);
    wsRef.current = ws;
    ws.onopen  = () => setConnected(true);
    ws.onclose = () => setConnected(false);
    ws.onmessage = e => {
      try {
        const entry: LogEntry = JSON.parse(e.data);
        setLogs(prev => [entry, ...prev].slice(0, 2000));
      } catch {}
    };
    return () => ws.close();
  }, [live]);

  // Historical search
  const search = useCallback(async () => {
    setLive(false);
    const params = new URLSearchParams();
    if (filter.q)       params.set("q",       filter.q);
    if (filter.service) params.set("service", filter.service);
    if (filter.level)   params.set("level",   filter.level);
    params.set("limit", "500");
    const res  = await fetch(`${GATEWAY}/api/logs?${params}`);
    const data = await res.json();
    setLogs(data);
  }, [filter]);

  return (
    <div style={{ background: "#020617", minHeight: "100vh", color: "#e2e8f0", fontFamily: "'IBM Plex Sans', sans-serif" }}>
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", gap: "1rem", padding: "0.75rem 1rem", borderBottom: "1px solid #1e293b", background: "#0d1117" }}>
        <span style={{ fontWeight: 700, fontSize: "1rem", color: "#38bdf8" }}>⬡ LogStream</span>

        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flex: 1 }}>
          <input
            placeholder="search messages…"
            value={filter.q}
            onChange={e => setFilter(f => ({ ...f, q: e.target.value }))}
            onKeyDown={e => e.key === "Enter" && search()}
            style={{ flex: 1, background: "#0f172a", border: "1px solid #1e293b", borderRadius: "6px", padding: "6px 10px", color: "#e2e8f0", fontSize: "0.8rem" }}
          />
          <select
            value={filter.service}
            onChange={e => setFilter(f => ({ ...f, service: e.target.value }))}
            style={{ background: "#0f172a", border: "1px solid #1e293b", borderRadius: "6px", padding: "6px 8px", color: "#e2e8f0", fontSize: "0.8rem" }}
          >
            <option value="">all services</option>
            {services.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          <select
            value={filter.level}
            onChange={e => setFilter(f => ({ ...f, level: e.target.value }))}
            style={{ background: "#0f172a", border: "1px solid #1e293b", borderRadius: "6px", padding: "6px 8px", color: "#e2e8f0", fontSize: "0.8rem" }}
          >
            <option value="">all levels</option>
            {["DEBUG","INFO","WARN","ERROR","FATAL"].map(l => <option key={l} value={l}>{l}</option>)}
          </select>
          <button onClick={search} style={{ background: "#1e40af", border: "none", borderRadius: "6px", padding: "6px 14px", color: "#fff", cursor: "pointer", fontSize: "0.8rem" }}>Search</button>
          <button
            onClick={() => { setLive(true); setLogs([]); }}
            style={{ background: live ? "#065f46" : "#0f172a", border: "1px solid #1e293b", borderRadius: "6px", padding: "6px 14px", color: live ? "#6ee7b7" : "#94a3b8", cursor: "pointer", fontSize: "0.8rem" }}
          >
            {live ? "● LIVE" : "Go Live"}
          </button>
        </div>

        <span style={{ fontSize: "0.7rem", color: connected ? "#4ade80" : "#f87171" }}>
          {connected ? "● connected" : "○ disconnected"}
        </span>
      </div>

      {/* Column headers */}
      <div style={{
        display: "grid", gridTemplateColumns: "160px 56px 110px 1fr",
        gap: "0.5rem", padding: "4px 12px",
        fontSize: "0.65rem", color: "#475569", fontFamily: "'IBM Plex Mono', monospace",
        borderBottom: "1px solid #1e293b", background: "#0d1117",
        textTransform: "uppercase", letterSpacing: "0.05em",
      }}>
        <span>time</span><span>level</span><span>service</span><span>message</span>
      </div>

      {/* Log rows */}
      <div style={{ overflowY: "auto", height: "calc(100vh - 90px)" }}>
        {logs.length === 0 && (
          <div style={{ color: "#475569", padding: "2rem", textAlign: "center", fontSize: "0.85rem" }}>
            {live ? "Waiting for log events…" : "No results. Try a different query."}
          </div>
        )}
        {logs.map(entry => (
          <LogRow key={`${entry.id}-${entry.ts}`} entry={entry} onClick={() => setSelected(entry)} />
        ))}
        <div ref={bottomRef} />
      </div>

      {selected && <DetailPanel entry={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}
