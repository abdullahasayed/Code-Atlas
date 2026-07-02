/** File-tree sidebar: direct navigation to any module or file. */
import { useState } from "react";
import { TreeNode } from "../api";
import { useStore } from "../state";

export default function Sidebar() {
  const { tree, job } = useStore();

  return (
    <div className="sidebar">
      <h3>Explorer</h3>
      {!tree && (
        <div style={{ padding: "6px 12px", color: "var(--fg-dim)", fontSize: 12.5 }}>
          {job ? `${job.message ?? "indexing…"}` : "Loading tree…"}
        </div>
      )}
      {tree?.children?.map((c) => <Node key={c.path || c.name} node={c} depth={0} />)}
    </div>
  );
}

function Node({ node, depth }: { node: TreeNode; depth: number }) {
  const { navigateTo, selection } = useStore();
  const [open, setOpen] = useState(depth < 1);
  const isDir = node.type === "dir";
  const selPath = selection.unit?.unit.path;
  const isSel = !isDir && selPath === node.path;

  const onClick = () => {
    if (isDir) {
      setOpen(!open);
      if (node.unit_id) navigateTo(node.unit_id, { focusCanvas: true });
    } else if (node.unit_id) {
      navigateTo(node.unit_id);
    }
  };

  return (
    <div className="tree-node">
      <div className={`tree-row${isSel ? " sel" : ""}`} onClick={onClick}
        title={node.path}>
        <span className={`arrow${open && isDir ? " open" : ""}`}>
          {isDir ? "▶" : ""}
        </span>
        <span style={{ opacity: isDir ? 1 : 0.9 }}>
          {isDir ? "📁" : "▤"}&nbsp; {node.name}
        </span>
        {!isDir && node.loc ? <span className="loc">{node.loc}</span> : null}
      </div>
      {isDir && open && (
        <div className="tree-kids">
          {node.children?.map((c) => (
            <Node key={c.path || c.name} node={c} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  );
}
