/**
 * The semantic-zoom map.
 *
 * True semantic zoom, not pixel scaling: zooming in past a threshold expands
 * a container to reveal its children (fetched lazily); zooming out collapses
 * it again. Expansion can also be driven by double-click, the ⊞ button, or
 * navigation (cross-links / search / tree), which auto-expands ancestors and
 * animates the camera to the target.
 */
import {
  useCallback, useEffect, useMemo, useRef, useState,
} from "react";
import { api, Brief, GraphEdge, GraphResp } from "../api";
import { kindColor, useStore } from "../state";
import {
  CNode, collapsedVisible, EdgePath, edgePaths, Laid, layoutTree,
} from "../lib/layout";

const MAX_CHILDREN = 60;          // per container, keeps the map legible
const EXPAND_APPARENT_W = 480;    // auto-expand when node appears wider than this
const COLLAPSE_APPARENT_W = 180;  // auto-collapse when narrower than this
const MAX_VISIBLE = 700;          // stop auto-expanding beyond this many nodes

interface Transform { x: number; y: number; k: number; }

const EDGE_COLOR: Record<string, string> = {
  calls: "rgba(96,165,250,0.55)",
  imports: "rgba(124,111,240,0.5)",
  inherits: "rgba(244,114,182,0.55)",
};

export default function Canvas() {
  const {
    repo, repos, expanded, toggleExpand, collapseAll, navigateTo,
    focusReq, graphVersion, selection,
  } = useStore();
  const svgRef = useRef<SVGSVGElement>(null);
  const [tf, setTf] = useState<Transform>({ x: 60, y: 60, k: 1 });
  const tfRef = useRef(tf);
  tfRef.current = tf;
  const [laid, setLaid] = useState<Laid[]>([]);
  const byIdRef = useRef<Map<string, Laid>>(new Map());
  const [edges, setEdges] = useState<EdgePath[]>([]);
  const [hover, setHover] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [panning, setPanning] = useState(false);
  const graphCache = useRef(new Map<string, GraphResp>());
  const edgeCache = useRef(new Map<string, GraphEdge[]>());
  const fitDone = useRef<string | null>(null);
  const anim = useRef<number | null>(null);
  const pendingFocus = useRef<string | null>(null);

  const ready = repos.find((r) => r.id === repo)?.state === "ready";
  const selectedId = selection.unit?.unit.id ?? null;

  // ---------------------------------------------------------- data & layout
  const rebuild = useCallback(async () => {
    if (!repo || !ready) { setLaid([]); setEdges([]); return; }
    const rid = repo;
    setLoading(true);
    try {
      const getGraph = async (node: string): Promise<GraphResp> => {
        const key = `${rid}|${node}`;
        if (!graphCache.current.has(key)) {
          graphCache.current.set(key, await api.graph(rid, node));
        }
        return graphCache.current.get(key)!;
      };

      const rootResp = await getGraph("root");
      let visibleCount = 0;

      const build = async (briefs: Brief[], resp: GraphResp): Promise<CNode[]> => {
        const sorted = [...briefs].sort((a, b) => (b.loc ?? 0) - (a.loc ?? 0));
        const shown = sorted.slice(0, MAX_CHILDREN);
        const nodes: CNode[] = [];
        for (const b of shown) {
          visibleCount++;
          const isExp = expanded.has(b.id) && b.child_count > 0 && b.level >= 1;
          let children: CNode[] = [];
          let cEdges: GraphEdge[] = [];
          let truncated = 0;
          if (isExp) {
            const sub = await getGraph(b.id);
            const kids = sub.children.filter((c) => c.level >= 1 || c.kind === "file");
            truncated = Math.max(0, kids.length - MAX_CHILDREN);
            children = await build(kids, sub);
            cEdges = sub.edges;
          }
          nodes.push({
            brief: b, expanded: isExp && children.length > 0,
            children, edges: cEdges, truncated,
          });
        }
        return nodes;
      };

      const rootChildren = await build(rootResp.children, rootResp);
      const rootNode: CNode = {
        brief: rootResp.node, expanded: true,
        children: rootChildren, edges: rootResp.edges,
        truncated: Math.max(0, rootResp.children.length - MAX_CHILDREN),
      };
      const { laid: L, byId } = layoutTree(rootNode);
      byIdRef.current = byId;
      setLaid(L);

      // aggregated edges between everything currently visible & collapsed
      const endpoints = collapsedVisible(L);
      const ekey = endpoints.slice().sort().join(",");
      let flat: GraphEdge[];
      if (edgeCache.current.has(ekey)) {
        flat = edgeCache.current.get(ekey)!;
      } else {
        flat = (await api.edges(rid, endpoints)).edges;
        edgeCache.current.set(ekey, flat);
      }
      setEdges(edgePaths(flat, byId));

      // first layout for a repo: fit to view
      if (fitDone.current !== rid) {
        fitDone.current = rid;
        fitToView(L, false);
      }
    } catch {
      /* repo may have vanished mid-fetch; next effect run recovers */
    } finally {
      setLoading(false);
    }
  }, [repo, ready, expanded]);

  useEffect(() => {
    graphCache.current.clear();
    edgeCache.current.clear();
    fitDone.current = null;
  }, [repo, graphVersion]);

  useEffect(() => { rebuild(); }, [rebuild, graphVersion]);

  // ---------------------------------------------------------- camera
  const animateTo = useCallback((target: Transform, ms = 480) => {
    if (anim.current) cancelAnimationFrame(anim.current);
    const from = { ...tfRef.current };
    const t0 = performance.now();
    const ease = (t: number) => 1 - Math.pow(1 - t, 3);
    const step = (now: number) => {
      const p = Math.min(1, (now - t0) / ms);
      const e = ease(p);
      setTf({
        x: from.x + (target.x - from.x) * e,
        y: from.y + (target.y - from.y) * e,
        k: from.k + (target.k - from.k) * e,
      });
      if (p < 1) anim.current = requestAnimationFrame(step);
    };
    anim.current = requestAnimationFrame(step);
  }, []);

  const viewSize = () => {
    const el = svgRef.current;
    return { W: el?.clientWidth ?? 900, H: el?.clientHeight ?? 700 };
  };

  const fitToView = useCallback((L: Laid[], animate = true) => {
    if (L.length === 0) return;
    const minX = Math.min(...L.map((l) => l.x));
    const minY = Math.min(...L.map((l) => l.y));
    const maxX = Math.max(...L.map((l) => l.x + l.w));
    const maxY = Math.max(...L.map((l) => l.y + l.h));
    const { W, H } = viewSize();
    const k = Math.min(1.4, 0.92 * Math.min(W / (maxX - minX + 80), H / (maxY - minY + 80)));
    const target = {
      k,
      x: (W - (minX + maxX) * k) / 2,
      y: (H - (minY + maxY) * k) / 2,
    };
    if (animate) animateTo(target);
    else setTf(target);
  }, [animateTo]);

  const zoomToNode = useCallback((id: string) => {
    const l = byIdRef.current.get(id);
    if (!l) return;
    const { W, H } = viewSize();
    const k = Math.min(2.2, Math.max(0.35,
      0.62 * Math.min(W / (l.w + 120), H / (l.h + 120))));
    animateTo({
      k,
      x: W / 2 - (l.x + l.w / 2) * k,
      y: H / 2 - (l.y + l.h / 2) * k,
    });
  }, [animateTo]);

  // navigation focus requests (cross-links, search, tree, breadcrumb)
  const lastFocus = useRef(0);
  useEffect(() => {
    if (!focusReq || focusReq.seq === lastFocus.current) return;
    if (byIdRef.current.has(focusReq.id)) {
      lastFocus.current = focusReq.seq;
      zoomToNode(focusReq.id);
    }
    // if not yet laid out (ancestors just expanded), retry after layout
  }, [focusReq, laid, zoomToNode]);

  // camera follow after a manual expand (waits for the fresh layout)
  useEffect(() => {
    if (pendingFocus.current && byIdRef.current.has(pendingFocus.current)) {
      const id = pendingFocus.current;
      pendingFocus.current = null;
      zoomToNode(id);
    }
  }, [laid, zoomToNode]);

  // ---------------------------------------------------------- semantic zoom
  const zoomTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const applySemanticZoom = useCallback(() => {
    const k = tfRef.current.k;
    const L = laid;
    if (L.length === 0) return;
    if (L.length < MAX_VISIBLE) {
      // expand the most prominent collapsed container in view
      const { W, H } = viewSize();
      const inView = (l: Laid) => {
        const x = l.x * k + tfRef.current.x, y = l.y * k + tfRef.current.y;
        return x < W && y < H && x + l.w * k > 0 && y + l.h * k > 0;
      };
      const cand = L.filter((l) => !l.expanded && l.brief.child_count > 0 &&
        l.brief.level >= 1 && l.brief.kind !== "function" &&
        l.w * k > EXPAND_APPARENT_W && inView(l));
      if (cand.length > 0) {
        cand.sort((a, b) => b.w * b.h - a.w * a.h);
        for (const c of cand.slice(0, 3)) toggleExpand(c.id, true);
      }
    }
    // collapse containers that became too small to read
    const toCollapse = laid.filter((l) => l.expanded && l.w * k < COLLAPSE_APPARENT_W);
    for (const c of toCollapse) toggleExpand(c.id, false);
  }, [laid, toggleExpand]);

  const scheduleSemantic = useCallback(() => {
    if (zoomTimer.current) clearTimeout(zoomTimer.current);
    zoomTimer.current = setTimeout(applySemanticZoom, 260);
  }, [applySemanticZoom]);

  // ---------------------------------------------------------- input
  const onWheel = useCallback((e: React.WheelEvent) => {
    e.preventDefault();
    const el = svgRef.current!;
    const rect = el.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    const cur = tfRef.current;
    const factor = Math.pow(1.0015, -e.deltaY);
    const k = Math.min(4, Math.max(0.04, cur.k * factor));
    // zoom about the cursor
    setTf({
      k,
      x: mx - ((mx - cur.x) / cur.k) * k,
      y: my - ((my - cur.y) / cur.k) * k,
    });
    scheduleSemantic();
  }, [scheduleSemantic]);

  const drag = useRef<{ sx: number; sy: number; ox: number; oy: number } | null>(null);
  const onPointerDown = useCallback((e: React.PointerEvent) => {
    if (e.button !== 0) return;
    drag.current = { sx: e.clientX, sy: e.clientY, ox: tfRef.current.x, oy: tfRef.current.y };
    (e.target as Element).setPointerCapture?.(e.pointerId);
    setPanning(true);
  }, []);
  const onPointerMove = useCallback((e: React.PointerEvent) => {
    if (!drag.current) return;
    setTf({
      ...tfRef.current,
      x: drag.current.ox + (e.clientX - drag.current.sx),
      y: drag.current.oy + (e.clientY - drag.current.sy),
    });
  }, []);
  const onPointerUp = useCallback(() => {
    drag.current = null;
    setPanning(false);
  }, []);

  const clickTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onNodeClick = useCallback((l: Laid, e: React.MouseEvent) => {
    e.stopPropagation();
    if (clickTimer.current) clearTimeout(clickTimer.current);
    clickTimer.current = setTimeout(() => {
      navigateTo(l.id, { focusCanvas: false });
    }, 220);
  }, [navigateTo]);

  const onNodeDblClick = useCallback((l: Laid, e: React.MouseEvent) => {
    e.stopPropagation();
    if (clickTimer.current) clearTimeout(clickTimer.current);
    if (l.brief.child_count > 0 && l.brief.level >= 1) {
      const willExpand = !expanded.has(l.id);
      toggleExpand(l.id);
      if (willExpand) pendingFocus.current = l.id;
    } else {
      navigateTo(l.id, { focusCanvas: false });
    }
  }, [expanded, toggleExpand, navigateTo]);

  // ---------------------------------------------------------- rendering
  const k = tf.k;
  const nodes = useMemo(() =>
    [...laid].sort((a, b) => a.depth - b.depth), [laid]);

  const hoverNeighbors = useMemo(() => {
    if (!hover) return null;
    const s = new Set<string>([hover]);
    for (const e of edges) {
      if (e.src === hover) s.add(e.dst);
      if (e.dst === hover) s.add(e.src);
    }
    return s;
  }, [hover, edges]);

  if (!ready) {
    return <div className="canvas-wrap"><div className="canvas-empty">
      {repo ? "Indexing…" : "No repository selected"}
    </div></div>;
  }

  return (
    <div className="canvas-wrap">
      <svg
        ref={svgRef}
        className={`canvas-svg${panning ? " panning" : ""}`}
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onDoubleClick={() => fitToView(laid)}
      >
        <defs>
          {Object.entries(EDGE_COLOR).map(([kind, color]) => (
            <marker key={kind} id={`arrow-${kind}`} viewBox="0 0 10 10"
              refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 9 5 L 0 9 z" fill={color} />
            </marker>
          ))}
        </defs>
        <g transform={`translate(${tf.x},${tf.y}) scale(${k})`}>
          {/* edges under nodes */}
          {edges.map((e, i) => {
            const dx = Math.max(40, Math.abs(e.x2 - e.x1) * 0.45);
            const dim = hoverNeighbors && !(hoverNeighbors.has(e.src) && hoverNeighbors.has(e.dst));
            const w = Math.min(5, 1 + Math.log2(1 + e.count)) / Math.sqrt(k);
            return (
              <path key={i}
                d={`M ${e.x1} ${e.y1} C ${e.x1 + (e.x2 >= e.x1 ? dx : -dx)} ${e.y1}, ${e.x2 + (e.x2 >= e.x1 ? -dx : dx)} ${e.y2}, ${e.x2} ${e.y2}`}
                fill="none"
                stroke={EDGE_COLOR[e.kind]}
                strokeWidth={w}
                opacity={dim ? 0.08 : 0.85}
                markerEnd={k > 0.25 ? `url(#arrow-${e.kind})` : undefined}
              />
            );
          })}
          {nodes.map((l) => (
            <NodeBox key={l.id} l={l} k={k}
              selected={l.id === selectedId}
              dimmed={!!hoverNeighbors && !hoverNeighbors.has(l.id)}
              onClick={onNodeClick}
              onDblClick={onNodeDblClick}
              onHover={setHover}
              onToggle={(id) => {
                const willExpand = !expanded.has(id);
                toggleExpand(id);
                if (willExpand) pendingFocus.current = id;
              }}
            />
          ))}
        </g>
      </svg>

      <div className="canvas-hud">
        <button className="hud-btn" title="Zoom in"
          onClick={() => animateTo({ ...tfRef.current, k: Math.min(4, tf.k * 1.5) })}>+</button>
        <button className="hud-btn" title="Zoom out"
          onClick={() => { animateTo({ ...tfRef.current, k: Math.max(0.04, tf.k / 1.5) }); scheduleSemantic(); }}>−</button>
        <button className="hud-btn" title="Fit to view" onClick={() => fitToView(laid)}>⛶</button>
        <button className="hud-btn" title="Collapse all" onClick={collapseAll}>⊟</button>
        {loading && <div className="hud-btn" style={{ cursor: "default" }}><div className="spinner" /></div>}
      </div>

      <div className="canvas-legend">
        <div className="li"><div className="sw" style={{ background: EDGE_COLOR.calls }} />calls</div>
        <div className="li"><div className="sw" style={{ background: EDGE_COLOR.imports }} />imports</div>
        <div className="li"><div className="sw" style={{ background: EDGE_COLOR.inherits }} />inherits</div>
        <div className="li" style={{ opacity: 0.7 }}>double-click / zoom to expand</div>
      </div>
    </div>
  );
}

// ================================================================ node box

function NodeBox({ l, k, selected, dimmed, onClick, onDblClick, onHover, onToggle }: {
  l: Laid; k: number; selected: boolean; dimmed: boolean;
  onClick: (l: Laid, e: React.MouseEvent) => void;
  onDblClick: (l: Laid, e: React.MouseEvent) => void;
  onHover: (id: string | null) => void;
  onToggle: (id: string) => void;
}) {
  const c = kindColor(l.brief.kind);
  const apparentW = l.w * k;
  const showLabel = apparentW > 34;
  const showSub = apparentW > 130 && !l.expanded;
  const b = l.brief;
  const depth = l.depth;

  const fill = l.expanded
    ? `rgba(16, 22, 38, ${Math.max(0.25, 0.62 - depth * 0.13)})`
    : depth % 2 === 0 ? "#131b2e" : "#16203a";

  const sub = [
    b.lang, b.loc ? `${b.loc.toLocaleString()} loc` : null,
    b.child_count > 0 && !l.expanded ? `${b.child_count} inside` : null,
  ].filter(Boolean).join(" · ");

  return (
    <g
      onMouseEnter={() => onHover(l.id)}
      onMouseLeave={() => onHover(null)}
      onClick={(e) => onClick(l, e)}
      onDoubleClick={(e) => onDblClick(l, e)}
      onPointerDown={(e) => e.stopPropagation()}
      style={{ cursor: "pointer" }}
      opacity={dimmed ? 0.3 : 1}
    >
      <rect className="node-box"
        x={l.x} y={l.y} width={l.w} height={l.h}
        rx={l.expanded ? 12 : 9}
        fill={fill}
        stroke={selected ? "#93c5fd" : c}
        strokeOpacity={selected ? 1 : l.expanded ? 0.55 : 0.8}
        strokeWidth={(selected ? 2.4 : 1.3) / Math.max(0.35, Math.sqrt(k))}
      />
      {l.expanded && (
        <rect x={l.x} y={l.y} width={l.w} height={30} rx={12}
          fill={c} opacity={0.10} pointerEvents="none" />
      )}
      {showLabel && (
        <text className="node-label"
          x={l.x + 12} y={l.y + (l.expanded ? 21 : l.h / 2 + (showSub ? -4 : 4))}
          fontSize={l.expanded ? 14 : 12.5}
          fontWeight={l.expanded ? 650 : 550}
          fill={selected ? "#ffffff" : "#d7e0f2"}
        >
          {b.name}{l.truncated > 0 && l.expanded ? `  (+${l.truncated} more)` : ""}
        </text>
      )}
      {showSub && sub && (
        <text className="node-sub"
          x={l.x + 12} y={l.y + l.h / 2 + 13}
          fontSize={10} fill="#8b98b8">
          {sub}
        </text>
      )}
      {/* kind glyph */}
      {showLabel && !l.expanded && (
        <circle cx={l.x + l.w - 13} cy={l.y + 13} r={4} fill={c} opacity={0.9} />
      )}
      {/* expand / collapse control */}
      {b.child_count > 0 && b.level >= 1 && apparentW > 60 && (
        <g
          onClick={(e) => { e.stopPropagation(); onToggle(l.id); }}
          onDoubleClick={(e) => e.stopPropagation()}
          style={{ cursor: "pointer" }}
        >
          <rect x={l.x + l.w - 26} y={l.y + l.h - 24} width={20} height={18}
            rx={5} fill="#1b2848" stroke="#2c3b5e" strokeWidth={1 / Math.sqrt(k)} />
          <text x={l.x + l.w - 16} y={l.y + l.h - 11}
            textAnchor="middle" fontSize={12} fill="#8b98b8" pointerEvents="none">
            {l.expanded ? "−" : "+"}
          </text>
        </g>
      )}
    </g>
  );
}
