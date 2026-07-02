/** Top bar: logo, repo selector, add-repo dialog, symbol search, LLM badge. */
import { useEffect, useRef, useState } from "react";
import { api, Brief } from "../api";
import { KIND_ICON, kindColor, useStore } from "../state";

export default function TopBar() {
  const { repos, repo, backend, selectRepo, addRepo } = useStore();
  const [showAdd, setShowAdd] = useState(false);

  const backendLabel = backend
    ? backend.is_llm
      ? `${backend.backend}${backend.model ? ` · ${backend.model}` : ""}`
      : "offline structural + curated cache"
    : "connecting…";

  return (
    <div className="topbar">
      <div className="logo">
        <svg width="22" height="22" viewBox="0 0 32 32">
          <rect width="32" height="32" rx="7" fill="#0d1220" />
          <circle cx="16" cy="16" r="4" fill="#60a5fa" />
          <circle cx="16" cy="16" r="9.5" fill="none" stroke="#7c6ff0" strokeWidth="1.6" />
          <circle cx="24.5" cy="11" r="2.2" fill="#34d399" />
        </svg>
        Code<b>Atlas</b>
      </div>

      <select
        className="repo-select"
        value={repo ?? ""}
        onChange={(e) => selectRepo(e.target.value)}
      >
        {repos.length === 0 && <option value="">loading…</option>}
        {repos.map((r) => (
          <option key={r.id} value={r.id}>
            {r.name}{r.state !== "ready" ? ` (${r.state}…)` : ""}
          </option>
        ))}
      </select>

      <button className="btn" onClick={() => setShowAdd(true)}>+ Add repo</button>

      <SearchBox />

      <div className="backend-badge" title="Active explanation backend — set ANTHROPIC_API_KEY, OPENAI_API_KEY or CODEATLAS_BACKEND=ollama to go live. See README.">
        <div className={`dot${backend?.is_llm ? " live" : ""}`} />
        LLM: {backendLabel}
      </div>

      {showAdd && <AddRepoModal onClose={() => setShowAdd(false)} onAdd={addRepo} />}
    </div>
  );
}

// ================================================================ search

function SearchBox() {
  const { repo, navigateTo } = useStore();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Brief[] | null>(null);
  const [sel, setSel] = useState(0);
  const [open, setOpen] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!repo || q.trim().length < 2) { setResults(null); return; }
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try {
        const r = await api.search(repo, q.trim());
        setResults(r.results);
        setSel(0);
        setOpen(true);
      } catch { setResults([]); }
    }, 180);
  }, [q, repo]);

  useEffect(() => {
    const onDoc = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  const go = (b: Brief) => {
    navigateTo(b.id);
    setOpen(false);
    setQ("");
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (!results || !open) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, results.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
    else if (e.key === "Enter" && results[sel]) { e.preventDefault(); go(results[sel]); }
    else if (e.key === "Escape") setOpen(false);
  };

  return (
    <div className="search-wrap" ref={wrapRef}>
      <span className="search-icon">⌕</span>
      <input
        className="search-input"
        placeholder="Search symbols, files, modules…"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onFocus={() => results && setOpen(true)}
        onKeyDown={onKey}
      />
      {open && results && (
        <div className="search-results">
          {results.length === 0 && <div className="search-empty">No matches for “{q}”.</div>}
          {results.map((b, i) => (
            <div key={b.id}
              className={`search-item${i === sel ? " sel" : ""}`}
              onMouseEnter={() => setSel(i)}
              onClick={() => go(b)}>
              <span style={{ color: kindColor(b.kind), width: 14, flex: "0 0 14px" }}>
                {KIND_ICON[b.kind] ?? "•"}
              </span>
              <span style={{ flex: "0 0 auto", fontWeight: 550 }}>{b.name}</span>
              <span className="qname">{b.qname}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ================================================================ add repo

function AddRepoModal({ onClose, onAdd }: {
  onClose: () => void;
  onAdd: (source: string) => Promise<string>;
}) {
  const [source, setSource] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (!source.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      await onAdd(source.trim());
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>Add a repository</h2>
        <p>Paste a Git URL (cloned shallowly) or an absolute local directory path.
           Indexing runs in the background with progress.</p>
        <input type="text" autoFocus
          placeholder="https://github.com/user/repo.git  —or—  /path/to/project"
          value={source}
          onChange={(e) => setSource(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()}
        />
        {err && <div className="err">{err}</div>}
        <div className="row">
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary" onClick={submit} disabled={busy}>
            {busy ? "Starting…" : "Index it"}
          </button>
        </div>
      </div>
    </div>
  );
}
