#!/usr/bin/env python3
"""Auto-update Tech Stack & Project Structure section in a project README.md.

Uses Python standard library only.
- Inspects package.json (and npm workspace manifests if declared), requirements.txt,
  pubspec.yaml, and top-level directory tree.
- Updates ONLY between <!-- STRUCTURE:START --> and <!-- STRUCTURE:END --> markers.
- Appends the section cleanly only if both markers are missing.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

START_MARKER = "<!-- STRUCTURE:START -->"
END_MARKER = "<!-- STRUCTURE:END -->"
SECTION_HEADING = "## Tech Stack & Project Structure"

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    ".next",
    ".turbo",
    "coverage",
    ".dart_tool",
}
IGNORED_FILES = {".DS_Store", "Thumbs.db"}


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def collect_npm_stack(root: Path) -> list[str]:
    pkg_path = root / "package.json"
    if not pkg_path.exists():
        return []
    pkg = read_json(pkg_path) or {}
    items: list[str] = ["**Node.js / npm**"]

    engines = pkg.get("engines") or {}
    if isinstance(engines, dict) and engines.get("node"):
        items[0] = f"**Node.js** (`{engines['node']}`)"

    deps: set[str] = set()
    for section in ("dependencies", "devDependencies"):
        block = pkg.get(section)
        if isinstance(block, dict):
            deps.update(block.keys())

    # Inspect declared workspace packages (one level of glob, e.g. apps/*, packages/*).
    workspaces = pkg.get("workspaces") or []
    ws_names: list[str] = []
    if isinstance(workspaces, list):
        for pattern in workspaces:
            if not isinstance(pattern, str):
                continue
            for match in sorted(root.glob(pattern)):
                ws_pkg = match / "package.json"
                if ws_pkg.exists():
                    ws_data = read_json(ws_pkg) or {}
                    ws_names.append(match.relative_to(root).as_posix())
                    for section in ("dependencies", "devDependencies"):
                        block = ws_data.get(section)
                        if isinstance(block, dict):
                            deps.update(block.keys())

    key_tools = [
        ("typescript", "TypeScript"),
        ("react", "React"),
        ("next", "Next.js"),
        ("vite", "Vite"),
        ("tailwindcss", "Tailwind CSS"),
        ("express", "Express"),
        ("fastify", "Fastify"),
        ("vitest", "Vitest"),
        ("jest", "Jest"),
        ("prisma", "Prisma"),
    ]
    detected = [label for pkg_name, label in key_tools if pkg_name in deps]
    if detected:
        items.append("Key packages: " + ", ".join(detected))
    if ws_names:
        items.append("Workspaces: " + ", ".join(f"`{w}`" for w in ws_names))
    return items


def collect_python_stack(root: Path) -> list[str]:
    req_path = root / "requirements.txt"
    if not req_path.exists():
        return []
    pkgs: list[str] = []
    for raw in req_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        name = re.split(r"[=<>!~;\[]", line, maxsplit=1)[0].strip()
        if name:
            pkgs.append(name)
    preview = ", ".join(pkgs[:12])
    suffix = f" (+{len(pkgs) - 12} more)" if len(pkgs) > 12 else ""
    return [f"**Python** (`requirements.txt`: {preview}{suffix})"] if pkgs else ["**Python** (`requirements.txt`)"]


def collect_flutter_stack(root: Path) -> list[str]:
    pubspec = root / "pubspec.yaml"
    if not pubspec.exists():
        return []
    text = pubspec.read_text(encoding="utf-8", errors="replace")
    sdk_match = re.search(r"sdk:\s*['\"]?([^'\"\n]+)['\"]?", text)
    if sdk_match:
        return [f"**Flutter / Dart** (SDK `{sdk_match.group(1).strip()}`)"]
    return ["**Flutter / Dart** (`pubspec.yaml`)"]


def render_top_level_tree(root: Path) -> str:
    entries = []
    for entry in sorted(root.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if entry.is_dir() and entry.name in IGNORED_DIRS:
            continue
        if entry.is_file() and entry.name in IGNORED_FILES:
            continue
        entries.append(f"{entry.name}/" if entry.is_dir() else entry.name)
    return "\n".join(entries) if entries else "(empty repository)"


def build_section_body(root: Path) -> str:
    stack_items: list[str] = []
    stack_items.extend(collect_npm_stack(root))
    stack_items.extend(collect_python_stack(root))
    stack_items.extend(collect_flutter_stack(root))

    lines = ["### Tech Stack"]
    if stack_items:
        lines.extend(f"- {item}" for item in stack_items)
    else:
        lines.append("- No `package.json`, `requirements.txt`, or `pubspec.yaml` detected.")

    lines.extend(
        [
            "",
            "### Project Structure",
            "```text",
            render_top_level_tree(root),
            "```",
        ]
    )
    return "\n".join(lines)


def detect_newline(content: str) -> str:
    return "\r\n" if "\r\n" in content else "\n"


def update_readme(content: str, body: str) -> str:
    nl = detect_newline(content)
    body_nl = body.replace("\n", nl)

    has_start = START_MARKER in content
    has_end = END_MARKER in content

    if has_start != has_end:
        raise SystemExit(
            f"Malformed markers in README.md: {START_MARKER}={has_start}, {END_MARKER}={has_end}."
        )

    if has_start and has_end:
        start_idx = content.index(START_MARKER)
        end_idx = content.index(END_MARKER)
        if end_idx < start_idx:
            raise SystemExit(f"Malformed markers: {END_MARKER} appears before {START_MARKER}.")
        before = content[: start_idx + len(START_MARKER)]
        after = content[end_idx:]
        return f"{before}{nl}{body_nl}{nl}{after}"

    if content.endswith(nl + nl) or content == "":
        sep = ""
    elif content.endswith(nl):
        sep = nl
    else:
        sep = nl + nl

    return f"{content}{sep}{SECTION_HEADING}{nl}{nl}{START_MARKER}{nl}{body_nl}{nl}{END_MARKER}{nl}"


def main() -> int:
    root = Path(os.environ.get("REPO_ROOT", ".")).resolve()
    readme_path = root / "README.md"
    if not readme_path.exists():
        print(f"No README.md found at {readme_path}. Skipping.")
        return 0

    original = readme_path.read_bytes().decode("utf-8")
    body = build_section_body(root)
    updated = update_readme(original, body)

    if updated == original:
        print("README.md structure section is already up to date.")
        return 0

    readme_path.write_bytes(updated.encode("utf-8"))
    print("Updated README.md structure section.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
