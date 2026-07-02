/**
 * Explanation panel: the write-up for the selected unit at its level, with
 * clickable [[cross-links]] and related-unit chips (callers, callees, …).
 */
import { useCallback } from "react";
import { Brief } from "../api";
import { KIND_ICON, kindColor, useStore } from "../state";
import { renderExplanation } from "../lib/markdown";

const LEVEL_NAME = ["Block", "Function", "File / Class", "Module", "System"];

export default function ExplainPanel() {
  const { selection, navigateTo, backend, regenerate } = useStore();
  const { unit, explanation, links, loading, error } = selection;

  const onBodyClick = useCallback((e: React.MouseEvent) => {
    const a = (e.target as HTMLElement).closest("a.xlink");
    const uid = a?.getAttribute("data-unit");
    if (uid) {
      e.preventDefault();
      navigateTo(uid);
    }
  }, [navigateTo]);

  if (!unit) {
    return (
      <div className="panel">
        <div className="panel-head"><span className="title">Explanation</span></div>
        <div className="explain-empty">
          <p><b>Welcome to CodeAtlas.</b></p>
          <p>The map shows the repository at architecture level (L4). Every node
          can be opened: <i>double-click</i> or zoom in and it expands to reveal
          modules → files → functions. Click any node and its explanation
          appears here — with links that travel the codebase.</p>
          <p>Try the bundled <b>Orbit sample</b>: every one of its 200+ units has
          a curated, cross-linked write-up.</p>
        </div>
      </div>
    );
  }

  const genBadge = explanation && (
    explanation.generated_by === "curated"
      ? { cls: "gen-curated", text: `curated · ${explanation.model ?? "build-time"}` }
      : explanation.generated_by === "structural"
        ? { cls: "gen-structural", text: "structural · offline" }
        : { cls: "gen-llm", text: `${explanation.generated_by} · ${explanation.model ?? "llm"}` }
  );

  return (
    <div className="panel">
      <div className="panel-head">
        <span className="title">
          {LEVEL_NAME[unit.unit.level] ?? "Unit"} · {unit.unit.name}
        </span>
        {genBadge && <span className={`badge ${genBadge.cls}`}>{genBadge.text}</span>}
        {loading && <div className="spinner" />}
        {explanation && backend?.is_llm && (
          <button
            className="btn" style={{ padding: "2px 8px", fontSize: 11 }}
            title="Regenerate with the live LLM backend"
            onClick={() => regenerate(unit.unit.id)}
          >↻</button>
        )}
      </div>
      <div className="panel-body">
        {error && <div className="explain-warning">{error}</div>}
        {explanation?.warning && (
          <div className="explain-warning">
            Live backend unavailable ({explanation.warning}) — showing the
            structural fallback instead.
          </div>
        )}
        {explanation ? (
          <div
            className="explain-body"
            onClick={onBodyClick}
            dangerouslySetInnerHTML={{ __html: renderExplanation(explanation.markdown) }}
          />
        ) : !error && (
          <div className="explain-empty">Generating explanation…</div>
        )}
        {links && <RelatedLinks links={links} />}
      </div>
    </div>
  );
}

function RelatedLinks({ links }: { links: NonNullable<ReturnType<typeof useStore>["selection"]["links"]> }) {
  const { navigateTo } = useStore();

  const groups: [string, Brief[]][] = [
    ["Called by", links.callers],
    ["Calls", links.callees],
    ["Imports", links.imports],
    ["Imported by", links.imported_by],
    ["Inherits", links.inherits],
    ["Subclassed by", links.inherited_by],
    ["Contains", links.children.filter((c) => c.kind !== "block")],
  ];

  const hasAny = groups.some(([, v]) => v.length > 0) ||
    links.externals.length > 0 || links.parent;
  if (!hasAny) return null;

  return (
    <div className="rel-links">
      {links.parent && (
        <div className="rel-group">
          <div className="rl-title">Part of</div>
          <Chip b={links.parent} onClick={() => navigateTo(links.parent!.id)} />
        </div>
      )}
      {groups.map(([title, items]) => items.length > 0 && (
        <div className="rel-group" key={title}>
          <div className="rl-title">{title}</div>
          {items.slice(0, 14).map((b) => (
            <Chip key={b.id} b={b} onClick={() => navigateTo(b.id)} />
          ))}
          {items.length > 14 && (
            <span className="chip ext">+{items.length - 14} more</span>
          )}
        </div>
      ))}
      {links.externals.length > 0 && (
        <div className="rel-group">
          <div className="rl-title">External dependencies</div>
          {links.externals.slice(0, 12).map((e) => (
            <span key={e} className="chip ext">⬡ {e}</span>
          ))}
        </div>
      )}
    </div>
  );
}

function Chip({ b, onClick }: { b: Brief; onClick: () => void }) {
  return (
    <span className="chip" onClick={onClick} title={b.qname}>
      <span style={{ color: kindColor(b.kind) }}>{KIND_ICON[b.kind] ?? "•"}</span>
      {b.name}
    </span>
  );
}
