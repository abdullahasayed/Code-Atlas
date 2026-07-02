/**
 * App-wide state: current repo, selection, canvas expansion set, navigation.
 *
 * navigateTo(unitId) is the single entry point used by canvas clicks, tree
 * clicks, search hits, breadcrumb jumps and explanation cross-links — it
 * loads the unit, expands its ancestors on the canvas, and asks the canvas
 * to re-center. That one function is what makes every reference clickable.
 */
import {
  createContext, useCallback, useContext, useEffect, useMemo, useRef, useState,
} from "react";
import {
  api, BackendInfo, Brief, ExplanationResp, LinksResp, RepoInfo, StatusResp,
  TreeNode, UnitResp,
} from "./api";

export interface Selection {
  unit: UnitResp | null;
  explanation: ExplanationResp | null;
  links: LinksResp | null;
  loading: boolean;
  error: string | null;
  /** For L0 blocks: highlight range inside the parent function's source. */
  blockRange: [number, number] | null;
}

interface Store {
  repos: RepoInfo[];
  backend: BackendInfo | null;
  repo: string | null;
  tree: TreeNode | null;
  job: StatusResp | null;          // active indexing job for current repo
  selection: Selection;
  expanded: Set<string>;
  focusReq: { id: string; seq: number } | null;
  graphVersion: number;            // bump => canvas refetches root
  selectRepo: (rid: string) => void;
  navigateTo: (unitId: string, opts?: { focusCanvas?: boolean }) => void;
  toggleExpand: (id: string, on?: boolean) => void;
  collapseAll: () => void;
  addRepo: (source: string) => Promise<string>;
  refreshRepos: () => void;
  regenerate: (unitId: string) => void;
}

const Ctx = createContext<Store>(null as unknown as Store);
export const useStore = () => useContext(Ctx);

const EMPTY_SEL: Selection = {
  unit: null, explanation: null, links: null,
  loading: false, error: null, blockRange: null,
};

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const [repos, setRepos] = useState<RepoInfo[]>([]);
  const [backend, setBackend] = useState<BackendInfo | null>(null);
  const [repo, setRepo] = useState<string | null>(null);
  const [tree, setTree] = useState<TreeNode | null>(null);
  const [job, setJob] = useState<StatusResp | null>(null);
  const [selection, setSelection] = useState<Selection>(EMPTY_SEL);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [focusReq, setFocusReq] = useState<{ id: string; seq: number } | null>(null);
  const [graphVersion, setGraphVersion] = useState(0);
  const seq = useRef(0);
  const selToken = useRef(0);
  const expCache = useRef(new Map<string, ExplanationResp>());

  const refreshRepos = useCallback(() => {
    api.repos().then((r) => {
      setRepos(r.repos);
      setBackend(r.backend);
      setRepo((cur) => {
        if (cur && r.repos.some((x) => x.id === cur)) return cur;
        const ready = r.repos.filter((x) => x.state === "ready");
        const sample = ready.find((x) => x.sample);
        return (sample ?? ready[0] ?? r.repos[0])?.id ?? null;
      });
    }).catch(() => { /* server not up yet; poller below retries */ });
  }, []);

  useEffect(() => { refreshRepos(); }, [refreshRepos]);

  // Poll while the current repo is still indexing (or repo list empty).
  useEffect(() => {
    const cur = repos.find((r) => r.id === repo);
    const indexing = !cur || cur.state !== "ready";
    if (!indexing) { setJob(null); return; }
    const t = setInterval(async () => {
      if (!repo) { refreshRepos(); return; }
      try {
        const s = await api.status(repo);
        setJob(s);
        if (s.state === "done" || s.state === "error") {
          refreshRepos();
          if (s.state === "done") setGraphVersion((v) => v + 1);
        }
      } catch { refreshRepos(); }
    }, 800);
    return () => clearInterval(t);
  }, [repo, repos, refreshRepos]);

  // Load the file tree when the repo becomes ready.
  useEffect(() => {
    setTree(null);
    setSelection(EMPTY_SEL);
    setExpanded(new Set());
    expCache.current.clear();
    const cur = repos.find((r) => r.id === repo);
    if (repo && cur?.state === "ready") {
      api.tree(repo).then(setTree).catch(() => setTree(null));
      setGraphVersion((v) => v + 1);
    }
  }, [repo, repos.map((r) => `${r.id}:${r.state}`).join(",")]);

  const selectRepo = useCallback((rid: string) => setRepo(rid), []);

  const navigateTo = useCallback((unitId: string, opts?: { focusCanvas?: boolean }) => {
    if (!repo) return;
    const rid = repo;
    const token = ++selToken.current;
    setSelection((s) => ({ ...s, loading: true, error: null }));
    (async () => {
      try {
        const unit = await api.unit(rid, unitId);
        if (selToken.current !== token) return;

        // L0 block: show the parent function's code with the block highlighted
        let blockRange: [number, number] | null = null;
        let displayUnit = unit;
        if (unit.unit.kind === "block") {
          blockRange = [unit.unit.start_line ?? 0, unit.unit.end_line ?? 0];
          const parentId = unit.breadcrumb[unit.breadcrumb.length - 2]?.id;
          if (parentId) {
            const parent = await api.unit(rid, parentId);
            if (selToken.current !== token) return;
            displayUnit = {
              ...unit,
              code: parent.code,
              children: parent.children,
              codeStart: parent.unit.start_line ?? 1,
            };
          }
        }

        setSelection({
          unit: displayUnit, explanation: expCache.current.get(unitId) ?? null,
          links: null, loading: true, error: null, blockRange,
        });

        // expand canvas ancestors so the unit (or its container) is visible
        setExpanded((old) => {
          const next = new Set(old);
          for (const b of unit.breadcrumb) {
            if (b.id !== unitId && b.level >= 1) next.add(b.id);
          }
          return next;
        });
        if (opts?.focusCanvas !== false) {
          // focus the deepest canvas-visible unit (blocks live in source panel)
          const target = unit.unit.kind === "block"
            ? unit.breadcrumb[unit.breadcrumb.length - 2]?.id ?? unitId
            : unitId;
          setFocusReq({ id: target, seq: ++seq.current });
        }

        const [exp, links] = await Promise.all([
          expCache.current.has(unitId)
            ? Promise.resolve(expCache.current.get(unitId)!)
            : api.explanation(rid, unitId),
          api.links(rid, unitId).catch(() => null),
        ]);
        if (selToken.current !== token) return;
        expCache.current.set(unitId, exp);
        setSelection((s) => ({ ...s, explanation: exp, links, loading: false }));
      } catch (e) {
        if (selToken.current !== token) return;
        setSelection((s) => ({
          ...s, loading: false,
          error: e instanceof Error ? e.message : String(e),
        }));
      }
    })();
  }, [repo]);

  const toggleExpand = useCallback((id: string, on?: boolean) => {
    setExpanded((old) => {
      const next = new Set(old);
      const want = on ?? !next.has(id);
      if (want) next.add(id);
      else {
        next.delete(id);
      }
      return next;
    });
  }, []);

  const collapseAll = useCallback(() => setExpanded(new Set()), []);

  const addRepo = useCallback(async (source: string) => {
    const { id } = await api.addRepo(source);
    refreshRepos();
    setRepo(id);
    return id;
  }, [refreshRepos]);

  const regenerate = useCallback((unitId: string) => {
    if (!repo) return;
    setSelection((s) => ({ ...s, loading: true }));
    api.explanation(repo, unitId, true)
      .then((exp) => {
        expCache.current.set(unitId, exp);
        setSelection((s) =>
          s.unit && s.unit.unit.id === unitId
            ? { ...s, explanation: exp, loading: false }
            : s);
      })
      .catch((e) => setSelection((s) => ({
        ...s, loading: false,
        error: e instanceof Error ? e.message : String(e),
      })));
  }, [repo]);

  const value = useMemo<Store>(() => ({
    repos, backend, repo, tree, job, selection, expanded, focusReq,
    graphVersion, selectRepo, navigateTo, toggleExpand, collapseAll,
    addRepo, refreshRepos, regenerate,
  }), [repos, backend, repo, tree, job, selection, expanded, focusReq,
       graphVersion, selectRepo, navigateTo, toggleExpand, collapseAll,
       addRepo, refreshRepos, regenerate]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Language + kind color helpers shared by canvas, tree and chips. */
export const KIND_COLOR: Record<string, string> = {
  system: "#f472b6",
  module: "#f59e0b",
  file: "#60a5fa",
  class: "#7c6ff0",
  function: "#34d399",
  block: "#8b98b8",
  external: "#5c6884",
};

export const KIND_ICON: Record<string, string> = {
  system: "◉", module: "▣", file: "▤", class: "◆", function: "ƒ",
  block: "≡", external: "⬡",
};

export function kindColor(kind: string): string {
  return KIND_COLOR[kind] ?? "#8b98b8";
}
