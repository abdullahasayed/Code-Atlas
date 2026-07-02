/** Syntax highlighting: hljs core + the languages CodeAtlas parses, plus a
 * per-line splitter that keeps span markup balanced on every line. */
import hljs from "highlight.js/lib/core";
import python from "highlight.js/lib/languages/python";
import javascript from "highlight.js/lib/languages/javascript";
import typescript from "highlight.js/lib/languages/typescript";
import java from "highlight.js/lib/languages/java";
import go from "highlight.js/lib/languages/go";
import c from "highlight.js/lib/languages/c";
import cpp from "highlight.js/lib/languages/cpp";
import rust from "highlight.js/lib/languages/rust";
import ruby from "highlight.js/lib/languages/ruby";
import php from "highlight.js/lib/languages/php";
import csharp from "highlight.js/lib/languages/csharp";
import swift from "highlight.js/lib/languages/swift";
import kotlin from "highlight.js/lib/languages/kotlin";
import bash from "highlight.js/lib/languages/bash";
import json from "highlight.js/lib/languages/json";
import yaml from "highlight.js/lib/languages/yaml";
import xml from "highlight.js/lib/languages/xml";
import css from "highlight.js/lib/languages/css";
import markdown from "highlight.js/lib/languages/markdown";
import sql from "highlight.js/lib/languages/sql";

const REG: Record<string, unknown> = {
  python, javascript, typescript, java, go, c, cpp, rust, ruby, php,
  csharp, swift, kotlin, bash, json, yaml, xml, css, markdown, sql,
};
for (const [name, lang] of Object.entries(REG)) {
  hljs.registerLanguage(name, lang as Parameters<typeof hljs.registerLanguage>[1]);
}

const ALIAS: Record<string, string> = {
  tsx: "typescript", jsx: "javascript", shell: "bash", html: "xml",
  scss: "css", less: "css", toml: "yaml", text: "plaintext",
};

/** Highlight `code`, returning balanced HTML per line. */
export function highlightLines(code: string, lang: string | null): string[] {
  const language = ALIAS[lang ?? ""] ?? lang ?? "";
  let html: string;
  try {
    html = language && hljs.getLanguage(language)
      ? hljs.highlight(code, { language }).value
      : escapeHtml(code);
  } catch {
    html = escapeHtml(code);
  }
  // split into lines, re-balancing spans that hljs lets cross newlines
  const lines = html.split("\n");
  const out: string[] = [];
  const open: string[] = [];   // span tags currently open across lines
  const tagRe = /<span[^>]*>|<\/span>/g;
  for (const line of lines) {
    const prefix = open.join("");
    let m: RegExpExecArray | null;
    tagRe.lastIndex = 0;
    while ((m = tagRe.exec(line)) !== null) {
      if (m[0] === "</span>") open.pop();
      else open.push(m[0]);
    }
    out.push(prefix + line + "</span>".repeat(open.length));
  }
  return out;
}

function escapeHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
