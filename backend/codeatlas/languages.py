"""Language registry: extension detection, tree-sitter grammar loading, and
per-language node-type configuration that drives the generic extractor in
`parsing.py`.

Grammars come from the official per-language wheels (compiled, no network).
Every grammar import is guarded — a missing wheel just downgrades that
language to the regex fallback parser instead of breaking the app.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Optional

# ---------------------------------------------------------------- detection

EXT_LANG = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "tsx",
    ".java": "java",
    ".go": "go",
    ".c": "c", ".h": "c",
    ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
    ".rs": "rust",
    # Recognized-but-fallback languages: shown with structural file summaries.
    ".rb": "ruby", ".php": "php", ".cs": "csharp", ".swift": "swift", ".kt": "kotlin",
    ".scala": "scala", ".sh": "shell", ".bash": "shell", ".zsh": "shell",
    ".sql": "sql", ".r": "r", ".lua": "lua", ".pl": "perl", ".ex": "elixir",
    ".exs": "elixir", ".erl": "erlang", ".hs": "haskell", ".ml": "ocaml",
    ".vue": "vue", ".svelte": "svelte", ".dart": "dart", ".zig": "zig",
    ".json": "json", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml",
    ".md": "markdown", ".rst": "markdown", ".txt": "text",
    ".html": "html", ".htm": "html", ".css": "css", ".scss": "css", ".less": "css",
    ".xml": "xml", ".proto": "proto", ".graphql": "graphql", ".tf": "terraform",
    ".dockerfile": "docker", ".makefile": "make", ".cmake": "cmake",
}
SPECIAL_NAMES = {
    "dockerfile": "docker", "makefile": "make", "cmakelists.txt": "cmake",
    "gemfile": "ruby", "rakefile": "ruby", "build.gradle": "groovy",
}
# Languages whose content is code (gets parsed / counted as source):
CODE_LANGS = {
    "python", "javascript", "typescript", "tsx", "java", "go", "c", "cpp", "rust",
    "ruby", "php", "csharp", "swift", "kotlin", "scala", "shell", "sql", "r",
    "lua", "perl", "elixir", "erlang", "haskell", "ocaml", "vue", "svelte",
    "dart", "zig",
}
# Languages with a bundled tree-sitter grammar:
TS_LANGS = {"python", "javascript", "typescript", "tsx", "java", "go", "c", "cpp", "rust"}


def detect_language(filename: str) -> Optional[str]:
    low = filename.lower()
    if low in SPECIAL_NAMES:
        return SPECIAL_NAMES[low]
    for ext, lang in EXT_LANG.items():
        if low.endswith(ext):
            return lang
    return None


# ---------------------------------------------------------------- grammars

def _loaders() -> dict[str, Callable]:
    out: dict[str, Callable] = {}

    def reg(lang: str, fn: Callable):
        out[lang] = fn

    try:
        import tree_sitter_python as m
        reg("python", m.language)
    except ImportError:
        pass
    try:
        import tree_sitter_javascript as m
        reg("javascript", m.language)
    except ImportError:
        pass
    try:
        import tree_sitter_typescript as m
        reg("typescript", m.language_typescript)
        reg("tsx", m.language_tsx)
    except ImportError:
        pass
    try:
        import tree_sitter_java as m
        reg("java", m.language)
    except ImportError:
        pass
    try:
        import tree_sitter_go as m
        reg("go", m.language)
    except ImportError:
        pass
    try:
        import tree_sitter_c as m
        reg("c", m.language)
    except ImportError:
        pass
    try:
        import tree_sitter_cpp as m
        reg("cpp", m.language)
    except ImportError:
        pass
    try:
        import tree_sitter_rust as m
        reg("rust", m.language)
    except ImportError:
        pass
    return out


@lru_cache(maxsize=None)
def get_parser(lang: str):
    """Return a tree_sitter.Parser for `lang`, or None (=> regex fallback)."""
    if lang not in TS_LANGS:
        return None
    loaders = _loaders()
    if lang not in loaders:
        return None
    try:
        from tree_sitter import Language, Parser
        return Parser(Language(loaders[lang]()))
    except Exception:
        return None


# ---------------------------------------------------------------- extraction config

@dataclass
class LangSpec:
    """Node types that the generic extractor looks for."""
    functions: set[str] = field(default_factory=set)   # function/method definitions
    classes: set[str] = field(default_factory=set)     # class-like containers
    imports: set[str] = field(default_factory=set)     # import statements
    calls: set[str] = field(default_factory=set)       # call expressions
    compound: set[str] = field(default_factory=set)    # statements that form their own L0 block
    # containers whose children should still be scanned for functions (e.g. impl blocks)
    transparent: set[str] = field(default_factory=set)


SPECS: dict[str, LangSpec] = {
    "python": LangSpec(
        functions={"function_definition"},
        classes={"class_definition"},
        imports={"import_statement", "import_from_statement"},
        calls={"call"},
        compound={"if_statement", "for_statement", "while_statement", "try_statement",
                  "with_statement", "match_statement"},
        transparent={"decorated_definition", "block"},
    ),
    "javascript": LangSpec(
        functions={"function_declaration", "method_definition", "generator_function_declaration"},
        classes={"class_declaration"},
        imports={"import_statement"},
        calls={"call_expression"},
        compound={"if_statement", "for_statement", "for_in_statement", "while_statement",
                  "try_statement", "switch_statement"},
        transparent={"export_statement", "statement_block", "class_body"},
    ),
    "java": LangSpec(
        functions={"method_declaration", "constructor_declaration"},
        classes={"class_declaration", "interface_declaration", "enum_declaration",
                 "record_declaration"},
        imports={"import_declaration"},
        calls={"method_invocation", "object_creation_expression"},
        compound={"if_statement", "for_statement", "enhanced_for_statement",
                  "while_statement", "try_statement", "switch_expression"},
        transparent={"class_body", "interface_body", "enum_body", "block"},
    ),
    "go": LangSpec(
        functions={"function_declaration", "method_declaration"},
        classes={"type_declaration"},
        imports={"import_declaration"},
        calls={"call_expression"},
        compound={"if_statement", "for_statement", "expression_switch_statement",
                  "type_switch_statement", "select_statement"},
        transparent={"block"},
    ),
    "c": LangSpec(
        functions={"function_definition"},
        classes={"struct_specifier", "enum_specifier", "union_specifier"},
        imports={"preproc_include"},
        calls={"call_expression"},
        compound={"if_statement", "for_statement", "while_statement", "switch_statement"},
        transparent={"compound_statement", "declaration_list"},
    ),
    "cpp": LangSpec(
        functions={"function_definition"},
        classes={"class_specifier", "struct_specifier", "enum_specifier"},
        imports={"preproc_include"},
        calls={"call_expression"},
        compound={"if_statement", "for_statement", "for_range_loop", "while_statement",
                  "try_statement", "switch_statement"},
        transparent={"compound_statement", "field_declaration_list", "declaration_list",
                     "namespace_definition", "template_declaration"},
    ),
    "rust": LangSpec(
        functions={"function_item"},
        classes={"struct_item", "enum_item", "trait_item", "impl_item"},
        imports={"use_declaration"},
        calls={"call_expression", "macro_invocation"},
        compound={"if_expression", "for_expression", "while_expression", "loop_expression",
                  "match_expression"},
        transparent={"block", "declaration_list", "mod_item"},
    ),
}
SPECS["typescript"] = SPECS["javascript"]
SPECS["tsx"] = SPECS["javascript"]
