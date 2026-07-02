/**
 * Nested layered layout for the semantic-zoom canvas.
 *
 * Every expanded container arranges its children in dependency columns
 * (longest-path layering over the aggregated edges among them), so the map
 * reads left → right along the dependency flow at every level. Containers
 * grow to fit their laid-out children; collapsed nodes are fixed-size cards.
 */
import { Brief, GraphEdge } from "../api";

export interface CNode {
  brief: Brief;
  expanded: boolean;
  children: CNode[];         // populated when expanded
  edges: GraphEdge[];        // edges among children (from /graph)
  truncated: number;         // how many children were hidden for legibility
}

export interface Laid {
  id: string;
  brief: Brief;
  x: number; y: number; w: number; h: number;   // world coords
  depth: number;
  expanded: boolean;
  truncated: number;
}

const PAD = 18;             // container inner padding
const HEADER = 34;          // container title bar height
const GAP_X = 46;           // gap between dependency columns
const GAP_Y = 14;           // gap between nodes in a column

export function leafSize(b: Brief): { w: number; h: number } {
  const nm = Math.min(b.name.length, 26);
  switch (b.kind) {
    case "function": return { w: Math.max(120, 62 + nm * 7.2), h: 44 };
    case "class":    return { w: Math.max(130, 70 + nm * 7.4), h: 50 };
    case "file":     return { w: Math.max(150, 78 + nm * 7.4), h: 56 };
    case "module":   return { w: Math.max(170, 88 + nm * 7.6), h: 62 };
    case "system":   return { w: Math.max(190, 96 + nm * 8), h: 66 };
    default:          return { w: Math.max(110, 56 + nm * 6.8), h: 38 };
  }
}

interface Sized {
  node: CNode;
  w: number; h: number;
  kids: Placed[];            // relative positions inside (if expanded)
}

interface Placed extends Sized { x: number; y: number; }

/** Longest-path layering with cheap cycle tolerance. */
function layers(ids: string[], edges: GraphEdge[]): Map<string, number> {
  const layer = new Map<string, number>(ids.map((i) => [i, 0]));
  const idSet = new Set(ids);
  const es = edges.filter((e) => idSet.has(e.src) && idSet.has(e.dst) && e.src !== e.dst);
  // relax repeatedly; cap iterations to tolerate cycles
  for (let iter = 0; iter < 8; iter++) {
    let changed = false;
    for (const e of es) {
      const want = (layer.get(e.src) ?? 0) + 1;
      if (want > (layer.get(e.dst) ?? 0) && want < 12) {
        layer.set(e.dst, want);
        changed = true;
      }
    }
    if (!changed) break;
  }
  return layer;
}

function arrange(children: Sized[], edges: GraphEdge[]): { placed: Placed[]; w: number; h: number } {
  if (children.length === 0) return { placed: [], w: 0, h: 0 };
  const ids = children.map((c) => c.node.brief.id);
  const lay = layers(ids, edges);
  const connected = new Set<string>();
  for (const e of edges) { connected.add(e.src); connected.add(e.dst); }

  // group into columns; isolated nodes round-robin across columns to balance
  const maxLayer = Math.max(0, ...ids.filter((i) => connected.has(i)).map((i) => lay.get(i) ?? 0));
  const cols: Sized[][] = Array.from({ length: maxLayer + 1 }, () => []);
  const isolated: Sized[] = [];
  for (const c of children) {
    if (connected.has(c.node.brief.id)) cols[lay.get(c.node.brief.id) ?? 0].push(c);
    else isolated.push(c);
  }
  // wide containers first within a column for stable, tidy stacks
  for (const col of cols) col.sort((a, b) => b.h - a.h || b.w - a.w);
  isolated.sort((a, b) => b.h * b.w - a.h * a.w);
  const colHeights = cols.map((col) =>
    col.reduce((s, c) => s + c.h + GAP_Y, 0));
  for (const c of isolated) {
    // if everything is isolated, aim for a roughly square grid
    let target = 0;
    if (connected.size === 0) {
      const perCol = Math.ceil(Math.sqrt(children.length * 0.7));
      if (cols[cols.length - 1].length >= perCol) cols.push([]), colHeights.push(0);
      target = cols.length - 1;
    } else {
      target = colHeights.indexOf(Math.min(...colHeights));
    }
    cols[target].push(c);
    colHeights[target] += c.h + GAP_Y;
  }

  const placed: Placed[] = [];
  let x = 0;
  const totalH = Math.max(...cols.map((col) =>
    col.reduce((s, c) => s + c.h, 0) + GAP_Y * Math.max(0, col.length - 1)), 0);
  for (const col of cols) {
    if (col.length === 0) continue;
    const colW = Math.max(...col.map((c) => c.w));
    const colH = col.reduce((s, c) => s + c.h, 0) + GAP_Y * Math.max(0, col.length - 1);
    let y = (totalH - colH) / 2;   // vertically center each column
    for (const c of col) {
      placed.push({ ...c, x: x + (colW - c.w) / 2, y });
      y += c.h + GAP_Y;
    }
    x += colW + GAP_X;
  }
  return { placed, w: Math.max(0, x - GAP_X), h: totalH };
}

function measure(node: CNode): Sized {
  if (!node.expanded || node.children.length === 0) {
    const { w, h } = leafSize(node.brief);
    return { node, w, h, kids: [] };
  }
  const kidSized = node.children.map(measure);
  const { placed, w, h } = arrange(kidSized, node.edges);
  return {
    node,
    w: Math.max(w + PAD * 2, leafSize(node.brief).w + 40),
    h: h + PAD * 2 + HEADER,
    kids: placed,
  };
}

/** Flatten the measured tree into absolutely-positioned rectangles. */
export function layoutTree(root: CNode): { laid: Laid[]; byId: Map<string, Laid> } {
  const laid: Laid[] = [];
  const byId = new Map<string, Laid>();
  const rootSized = measure(root);

  const walk = (s: Sized, ox: number, oy: number, depth: number) => {
    const l: Laid = {
      id: s.node.brief.id, brief: s.node.brief,
      x: ox, y: oy, w: s.w, h: s.h,
      depth, expanded: s.node.expanded && s.kids.length > 0,
      truncated: s.node.truncated,
    };
    laid.push(l);
    byId.set(l.id, l);
    for (const k of s.kids) {
      walk(k, ox + PAD + k.x, oy + HEADER + PAD + k.y, depth + 1);
    }
  };

  // the root itself is invisible; place its children directly in world space
  for (const k of rootSized.kids) walk(k, k.x, k.y, 0);
  // single collapsed root child (fresh repo): still show it
  if (rootSized.kids.length === 0 && root.children.length === 0) {
    walk(rootSized, 0, 0, 0);
  }
  return { laid, byId };
}

/** Endpoint set for edge aggregation = all *collapsed* visible nodes. */
export function collapsedVisible(laid: Laid[]): string[] {
  return laid.filter((l) => !l.expanded).map((l) => l.id);
}

export interface EdgePath {
  src: string; dst: string;
  x1: number; y1: number; x2: number; y2: number;
  count: number;
  kind: string;
}

/** Compute drawable edge segments between laid nodes (border-to-border). */
export function edgePaths(
  edges: GraphEdge[], byId: Map<string, Laid>,
): EdgePath[] {
  const out: EdgePath[] = [];
  for (const e of edges) {
    const a = byId.get(e.src);
    const b = byId.get(e.dst);
    if (!a || !b) continue;
    const acx = a.x + a.w / 2, acy = a.y + a.h / 2;
    const bcx = b.x + b.w / 2, bcy = b.y + b.h / 2;
    // exit/enter on left/right borders facing each other
    const x1 = acx < bcx ? a.x + a.w : a.x;
    const x2 = acx < bcx ? b.x : b.x + b.w;
    out.push({
      src: e.src, dst: e.dst,
      x1, y1: acy, x2, y2: bcy,
      count: e.count,
      kind: e.kinds.includes("imports") ? "imports"
        : e.kinds.includes("inherits") ? "inherits" : "calls",
    });
  }
  return out;
}
