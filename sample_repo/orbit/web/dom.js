/**
 * Tiny DOM utilities — the 30 lines of hyperscript that replace a framework
 * for an app this size.
 */

/**
 * el("div", {class: "row", onclick: fn}, child1, "text", …) → HTMLElement.
 * Attributes starting with "on" become listeners; the rest set attributes.
 */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (value !== null && value !== undefined) {
      node.setAttribute(key, value);
    }
  }
  for (const child of children.flat()) {
    node.append(child instanceof Node ? child : document.createTextNode(child));
  }
  return node;
}

/** Remove every child of a node (faster than innerHTML = ""). */
export function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

/** "3:07 pm, Jun 12" style timestamp for task rows. */
export function fmtDate(epochSeconds) {
  return new Date(epochSeconds * 1000).toLocaleString(undefined, {
    hour: "numeric", minute: "2-digit", month: "short", day: "numeric",
  });
}

/** Debounce: collapse a burst of calls into one, `wait` ms after the last. */
export function debounce(fn, wait = 250) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}
