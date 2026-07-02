/**
 * Thin fetch client for the Orbit API.
 *
 * Every method returns parsed JSON or throws ApiError with the server's
 * error message — callers in app.js never touch fetch() directly.
 */

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export class OrbitApi {
  constructor(baseUrl = "", token = null) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.token = token;
  }

  /** Core request helper: JSON in, JSON out, ApiError on non-2xx. */
  async request(method, path, body = null) {
    const headers = { "Content-Type": "application/json" };
    if (this.token) headers["Authorization"] = `Bearer ${this.token}`;
    const res = await fetch(this.baseUrl + path, {
      method,
      headers,
      body: body === null ? undefined : JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new ApiError(res.status, data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  listTasks(status = null) {
    const qs = status ? `?status=${encodeURIComponent(status)}` : "";
    return this.request("GET", `/api/tasks${qs}`);
  }

  createTask(title, priority = "normal") {
    return this.request("POST", "/api/tasks", { title, priority });
  }

  setStatus(id, status) {
    return this.request("POST", `/api/tasks/${id}/status`, { status });
  }

  deleteTask(id) {
    return this.request("DELETE", `/api/tasks/${id}`);
  }

  stats() {
    return this.request("GET", "/api/stats");
  }
}
