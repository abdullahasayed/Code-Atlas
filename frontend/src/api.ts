/** Typed client for the CodeAtlas API. */

export interface Brief {
  id: string;
  name: string;
  kind: string;
  level: number;
  qname: string;
  path: string;
  lang: string | null;
  loc: number;
  start_line: number | null;
  end_line: number | null;
  child_count: number;
  file_count: number | null;
  docstring: string | null;
}

export interface RepoInfo {
  id: string;
  name: string;
  source: string;
  state: string;
  counts: { files?: number; units?: number; loc?: number };
  langs: Record<string, number>;
  sample: boolean;
}

export interface BackendInfo {
  backend: string;
  is_llm: boolean;
  model: string | null;
}

export interface GraphEdge {
  src: string;
  dst: string;
  count: number;
  kinds: string[];
}

export interface GraphResp {
  node: Brief;
  chain: Brief[];
  children: Brief[];
  edges: GraphEdge[];
}

export interface TreeNode {
  name: string;
  type: "dir" | "file";
  path: string;
  unit_id?: string;
  lang?: string;
  loc?: number;
  children?: TreeNode[];
}

export interface UnitResp {
  unit: Brief;
  meta: Record<string, unknown>;
  code: string;
  children: Brief[];
  breadcrumb: Brief[];
  /** Client-side only: first line number of `code` when it isn't the unit's
      own span (used when showing a block inside its parent function). */
  codeStart?: number;
}

export interface ExplanationResp {
  unit_id: string;
  level: number;
  markdown: string;
  links: { id: string; label: string; kind: string; level: number }[];
  generated_by: string;
  model: string | null;
  cached: boolean;
  warning: string | null;
}

export interface LinksResp {
  callers: Brief[];
  callees: Brief[];
  imports: Brief[];
  imported_by: Brief[];
  inherits: Brief[];
  inherited_by: Brief[];
  externals: string[];
  parent: Brief | null;
  children: Brief[];
}

export interface StatusResp {
  state: string;
  done: number;
  total: number;
  message: string;
  error: string | null;
}

async function j<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body.detail) msg = String(body.detail);
    } catch { /* keep default */ }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  repos: () => j<{ repos: RepoInfo[]; backend: BackendInfo }>("/api/repos"),
  addRepo: (source: string) =>
    j<{ id: string }>("/api/repos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source }),
    }),
  status: (rid: string) => j<StatusResp>(`/api/repos/${rid}/status`),
  tree: (rid: string) => j<TreeNode>(`/api/repos/${rid}/tree`),
  graph: (rid: string, node: string) =>
    j<GraphResp>(`/api/repos/${rid}/graph?node=${encodeURIComponent(node)}`),
  edges: (rid: string, nodes: string[]) =>
    j<{ edges: GraphEdge[] }>(`/api/repos/${rid}/edges`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nodes }),
    }),
  unit: (rid: string, uid: string) => j<UnitResp>(`/api/repos/${rid}/units/${uid}`),
  explanation: (rid: string, uid: string, force = false) =>
    j<ExplanationResp>(
      `/api/repos/${rid}/units/${uid}/explanation${force ? "?force=1" : ""}`),
  links: (rid: string, uid: string) => j<LinksResp>(`/api/repos/${rid}/units/${uid}/links`),
  search: (rid: string, q: string) =>
    j<{ results: Brief[] }>(`/api/repos/${rid}/search?q=${encodeURIComponent(q)}`),
};
