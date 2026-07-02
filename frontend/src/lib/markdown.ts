/** Markdown rendering for explanations, with [[unit_id|label]] cross-links. */
import { marked } from "marked";

marked.setOptions({ gfm: true, breaks: false });

const LINK = /\[\[([0-9a-f]{8,40})\|([^\]|]+)\]\]/g;

/** Render explanation markdown to HTML with clickable cross-link anchors. */
export function renderExplanation(md: string): string {
  const withLinks = md.replace(LINK, (_m, id, label) =>
    `<a class="xlink" data-unit="${id}">${label}</a>`);
  let html = marked.parse(withLinks) as string;
  // local app, but don't let generated content smuggle active elements
  html = html.replace(/<\s*(script|iframe|object|embed)[^>]*>[\s\S]*?<\s*\/\s*\1\s*>/gi, "");
  html = html.replace(/\son\w+="[^"]*"/gi, "");
  return html;
}
