/** Breadcrumb: where you are in the L4→L0 hierarchy; every crumb jumps. */
import { useStore } from "../state";

const LEVEL_TAG = ["L0", "L1", "L2", "L3", "L4"];

export default function Breadcrumb() {
  const { selection, navigateTo, repos, repo } = useStore();
  const crumbs = selection.unit?.breadcrumb ?? [];
  const repoName = repos.find((r) => r.id === repo)?.name;

  return (
    <div className="crumbbar">
      {crumbs.length === 0 && (
        <span className="crumb current">
          {repoName ?? "—"} <span className="lvl">map</span>
        </span>
      )}
      {crumbs.map((c, i) => {
        const last = i === crumbs.length - 1;
        return (
          <span key={c.id} style={{ display: "inline-flex", alignItems: "center" }}>
            {i > 0 && <span className="crumb-sep">›</span>}
            <span
              className={`crumb${last ? " current" : ""}`}
              onClick={() => navigateTo(c.id)}
              title={c.qname || c.name}
            >
              {c.name}
              <span className="lvl">{LEVEL_TAG[c.level] ?? `L${c.level}`}</span>
            </span>
          </span>
        );
      })}
      <span className="crumb-hint">
        semantic zoom: scroll to dive, double-click to expand, click links to travel
      </span>
    </div>
  );
}
