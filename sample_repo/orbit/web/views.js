/**
 * Pure render functions: state in, DOM out. No fetches, no globals —
 * app.js owns data flow and passes callbacks down.
 */

import { el, fmtDate } from "./dom.js";

const STATUS_FLOW = { todo: "doing", doing: "done", done: "archived" };
const STATUS_LABEL = { todo: "Start", doing: "Finish", done: "Archive" };

/** Colored pill showing a task's priority. */
export function priorityBadge(priority) {
  return el("span", { class: `badge badge-${priority}` }, priority);
}

/** One <li> row: title, badges, advance/delete buttons. */
export function renderTaskRow(task, { onAdvance, onDelete }) {
  const next = STATUS_FLOW[task.status];
  const actions = [];
  if (next) {
    actions.push(el("button", {
      class: "btn btn-advance",
      onclick: () => onAdvance(task, next),
    }, STATUS_LABEL[task.status]));
  }
  actions.push(el("button", {
    class: "btn btn-delete",
    onclick: () => onDelete(task),
  }, "✕"));

  return el("li", { class: `task task-${task.status}`, "data-id": task.id },
    el("div", { class: "task-main" },
      el("span", { class: "task-title" }, task.title),
      priorityBadge(task.priority),
      el("span", { class: "task-date" }, fmtDate(task.created_at)),
    ),
    el("div", { class: "task-actions" }, actions),
  );
}

/** The whole board: sections per status, each an <ul> of rows. */
export function renderTaskList(tasks, handlers) {
  const byStatus = { todo: [], doing: [], done: [] };
  for (const t of tasks) {
    if (byStatus[t.status]) byStatus[t.status].push(t);
  }
  return el("div", { class: "board" },
    Object.entries(byStatus).map(([status, items]) =>
      el("section", { class: "column" },
        el("h2", {}, `${status} (${items.length})`),
        el("ul", { class: "task-list" },
          items.map((t) => renderTaskRow(t, handlers))),
      )),
  );
}

/** Header strip: total / by-status counts from the /api/stats payload. */
export function renderStats(stats) {
  const parts = Object.entries(stats.by_status)
    .map(([status, n]) => `${status}: ${n}`)
    .join(" · ");
  return el("div", { class: "stats" },
    el("strong", {}, `${stats.total} tasks`),
    el("span", {}, parts),
  );
}

/** Dismissible red banner for ApiError messages. */
export function renderError(message, onDismiss) {
  return el("div", { class: "error-banner" },
    el("span", {}, message),
    el("button", { class: "btn", onclick: onDismiss }, "dismiss"),
  );
}
