/** Indexing progress overlay for the current repo. */
import { useStore } from "../state";

export default function Progress() {
  const { job, repos, repo } = useStore();
  const cur = repos.find((r) => r.id === repo);
  const active = job && job.state !== "done" && (!cur || cur.state !== "ready");
  if (!active) return null;

  const pct = job.total > 0 ? Math.round((job.done / job.total) * 100) : null;
  const failed = job.state === "error";

  return (
    <div className="overlay">
      <div className="progress-card">
        <h3>{failed ? "Indexing failed" : "Indexing repository"}</h3>
        <div className="msg" style={failed ? { color: "var(--danger)" } : undefined}>
          {failed ? (job.error ?? "unknown error")
            : `${job.state}${pct !== null ? ` · ${job.done}/${job.total}` : ""} — ${job.message ?? ""}`}
        </div>
        {!failed && (
          <div className="progress-track">
            <div
              className={`progress-fill${pct === null ? " indet" : ""}`}
              style={{ width: pct === null ? undefined : `${pct}%` }}
            />
          </div>
        )}
      </div>
    </div>
  );
}
