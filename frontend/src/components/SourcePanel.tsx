/**
 * Source view: syntax-highlighted code for the selected unit, with the unit's
 * L0 blocks as clickable line regions (click a block → its explanation).
 */
import { useEffect, useMemo, useRef } from "react";
import { useStore } from "../state";
import { highlightLines } from "../lib/highlight";

export default function SourcePanel() {
  const { selection, navigateTo } = useStore();
  const bodyRef = useRef<HTMLDivElement>(null);
  const u = selection.unit;

  const lines = useMemo(() => {
    if (!u?.code) return [];
    return highlightLines(u.code, u.unit.lang);
  }, [u?.code, u?.unit.lang]);

  // map each display line -> block unit (children of kind 'block')
  const blockOfLine = useMemo(() => {
    const map = new Map<number, { id: string; name: string }>();
    if (!u) return map;
    for (const c of u.children) {
      if (c.kind !== "block" || c.start_line == null || c.end_line == null) continue;
      for (let ln = c.start_line; ln <= c.end_line; ln++) {
        if (!map.has(ln)) map.set(ln, { id: c.id, name: c.name });
      }
    }
    return map;
  }, [u]);

  const startLine = u?.codeStart ?? u?.unit.start_line ?? 1;
  const blockRange = selection.blockRange;
  const selId = u?.unit.id;

  // scroll the highlighted range (or top) into view on selection change
  useEffect(() => {
    const el = bodyRef.current;
    if (!el) return;
    const target = el.querySelector(".block-hl, .hl") as HTMLElement | null;
    if (target) {
      target.scrollIntoView({ block: "center", behavior: "smooth" });
    } else {
      el.scrollTop = 0;
    }
  }, [selId, blockRange, lines.length]);

  if (!u) {
    return (
      <div className="panel">
        <div className="panel-head"><span className="title">Source</span></div>
        <div className="source-empty">
          Select a node on the map, a file in the explorer, or search for a
          symbol — the code appears here with its explanation below.
        </div>
      </div>
    );
  }

  const isContainer = u.unit.kind === "module" || u.unit.kind === "system";

  return (
    <div className="panel">
      <div className="panel-head">
        <span className={`badge kind-${u.unit.kind}`}>{u.unit.kind}</span>
        <span className="title">{u.unit.qname || u.unit.name}</span>
        {u.unit.lang && <span className="badge">{u.unit.lang}</span>}
        {u.unit.start_line != null && u.unit.kind !== "file" && !isContainer && (
          <span className="badge">lines {u.unit.start_line}–{u.unit.end_line}</span>
        )}
      </div>
      <div className="panel-body" ref={bodyRef}>
        {isContainer ? (
          <div className="source-empty">
            {u.unit.kind === "system" ? "The whole system" : `Module ${u.unit.qname}/`} —
            no single source file. Drill into a file via the map, the explorer,
            or the links in the explanation below.
          </div>
        ) : (
          <pre className="source-pre hljs">
            {lines.map((html, i) => {
              const ln = startLine + i;
              const blk = blockOfLine.get(ln);
              const inBlockSel = blockRange && ln >= blockRange[0] && ln <= blockRange[1];
              const cls = [
                "src-line",
                inBlockSel ? "block-hl" : "",
                blk && !inBlockSel ? "block-clickable" : "",
              ].filter(Boolean).join(" ");
              return (
                <div key={i} className={cls}
                  title={blk ? `Explain block: ${blk.name}` : undefined}
                  onClick={blk ? () => navigateTo(blk.id, { focusCanvas: false }) : undefined}>
                  <span className="ln">{ln}</span>
                  <span className="lc" dangerouslySetInnerHTML={{ __html: html || " " }} />
                </div>
              );
            })}
          </pre>
        )}
      </div>
    </div>
  );
}
