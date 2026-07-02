/**
 * Orbit web client entry point: owns state, wires views to the API.
 *
 * Data flow is one-directional: user action → OrbitApi call → refresh()
 * re-fetches → render() rebuilds the DOM. No virtual DOM, no diffing —
 * the board is small enough to redraw wholesale.
 */

import { OrbitApi, ApiError } from "./api.js";
import { el, clear, debounce } from "./dom.js";
import { renderTaskList, renderStats, renderError } from "./views.js";

/** Single mutable state bag for the page. */
function createState() {
  return { tasks: [], stats: null, error: null, filter: "" };
}

export class OrbitApp {
  constructor(rootNode, api = new OrbitApi()) {
    this.root = rootNode;
    this.api = api;
    this.state = createState();
    this.search = debounce((text) => {
      this.state.filter = text.toLowerCase();
      this.render();
    });
  }

  /** Fetch tasks + stats, then redraw. Called after every mutation. */
  async refresh() {
    try {
      const [tasks, stats] = await Promise.all([
        this.api.listTasks(),
        this.api.stats(),
      ]);
      this.state.tasks = tasks;
      this.state.stats = stats;
      this.state.error = null;
    } catch (err) {
      this.state.error = err instanceof ApiError
        ? err.message
        : "cannot reach the Orbit server";
    }
    this.render();
  }

  async addTask(title) {
    if (!title.trim()) return;
    try {
      await this.api.createTask(title.trim());
      await this.refresh();
    } catch (err) {
      this.showError(err);
    }
  }

  async advance(task, nextStatus) {
    try {
      await this.api.setStatus(task.id, nextStatus);
      await this.refresh();
    } catch (err) {
      this.showError(err);   // e.g. 409 from an illegal transition
    }
  }

  async remove(task) {
    try {
      await this.api.deleteTask(task.id);
      await this.refresh();
    } catch (err) {
      this.showError(err);
    }
  }

  showError(err) {
    this.state.error = err.message || String(err);
    this.render();
  }

  visibleTasks() {
    const q = this.state.filter;
    if (!q) return this.state.tasks;
    return this.state.tasks.filter((t) => t.title.toLowerCase().includes(q));
  }

  /** Full redraw from current state. */
  render() {
    clear(this.root);
    if (this.state.error) {
      this.root.append(renderError(this.state.error, () => {
        this.state.error = null;
        this.render();
      }));
    }
    if (this.state.stats) {
      this.root.append(renderStats(this.state.stats));
    }
    const form = el("form", {
      class: "add-form",
      onsubmit: (e) => {
        e.preventDefault();
        const input = form.querySelector("input[name=title]");
        this.addTask(input.value);
        input.value = "";
      },
    },
      el("input", { name: "title", placeholder: "New task…", autocomplete: "off" }),
      el("input", {
        name: "search", placeholder: "Filter…",
        oninput: (e) => this.search(e.target.value),
      }),
      el("button", { class: "btn btn-primary" }, "Add"),
    );
    this.root.append(form);
    this.root.append(renderTaskList(this.visibleTasks(), {
      onAdvance: (task, next) => this.advance(task, next),
      onDelete: (task) => this.remove(task),
    }));
  }
}

/** Mount the app onto #orbit-root once the DOM is ready. */
export function bootstrap() {
  const root = document.getElementById("orbit-root");
  const app = new OrbitApp(root);
  app.refresh();
  return app;
}

if (typeof document !== "undefined" && document.readyState !== "loading") {
  bootstrap();
} else if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", bootstrap);
}
