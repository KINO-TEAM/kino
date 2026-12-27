"""Check explicit Python boundaries, canonical docs and toolchain consistency."""

import ast
import json
import re
import sys
import tomllib
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".tools", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache"}


def files(root: Path, suffix: str):
    for path in root.rglob(f"*{suffix}"):
        if not SKIP.intersection(path.relative_to(root).parts):
            yield path


def imports(tree: ast.AST, module: str, is_package: bool = False) -> list[str]:
    result = []
    package = module.split(".") if is_package else module.split(".")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            result.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                prefix = package[: len(package) - node.level + 1]
                base = ".".join([*prefix, *([node.module] if node.module else [])])
            else:
                base = node.module or ""
            result.append(base)
            result.extend(f"{base}.{alias.name}" for alias in node.names)
    return result


def bridge_dependency_errors(root: Path, bridge: Path, forbidden: list[str]) -> list[str]:
    errors = []
    for path in files(bridge, "pyproject.toml"):
        try:
            project = tomllib.loads(path.read_text()).get("project", {})
        except tomllib.TOMLDecodeError:
            errors.append(f"{path.relative_to(root)}: invalid bridge manifest")
            continue
        groups = [
            project.get("dependencies", []),
            *project.get("optional-dependencies", {}).values(),
        ]
        for group in groups:
            for requirement in group:
                match = re.match(r"[\w.-]+", requirement.strip())
                if match and re.sub(r"[-_.]+", "_", match[0].lower()) in forbidden:
                    errors.append(
                        f"{path.relative_to(root)}: bridge forbidden dependency {match[0]}"
                    )
    return errors


def architecture_errors(root: Path, rules: dict) -> tuple[list[str], int]:
    errors = []
    graph = {name: set() for name in rules["modules"]}
    core = root / rules["core_root"]
    agent = root / rules["agent_root"]
    bridge = root / rules["bridge_root"]
    errors.extend(bridge_dependency_errors(root, bridge, rules["bridge_forbidden"]))
    entries = [root / entry for entry in rules.get("entry_roots", [])]
    checked = 0
    for path in files(root, ".py"):
        in_core = path.is_relative_to(core)
        in_agent = path.is_relative_to(agent)
        in_bridge = path.is_relative_to(bridge)
        in_entry = any(path.is_relative_to(entry) for entry in entries)
        if not (in_core or in_agent or in_entry or in_bridge):
            continue
        checked += 1
        relative = path.relative_to(root)
        if in_core:
            parts = path.relative_to(core).with_suffix("").parts
            owner = parts[0]
            if len(parts) > 1 and owner not in {*graph, "shared", "workflows"}:
                errors.append(f"{relative}: unknown core module {owner}")
            module = ".".join(["restaurant", *parts])
        else:
            parts = ()
            owner = "agent" if in_agent else "entry"
            module = path.stem
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError as exc:
            errors.append(f"{relative}: syntax error: {exc.msg}")
            continue
        targets = imports(tree, module.removesuffix(".__init__"), path.name == "__init__.py")
        if in_bridge and any(
            (isinstance(node, ast.Name) and node.id == "__import__")
            or (isinstance(node, ast.Attribute) and node.attr == "__import__")
            for node in ast.walk(tree)
        ):
            errors.append(f"{relative}: bridge forbidden dynamic import")
        for target in targets:
            name = target.split(".")[0]
            if in_bridge and any(part in rules["bridge_forbidden"] for part in target.split(".")):
                errors.append(f"{relative}: bridge forbidden import {target}")
            if in_agent and name in rules["agent_forbidden"]:
                errors.append(f"{relative}: agent forbidden import {target}")
            if "domain" in parts and name in rules["domain_forbidden"]:
                errors.append(f"{relative}: domain forbidden import {target}")
            if in_core and name in {"agent_runtime", "apps"}:
                errors.append(f"{relative}: core cannot depend on apps/runtime: {target}")
            split = target.split(".")
            if in_entry and len(split) >= 2 and split[0] == "restaurant" and split[1] in graph:
                # REST and MCP entry points share module Application Services via public.
                if len(split) < 3 or split[2] != rules["public_entry"]:
                    errors.append(f"{relative}: entry point must use module public: {target}")
            if not in_core or len(split) < 2 or split[0] != "restaurant":
                continue
            other = split[1]
            # shared.db re-exports ORM types, which would bypass domain_forbidden.
            if "domain" in parts and split[1:3] == ["shared", "db"]:
                errors.append(f"{relative}: domain cannot import shared.db: {target}")
            if "domain" in parts and other == owner and len(split) >= 3 and split[2] != "domain":
                errors.append(
                    f"{relative}: domain cannot import its module's outer layers: {target}"
                )
            if owner in graph and other == "workflows":
                errors.append(f"{relative}: module cannot depend on workflow coordinator")
            if owner == "shared" and other in graph:
                errors.append(f"{relative}: shared cannot depend on domain module {other}")
            if other not in graph or other == owner:
                continue
            if owner in graph:
                graph[owner].add(other)
            if "domain" in parts:
                errors.append(f"{relative}: domain cannot import another module: {target}")
            elif len(split) < 3 or split[2] != rules["public_entry"]:
                # 'from restaurant.orders.public import X' also adds its base, which is valid.
                errors.append(f"{relative}: cross-module access must use public: {target}")
    visited, active = set(), set()

    def visit(name: str) -> None:
        if name in active:
            errors.append(f"module dependency cycle involving {name}")
            return
        if name in visited:
            return
        active.add(name)
        for child in sorted(graph[name]):
            visit(child)
        active.remove(name)
        visited.add(name)

    for name in graph:
        visit(name)
    return sorted(set(errors)), checked


def doc_errors(root: Path, rules: dict) -> list[str]:
    errors = []
    for name in rules["required_docs"]:
        if not (root / name).is_file():
            errors.append(f"missing required doc: {name}")
    for path in files(root, ".md"):
        source = re.sub(r"```.*?```", "", path.read_text(), flags=re.S)
        for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)", source):
            link = link.strip().strip("<>")
            parsed = urlsplit(link)
            if parsed.scheme or not parsed.path:
                continue
            target = (path.parent / unquote(parsed.path)).resolve()
            if not target.is_relative_to(root.resolve()) or not target.exists():
                errors.append(f"{path.relative_to(root)}: broken/nonportable link: {link}")
    return errors


# Text files the harness owns; CRLF here breaks ./kino on Linux/WSL2 and creates noisy diffs.
TEXT_SUFFIXES = {".py", ".md", ".json", ".toml", ".yaml", ".yml", ".sh", ".ts", ".tsx", ".js"}
TEXT_NAMES = {
    "kino",
    "pre-commit",
    ".gitattributes",
    ".editorconfig",
    ".python-version",
    ".node-version",
}


def line_ending_errors(root: Path) -> list[str]:
    errors = []
    attributes = root / ".gitattributes"
    lines = attributes.read_text().splitlines() if attributes.is_file() else []
    if "* text=auto eol=lf" not in (line.strip() for line in lines):
        errors.append(".gitattributes must contain '* text=auto eol=lf'")
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if SKIP.intersection(relative.parts) or not path.is_file():
            continue
        if path.suffix in TEXT_SUFFIXES or path.name in TEXT_NAMES:
            if b"\r\n" in path.read_bytes():
                errors.append(f"{relative}: CRLF line endings; use LF")
    return errors


def toolchain_errors(root: Path) -> list[str]:
    config = json.loads((root / "harness/toolchain.json").read_text())
    package = json.loads((root / "package.json").read_text())
    errors = []
    if package["packageManager"] != f"pnpm@{config['pnpm']}":
        errors.append("pnpm version sources disagree")
    if (root / ".python-version").read_text().strip() != config["python"]:
        errors.append("Python version sources disagree")
    if (root / ".node-version").read_text().strip() != str(config["nodeMajor"]):
        errors.append("Node version sources disagree")
    for name in ("uv.lock", "pnpm-lock.yaml"):
        if not (root / name).is_file():
            errors.append(f"missing lockfile: {name}")
    return errors


def compose_errors(root: Path) -> list[str]:
    """Local DB images are pinned; the Postgres version matches harness/toolchain.json."""
    compose = root / "compose.yaml"
    if not compose.is_file():
        return ["missing compose.yaml (local development DB)"]
    expected = json.loads((root / "harness/toolchain.json").read_text())["postgres"]
    images = re.findall(r"^\s*image:\s*[\"']?([^\s\"'#]+)", compose.read_text(), flags=re.M)
    errors = []
    for image in images:
        name, _, tag = image.rpartition(":") if ":" in image else (image, "", "")
        if not tag or tag == "latest" or not re.match(r"^\d", tag):
            errors.append(f"compose.yaml: image not pinned to a version: {image}")
        elif name == "postgres" and tag.split("-")[0] != expected:
            errors.append(f"compose.yaml: postgres {tag} != toolchain postgres {expected}")
    if not any(image.startswith("postgres:") for image in images):
        errors.append("compose.yaml: postgres image missing")
    return errors


def has_code(path: Path) -> bool:
    """True unless the file only holds a docstring, imports or __all__ (a package marker)."""
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        targets = [getattr(t, "id", None) for t in getattr(node, "targets", [])]
        if isinstance(node, ast.Assign) and targets == ["__all__"]:
            continue
        return True
    return False


def tdd_errors(root: Path, rules: dict) -> list[str]:
    """TDD-required core modules that contain code must ship tests (kino-test-writing)."""
    tdd = rules.get("tdd")
    if not tdd:
        return []
    core = root / rules["core_root"]
    tests = root / tdd["test_root"]
    errors = []
    for module in tdd["required_modules"]:
        sources = (
            [path for path in files(core / module, ".py") if has_code(path)]
            if (core / module).is_dir()
            else []
        )
        if not sources:
            continue
        module_tests = tests / module
        if not module_tests.is_dir() or not any(module_tests.rglob("test_*.py")):
            errors.append(
                f"{rules['core_root']}/{module}: TDD-required module has code but no "
                f"{tdd['test_root']}/{module}/test_*.py (see harness/skills/test-writing/SKILL.md)"
            )
    return errors


def main() -> int:
    rules = json.loads((ROOT / "harness/architecture-rules.json").read_text())
    errors, count = architecture_errors(ROOT, rules)
    errors += doc_errors(ROOT, rules) + toolchain_errors(ROOT) + line_ending_errors(ROOT)
    errors += compose_errors(ROOT) + tdd_errors(ROOT, rules)
    for error in errors:
        print(f"ERROR: {error}")
    print(f"Product Python files checked: {count}")
    if count == 0:
        print("NOT IMPLEMENTED: product, DB isolation, runtime recovery, frontend boundaries")
    print(f"Harness static checks: {'FAIL' if errors else 'PASS'}")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
