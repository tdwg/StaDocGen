#!/usr/bin/env python3
"""deep-init project scanner and index builder (stdlib only, cross-platform).

Subcommands
  scan     Walk the project, write .claude/index/manifest.json, print a digest.
  pending  List index units whose summary is missing or stale; optional batching.
  set      Merge summaries (JSON file or stdin) into .claude/index/summaries.json.
  render   Build .claude/index/FILE_INDEX.md from manifest + summaries.

Typical flow
  python scan_project.py scan --root .
  python scan_project.py pending --root . --batch-size 40 --json > batches.json
  ... summarize each batch, write {"path": "summary", ...} to a JSON file ...
  python scan_project.py set --root . --from batch-1.json
  python scan_project.py render --root .
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

INDEX_DIR = Path(".claude") / "index"
MANIFEST = "manifest.json"
SUMMARIES = "summaries.json"
FILE_INDEX = "FILE_INDEX.md"
IGNORE_FILE = ".deepinitignore"
SCHEMA_VERSION = 1

DEFAULT_IGNORE_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "bower_components", ".venv", "venv", "env",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".nox",
    "dist", "build", "out", "target", ".next", ".nuxt", ".svelte-kit", ".turbo",
    ".gradle", ".idea", ".cache", ".parcel-cache", "coverage", "htmlcov",
    ".terraform", ".serverless", "site-packages", ".ipynb_checkpoints", ".DS_Store",
}
# Never index deep-init's own output or personal files.
ALWAYS_EXCLUDE = [
    ".claude/index/**", ".claude/settings.local.json", "CLAUDE.local.md",
    ".claude/skills.lock.json", ".claude/deep-init.json", ".claude/skills/project-index/**",
]

LANGS = {
    ".py": "Python", ".pyi": "Python", ".ipynb": "Jupyter", ".r": "R", ".R": "R",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".vue": "Vue", ".svelte": "Svelte",
    ".java": "Java", ".kt": "Kotlin", ".scala": "Scala", ".groovy": "Groovy",
    ".go": "Go", ".rs": "Rust", ".c": "C", ".h": "C", ".cpp": "C++", ".hpp": "C++",
    ".cc": "C++", ".cs": "C#", ".rb": "Ruby", ".php": "PHP", ".swift": "Swift",
    ".m": "Objective-C", ".pl": "Perl", ".lua": "Lua", ".jl": "Julia",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".ps1": "PowerShell", ".bat": "Batch",
    ".sql": "SQL", ".sparql": "SPARQL", ".rq": "SPARQL",
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "SCSS", ".less": "LESS",
    ".xsl": "XSLT", ".xslt": "XSLT", ".xsd": "XML Schema",
    ".md": "Markdown", ".rst": "reStructuredText", ".adoc": "AsciiDoc", ".txt": "Text",
    ".tex": "LaTeX", ".bib": "BibTeX",
    ".json": "JSON", ".jsonld": "JSON-LD", ".yaml": "YAML", ".yml": "YAML",
    ".toml": "TOML", ".ini": "INI", ".cfg": "INI", ".xml": "XML",
    ".ttl": "Turtle", ".rdf": "RDF/XML", ".owl": "OWL", ".nt": "N-Triples",
    ".nq": "N-Quads", ".trig": "TriG", ".shacl": "SHACL",
    ".csv": "CSV", ".tsv": "TSV", ".dockerfile": "Dockerfile", ".tf": "Terraform",
    ".proto": "Protobuf", ".graphql": "GraphQL", ".gql": "GraphQL",
}
SOURCE_EXT = {
    ".py", ".pyi", ".r", ".R", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte",
    ".java", ".kt", ".scala", ".groovy", ".go", ".rs", ".c", ".h", ".cpp", ".hpp", ".cc",
    ".cs", ".rb", ".php", ".swift", ".m", ".pl", ".lua", ".jl", ".sh", ".bash", ".zsh",
    ".ps1", ".bat", ".sql", ".sparql", ".rq", ".html", ".htm", ".css", ".scss", ".less",
    ".xsl", ".xslt", ".ipynb", ".proto", ".graphql", ".gql", ".tf",
}
DOC_EXT = {".md", ".rst", ".adoc", ".txt", ".tex", ".bib"}
CONFIG_EXT = {".toml", ".ini", ".cfg", ".yaml", ".yml", ".env", ".properties", ".conf", ".editorconfig"}
DATA_EXT = {
    ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".jsonld", ".xml", ".ttl", ".rdf", ".owl",
    ".nt", ".nq", ".trig", ".shacl", ".parquet", ".feather", ".xlsx", ".xls", ".sqlite",
    ".db", ".geojson", ".gpkg", ".shp", ".dbf", ".shx", ".prj", ".kml", ".npy", ".npz",
    ".h5", ".hdf5", ".nc", ".pkl", ".pickle",
}
BINARY_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".ico", ".icns",
    ".svg", ".pdf", ".zip", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".tar", ".jar",
    ".war", ".whl", ".egg", ".exe", ".dll", ".so", ".dylib", ".o", ".a", ".class", ".pyc",
    ".woff", ".woff2", ".ttf", ".otf", ".eot", ".mp3", ".mp4", ".mov", ".avi", ".wav",
    ".ogg", ".webm", ".psd", ".ai", ".sketch", ".fig", ".docx", ".pptx", ".xlsx", ".xls",
    ".parquet", ".feather", ".sqlite", ".db", ".npy", ".npz", ".h5", ".hdf5", ".nc",
    ".pkl", ".pickle", ".gpkg", ".shp", ".dbf", ".shx",
}
CONFIG_NAMES = {
    "package.json", "tsconfig.json", "jsconfig.json", "pyproject.toml", "setup.py", "setup.cfg",
    "requirements.txt", "requirements-dev.txt", "Pipfile", "environment.yml", "environment.yaml",
    "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
    "Gemfile", "composer.json", "Makefile", "makefile", "Dockerfile", "docker-compose.yml",
    "docker-compose.yaml", "compose.yml", "compose.yaml", ".gitignore", ".gitattributes",
    ".dockerignore", ".editorconfig", ".pre-commit-config.yaml", "tox.ini", "noxfile.py",
    "Justfile", "justfile", "Procfile", "netlify.toml", "vercel.json", "DESCRIPTION",
    ".nvmrc", ".python-version", ".tool-versions", "mkdocs.yml", "Snakefile",
}
LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock",
    "Cargo.lock", "Gemfile.lock", "composer.lock", "go.sum", "uv.lock", "bun.lockb",
    "pdm.lock", "conda-lock.yml",
}
KEY_DOC_PATTERNS = [
    "README*", "readme*", "CONTRIBUTING*", "ARCHITECTURE*", "DESIGN*", "CHANGELOG*",
    "CLAUDE.md", "AGENTS.md", ".cursorrules", ".cursor/rules/*", ".github/copilot-instructions.md",
    "docs/index*", "docs/README*",
]
ENTRY_NAMES = {
    "main.py", "__main__.py", "app.py", "cli.py", "manage.py", "wsgi.py", "asgi.py",
    "server.py", "run.py", "index.js", "index.ts", "main.js", "main.ts", "server.js",
    "server.ts", "app.js", "app.ts", "main.go", "main.rs", "lib.rs", "Main.java",
    "Program.cs", "Snakefile",
}

GROUPABLE = {"data", "asset", "other"}
GROUP_THRESHOLD = 8           # >= this many same-ext data/asset files in a dir -> one unit
MAX_SUMMARY_BYTES = 512_000   # larger text files get an auto-description, not a summary
MAX_LINECOUNT_BYTES = 5_000_000
WEAK_HASH_BYTES = 25_000_000  # beyond this, hash size+mtime instead of content


# --------------------------------------------------------------------------- helpers
def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def index_dir(root: Path) -> Path:
    return root / INDEX_DIR


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        sys.exit(f"error: {path} is not valid JSON ({exc})")


def dump_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


class IgnoreMatcher:
    """Small gitignore-style matcher (no negation) for .deepinitignore and fallback .gitignore."""

    def __init__(self, patterns):
        self.patterns = []
        for raw in patterns:
            p = raw.strip()
            if not p or p.startswith("#") or p.startswith("!"):
                continue
            dir_only = p.endswith("/")
            p = p.rstrip("/")
            anchored = p.startswith("/") or "/" in p
            self.patterns.append((p.lstrip("/"), dir_only, anchored))

    @classmethod
    def from_files(cls, *files: Path):
        lines = []
        for f in files:
            if f.is_file():
                lines += f.read_text(encoding="utf-8", errors="replace").splitlines()
        return cls(lines)

    def match(self, rel: str, is_dir: bool = False) -> bool:
        parts = rel.split("/")
        for pat, dir_only, anchored in self.patterns:
            if anchored:
                if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, pat + "/**") or rel.startswith(pat + "/"):
                    if not dir_only or is_dir or rel.startswith(pat + "/"):
                        return True
            else:
                # match any path segment (dirs) or basename
                segs = parts if not dir_only else (parts if is_dir else parts[:-1])
                if any(fnmatch.fnmatch(s, pat) for s in segs):
                    return True
        return False


def always_excluded(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, p) or rel == p.rstrip("/*") for p in ALWAYS_EXCLUDE)


def list_files(root: Path, max_files: int):
    """Return (relative posix paths, source, truncated)."""
    extra = IgnoreMatcher.from_files(root / IGNORE_FILE)
    files, source, truncated = [], "walk", False
    if (root / ".git").exists():
        try:
            out = subprocess.run(
                ["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"],
                capture_output=True, check=True,
            ).stdout
            source = "git"
            for raw in out.split(b"\0"):
                if not raw:
                    continue
                rel = raw.decode("utf-8", errors="replace")
                if any(seg in DEFAULT_IGNORE_DIRS for seg in rel.split("/")[:-1]):
                    continue
                if always_excluded(rel) or extra.match(rel):
                    continue
                if not (root / rel).is_file():   # submodules, deleted-but-tracked
                    continue
                files.append(rel)
                if len(files) >= max_files:
                    truncated = True
                    break
        except (OSError, subprocess.CalledProcessError):
            files, source = [], "walk"
    if source == "walk":
        fallback = IgnoreMatcher.from_files(root / ".gitignore", root / IGNORE_FILE)
        for dirpath, dirnames, filenames in os.walk(root):
            rel_dir = Path(dirpath).relative_to(root).as_posix()
            rel_dir = "" if rel_dir == "." else rel_dir
            keep = []
            for d in dirnames:
                rel = f"{rel_dir}/{d}" if rel_dir else d
                if d in DEFAULT_IGNORE_DIRS or fallback.match(rel, is_dir=True):
                    continue
                if os.path.islink(os.path.join(dirpath, d)):
                    continue
                keep.append(d)
            dirnames[:] = sorted(keep)
            for name in sorted(filenames):
                rel = f"{rel_dir}/{name}" if rel_dir else name
                if always_excluded(rel) or fallback.match(rel):
                    continue
                files.append(rel)
                if len(files) >= max_files:
                    truncated = True
                    break
            if truncated:
                break
    return sorted(files), source, truncated


def sniff(path: Path, ext: str, size: int):
    """Return (is_text, line_count or None, content_hash)."""
    if ext in BINARY_EXT:
        is_text = False
    else:
        try:
            with path.open("rb") as fh:
                head = fh.read(8192)
        except OSError:
            return False, None, "unreadable"
        is_text = b"\x00" not in head
        if is_text and head:
            try:
                head.decode("utf-8")
            except UnicodeDecodeError as exc:
                # tolerate a multibyte char cut at the 8 KB boundary
                is_text = exc.start >= len(head) - 4
    if size > WEAK_HASH_BYTES:
        st = path.stat()
        return is_text, None, "w" + hashlib.sha1(f"{size}:{st.st_mtime_ns}".encode()).hexdigest()[:11]
    h = hashlib.sha1()
    lines = 0
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
                if is_text and size <= MAX_LINECOUNT_BYTES:
                    lines += chunk.count(b"\n")
    except OSError:
        return is_text, None, "unreadable"
    if is_text and size and size <= MAX_LINECOUNT_BYTES:
        lines += 1  # count last line without trailing newline (approximate)
    return is_text, (lines if is_text and size <= MAX_LINECOUNT_BYTES else None), h.hexdigest()[:12]


def categorize(rel: str, ext: str, is_text: bool) -> str:
    name = rel.rsplit("/", 1)[-1]
    low = rel.lower()
    parts = low.split("/")
    if name in LOCKFILES:
        return "lockfile"
    if low.startswith(".github/workflows/") or low.startswith(".gitlab-ci") or name in {"Jenkinsfile", ".travis.yml", "azure-pipelines.yml"}:
        return "ci"
    if name in CONFIG_NAMES or name.startswith("Dockerfile") or name.startswith(".env"):
        return "config"
    testy = any(p in {"test", "tests", "__tests__", "spec", "specs", "testing"} for p in parts[:-1])
    if testy or re.match(r"(test_.*|.*_test|.*\.(test|spec))\.[a-z0-9]+$", name.lower()):
        return "test" if (ext in SOURCE_EXT or not is_text) else ("data" if ext in DATA_EXT else "test")
    if ext in SOURCE_EXT:
        return "source"
    if ext in DOC_EXT or parts[0] in {"docs", "doc", "documentation"} and is_text:
        return "doc"
    if ext in {".json", ".yaml", ".yml", ".xml"} and (
            re.search(r"(config|settings|conf|manifest|schema|rc)[^/]*$", name.lower())
            or parts[0].startswith(".") or len(parts) == 1 and ext != ".xml"):
        return "config"
    if ext in DATA_EXT:
        return "data"
    if ext in CONFIG_EXT:
        return "config"
    if not is_text:
        return "asset"
    return "other"


def generated_reason(rel: str, ext: str, size: int, is_text: bool, category: str):
    name = rel.rsplit("/", 1)[-1]
    if category == "lockfile":
        return "lockfile"
    if not is_text:
        return "binary"
    if re.search(r"\.min\.(js|css)$", name) or name.endswith(".map"):
        return "minified/generated"
    if size > MAX_SUMMARY_BYTES:
        return "large file"
    if size == 0:
        return "empty"
    return None


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


# --------------------------------------------------------------------------- detection
def read_text(path: Path, limit: int = 200_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def detect_stack(root: Path, files: list[str]):
    fs = set(files)
    names = Counter(f.rsplit("/", 1)[-1] for f in files)
    stack, commands, entry = [], {}, []

    if "package.json" in fs:
        try:
            pkg = json.loads(read_text(root / "package.json"))
        except json.JSONDecodeError:
            pkg = {}
        stack.append("Node.js" + (f" ({pkg.get('name')})" if pkg.get("name") else ""))
        runner = "pnpm" if "pnpm-lock.yaml" in fs else "yarn" if "yarn.lock" in fs else "bun" if "bun.lockb" in fs else "npm"
        for k in list((pkg.get("scripts") or {}).keys())[:15]:
            commands[f"{runner} run {k}"] = (pkg["scripts"][k] or "")[:120]
        for key in ("main", "module"):
            if isinstance(pkg.get(key), str):
                entry.append(pkg[key].lstrip("./"))
        b = pkg.get("bin")
        if isinstance(b, str):
            entry.append(b.lstrip("./"))
        elif isinstance(b, dict):
            entry += [v.lstrip("./") for v in b.values() if isinstance(v, str)]
    if "pyproject.toml" in fs:
        txt = read_text(root / "pyproject.toml")
        stack.append("Python (pyproject.toml)")
        try:
            import tomllib  # py3.11+
            data = tomllib.loads(txt)
            scripts = (data.get("project") or {}).get("scripts") or {}
            for k, v in list(scripts.items())[:10]:
                commands[k] = f"console script -> {v}"
            poetry_scripts = ((data.get("tool") or {}).get("poetry") or {}).get("scripts") or {}
            for k, v in list(poetry_scripts.items())[:10]:
                commands[k] = f"poetry script -> {v}"
        except Exception:
            pass
        for tool in ("pytest", "ruff", "black", "mypy", "poetry", "hatch", "uv", "setuptools"):
            if f"[tool.{tool}" in txt:
                stack.append(f"  tool: {tool}")
    elif "setup.py" in fs or "requirements.txt" in fs:
        stack.append("Python (" + ", ".join(n for n in ("setup.py", "requirements.txt") if n in fs) + ")")
    if "environment.yml" in fs or "environment.yaml" in fs:
        stack.append("Conda environment")
    for marker, label in (("Cargo.toml", "Rust (Cargo)"), ("go.mod", "Go modules"), ("pom.xml", "Java (Maven)"),
                          ("build.gradle", "JVM (Gradle)"), ("build.gradle.kts", "JVM (Gradle Kotlin)"),
                          ("Gemfile", "Ruby (Bundler)"), ("composer.json", "PHP (Composer)"),
                          ("DESCRIPTION", "R package"), ("Snakefile", "Snakemake workflow"),
                          ("mkdocs.yml", "MkDocs site")):
        if marker in fs:
            stack.append(label)
    if any(f.endswith(".csproj") or f.endswith(".sln") for f in files):
        stack.append(".NET")
    if any(n.startswith("Dockerfile") for n in names) or names.get("docker-compose.yml") or names.get("compose.yaml"):
        stack.append("Docker")
    if any(f.startswith(".github/workflows/") for f in files):
        stack.append("GitHub Actions CI")
    if names.get(".ipynb") or any(f.endswith(".ipynb") for f in files):
        stack.append("Jupyter notebooks")
    if "Makefile" in fs or "makefile" in fs:
        mk = read_text(root / ("Makefile" if "Makefile" in fs else "makefile"))
        targets = re.findall(r"^([A-Za-z0-9_.-]+):(?!=)", mk, flags=re.M)
        for t in [t for t in targets if not t.startswith(".")][:12]:
            commands[f"make {t}"] = "Makefile target"

    for f in files:
        n = f.rsplit("/", 1)[-1]
        depth = f.count("/")
        if n in ENTRY_NAMES and depth <= 3:
            entry.append(f)
        elif depth <= 1 and f.startswith("bin/"):
            entry.append(f)
    seen, entry_out = set(), []
    for e in entry:
        if e in fs and e not in seen:
            seen.add(e)
            entry_out.append(e)

    key_docs = [f for f in files if any(fnmatch.fnmatch(f, p) for p in KEY_DOC_PATTERNS) and f.count("/") <= 2]
    manifests = [f for f in files if f.rsplit("/", 1)[-1] in CONFIG_NAMES and f.count("/") <= 1
                 and f.rsplit("/", 1)[-1] not in {".gitignore", ".gitattributes", ".editorconfig", ".dockerignore"}]
    return stack, commands, entry_out[:25], key_docs[:25], manifests[:25]


# --------------------------------------------------------------------------- scan
def build_units(entries):
    """Collapse large same-extension groups of data/asset files into one unit each."""
    buckets = defaultdict(list)
    for e in entries:
        d = e["path"].rsplit("/", 1)[0] if "/" in e["path"] else ""
        if e["category"] in GROUPABLE:
            buckets[(d, e["ext"] or "(none)")].append(e)
    grouped = set()
    units = []
    for (d, ext), members in buckets.items():
        if len(members) >= GROUP_THRESHOLD:
            members.sort(key=lambda m: m["path"])
            pattern = f"{d}/*{ext}" if d else f"*{ext}"
            if ext == "(none)":
                pattern = f"{d}/* (no extension)" if d else "* (no extension)"
            combo = hashlib.sha1("".join(m["hash"] for m in members).encode()).hexdigest()[:12]
            units.append({
                "id": pattern, "kind": "group", "dir": d, "category": members[0]["category"],
                "lang": members[0]["lang"], "count": len(members),
                "bytes": sum(m["size"] for m in members), "hash": combo,
                "summarize": True, "sample": [m["path"] for m in members[:3]],
                "paths": [m["path"] for m in members],
            })
            grouped.update(m["path"] for m in members)
    for e in entries:
        if e["path"] in grouped:
            continue
        d = e["path"].rsplit("/", 1)[0] if "/" in e["path"] else ""
        reason = e.get("skip")
        units.append({
            "id": e["path"], "kind": "file", "dir": d, "category": e["category"], "lang": e["lang"],
            "lines": e["lines"], "bytes": e["size"], "hash": e["hash"],
            "summarize": reason is None, "auto": None if reason is None else
            f"{reason}; {e['lang'] or (e['ext'] or 'no ext').lstrip('.')} {human_size(e['size'])}",
        })
    units.sort(key=lambda u: (u["dir"], u["kind"] != "file", u["id"]))
    return units


def cmd_scan(args):
    root = Path(args.root).resolve()
    if not root.is_dir():
        sys.exit(f"error: {root} is not a directory")
    home = Path.home().resolve()
    if root in {home, Path(root.anchor)} and not args.force:
        sys.exit(f"error: refusing to index {root} (home or filesystem root). Pass --force if you really mean it.")

    files, source, truncated = list_files(root, args.max_files)
    entries = []
    for rel in files:
        p = root / rel
        try:
            size = p.stat().st_size
        except OSError:
            continue
        ext = ("." + rel.rsplit(".", 1)[-1]) if "." in rel.rsplit("/", 1)[-1] else ""
        name = rel.rsplit("/", 1)[-1]
        if name.startswith("Dockerfile"):
            ext = ext or ".dockerfile"
        is_text, lines, digest = sniff(p, ext.lower() if ext.lower() in BINARY_EXT else ext, size)
        category = categorize(rel, ext.lower(), is_text)
        lang = LANGS.get(ext) or LANGS.get(ext.lower()) or ("Dockerfile" if name.startswith("Dockerfile") else None)
        entries.append({
            "path": rel, "ext": ext.lower(), "size": size, "lines": lines, "text": is_text,
            "lang": lang, "category": category, "hash": digest,
            "skip": generated_reason(rel, ext.lower(), size, is_text, category),
        })

    units = build_units(entries)
    stack, commands, entry_points, key_docs, manifests = detect_stack(root, files)

    by_lang = Counter()
    lines_by_lang = Counter()
    by_cat = Counter()
    top = defaultdict(lambda: {"files": 0, "lines": 0, "langs": Counter()})
    for e in entries:
        by_cat[e["category"]] += 1
        if e["lang"]:
            by_lang[e["lang"]] += 1
            lines_by_lang[e["lang"]] += e["lines"] or 0
        t = e["path"].split("/", 1)[0] if "/" in e["path"] else "(root files)"
        top[t]["files"] += 1
        top[t]["lines"] += e["lines"] or 0
        if e["lang"]:
            top[t]["langs"][e["lang"]] += 1

    git = {}
    if source == "git":
        def g(*a):
            try:
                return subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, check=True).stdout.strip()
            except (OSError, subprocess.CalledProcessError):
                return ""
        git = {"branch": g("rev-parse", "--abbrev-ref", "HEAD"), "commit": g("rev-parse", "--short", "HEAD"),
               "remote": g("config", "--get", "remote.origin.url")}

    manifest = {
        "schema": SCHEMA_VERSION, "tool": "deep-init", "generated_at": now_iso(),
        "project": root.name, "listing": source, "truncated": truncated, "git": git,
        "totals": {"files": len(entries), "bytes": sum(e["size"] for e in entries),
                   "lines": sum(e["lines"] or 0 for e in entries), "units": len(units),
                   "units_to_summarize": sum(1 for u in units if u["summarize"])},
        "languages": dict(by_lang.most_common()), "lines_by_language": dict(lines_by_lang.most_common()),
        "categories": dict(by_cat.most_common()),
        "top_level": {k: {"files": v["files"], "lines": v["lines"],
                          "langs": [l for l, _ in v["langs"].most_common(3)]} for k, v in sorted(top.items())},
        "stack": stack, "commands": commands, "entry_points": entry_points,
        "key_docs": key_docs, "manifests": manifests,
        "files": entries, "units": units,
    }
    out = index_dir(root) / MANIFEST
    dump_json(out, manifest)

    summaries = load_json(index_dir(root) / SUMMARIES, {"units": {}})
    have = summaries.get("units", {})
    todo = [u for u in units if u["summarize"]]
    fresh = sum(1 for u in todo if have.get(u["id"], {}).get("hash") == u["hash"])
    stale = sum(1 for u in todo if u["id"] in have and have[u["id"]].get("hash") != u["hash"])

    if args.json:
        slim = {k: v for k, v in manifest.items() if k not in ("files", "units")}
        slim["summaries"] = {"fresh": fresh, "stale": stale, "missing": len(todo) - fresh - stale}
        print(json.dumps(slim, indent=2))
        return

    t = manifest["totals"]
    print(f"# Scan digest: {root.name}")
    print(f"manifest: {out.relative_to(root).as_posix()}  (listing via {source}{', TRUNCATED at --max-files' if truncated else ''})")
    if git:
        print(f"git: {git.get('branch')} @ {git.get('commit')}  {git.get('remote') or ''}".rstrip())
    print(f"files: {t['files']}  lines: {t['lines']:,}  size: {human_size(t['bytes'])}")
    print(f"index units: {t['units']} ({t['units_to_summarize']} need summaries; "
          f"{fresh} fresh, {stale} stale, {len(todo) - fresh - stale} missing)")
    print("\n## Languages (files / lines)")
    for lang, n in by_lang.most_common(12):
        print(f"- {lang}: {n} / {lines_by_lang[lang]:,}")
    print("\n## Categories")
    print(", ".join(f"{k}: {v}" for k, v in by_cat.most_common()))
    print("\n## Top-level layout")
    for k, v in sorted(top.items(), key=lambda kv: -kv[1]["files"])[:30]:
        langs = ", ".join(l for l, _ in v["langs"].most_common(3))
        print(f"- {k}{'/' if k != '(root files)' else ''}: {v['files']} files, {v['lines']:,} lines" + (f" [{langs}]" if langs else ""))
    if stack:
        print("\n## Detected stack")
        for s in stack:
            print(f"- {s}" if not s.startswith("  ") else f"  -{s[1:]}")
    if commands:
        print("\n## Declared commands (verify before documenting)")
        for k, v in list(commands.items())[:25]:
            print(f"- `{k}`: {v}")
    if entry_points:
        print("\n## Likely entry points")
        for e in entry_points:
            print(f"- {e}")
    print("\n## Read these first")
    for f in key_docs + [m for m in manifests if m not in key_docs]:
        print(f"- {f}")
    groups = [u for u in units if u["kind"] == "group"]
    if groups:
        print("\n## Collapsed groups (summarized as one unit each)")
        for gunit in groups[:20]:
            print(f"- {gunit['id']} ({gunit['count']} files, {human_size(gunit['bytes'])})")
    print("\nNext: `pending --batch-size 40 --json` to get summary batches.")


# --------------------------------------------------------------------------- pending / set / render
def load_manifest(root: Path):
    m = load_json(index_dir(root) / MANIFEST, None)
    if m is None:
        sys.exit("error: no manifest. Run `scan` first.")
    return m


def cmd_pending(args):
    root = Path(args.root).resolve()
    m = load_manifest(root)
    have = load_json(index_dir(root) / SUMMARIES, {"units": {}}).get("units", {})
    todo = []
    for u in m["units"]:
        if not u["summarize"]:
            continue
        cur = have.get(u["id"])
        state = "missing" if cur is None else ("stale" if cur.get("hash") != u["hash"] else "fresh")
        if state != "fresh" or args.all:
            todo.append((u, state))
    if args.count:
        c = Counter(s for _, s in todo)
        print(json.dumps({"missing": c["missing"], "stale": c["stale"], "total": len(todo)}))
        return

    def area(u):
        return u["id"].split("/", 1)[0] if "/" in u["id"] else "(root)"

    batches, cur, cur_lines, cur_area = [], [], 0, None
    for u, state in sorted(todo, key=lambda x: (area(x[0]), x[0]["id"])):
        weight = u.get("lines") or (40 * min(u.get("count", 1), 5))
        if cur and (len(cur) >= args.batch_size or cur_lines + weight > args.batch_lines
                    or (args.split_areas and area(u) != cur_area)):
            batches.append({"area": cur_area, "lines": cur_lines, "units": cur})
            cur, cur_lines, cur_area = [], 0, None
        cur_area = area(u) if cur_area is None else (cur_area if area(u) in cur_area.split(", ") else f"{cur_area}, {area(u)}")
        item = {"id": u["id"], "state": state, "kind": u["kind"]}
        if u["kind"] == "group":
            item["count"] = u["count"]
            item["sample"] = u["sample"]
        else:
            item["lines"] = u.get("lines")
        if state == "stale":
            item["previous"] = have[u["id"]].get("summary")
        cur.append(item)
        cur_lines += weight
    if cur:
        batches.append({"area": cur_area, "lines": cur_lines, "units": cur})
    for i, b in enumerate(batches, 1):
        b["batch"] = i

    if args.json:
        print(json.dumps(batches, indent=2))
        return
    if not batches:
        print("All summaries are fresh.")
        return
    for b in batches:
        print(f"## batch {b['batch']}  area={b['area']}  units={len(b['units'])}  ~lines={b['lines']}")
        for it in b["units"]:
            extra = f" ({it['count']} files, e.g. {', '.join(it['sample'])})" if it["kind"] == "group" else ""
            print(f"- [{it['state']}] {it['id']}{extra}")


def cmd_set(args):
    root = Path(args.root).resolve()
    m = load_manifest(root)
    units = {u["id"]: u for u in m["units"]}
    raw = sys.stdin.read() if args.src in (None, "-") else Path(args.src).read_text(encoding="utf-8")
    raw = raw.strip()
    # tolerate a fenced code block around the JSON
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", raw, flags=re.S)
    if fence:
        raw = fence.group(1)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        sys.exit(f"error: summaries input is not valid JSON ({exc})")
    items = []
    if isinstance(data, dict):
        data = data.get("summaries", data)
    if isinstance(data, dict):
        for k, v in data.items():
            items.append((k, v if isinstance(v, dict) else {"summary": v}))
    elif isinstance(data, list):
        for v in data:
            if isinstance(v, dict) and (v.get("id") or v.get("path")):
                items.append((v.get("id") or v.get("path"), v))
    else:
        sys.exit("error: expected an object {id: summary} or a list of {id, summary, component}")

    store_path = index_dir(root) / SUMMARIES
    store = load_json(store_path, {"schema": SCHEMA_VERSION, "units": {}})
    store.setdefault("units", {})
    ok, unknown = 0, []
    for uid, v in items:
        uid = re.sub(r"^(\./)+", "", uid.replace("\\", "/")) if not uid.startswith("*") else uid
        if uid not in units:
            unknown.append(uid)
            continue
        summary = " ".join(str(v.get("summary", "")).split())
        if not summary:
            continue
        entry = {"hash": units[uid]["hash"], "summary": summary}
        comp = v.get("component") or v.get("components")
        if isinstance(comp, list):
            comp = ", ".join(map(str, comp))
        if comp:
            entry["component"] = str(comp).strip()
        entry["updated"] = now_iso()
        store["units"][uid] = entry
        ok += 1
    store["schema"] = SCHEMA_VERSION
    store["units"] = dict(sorted(store["units"].items()))
    dump_json(store_path, store)
    print(f"stored {ok} summaries -> {store_path.relative_to(root).as_posix()}")
    if unknown:
        print(f"warning: {len(unknown)} ids not in manifest (re-run scan or fix paths): " + ", ".join(unknown[:15]))


def build_tree(dirs_count: Counter, depth: int):
    lines = []
    for d in sorted(dirs_count):
        if not d or d.count("/") >= depth:
            continue
        indent = "  " * d.count("/")
        lines.append(f"{indent}- {d.rsplit('/', 1)[-1]}/ ({dirs_count[d]})")
    return lines


def cmd_render(args):
    root = Path(args.root).resolve()
    m = load_manifest(root)
    store_path = index_dir(root) / SUMMARIES
    store = load_json(store_path, {"schema": SCHEMA_VERSION, "units": {}})
    have = store.get("units", {})
    ids = {u["id"] for u in m["units"]}
    orphans = [k for k in have if k not in ids]
    if orphans and not args.keep_orphans:
        for k in orphans:
            del have[k]
        dump_json(store_path, store)

    # recursive file counts per directory
    dcount = Counter()
    for f in m["files"]:
        parts = f["path"].split("/")[:-1]
        for i in range(1, len(parts) + 1):
            dcount["/".join(parts[:i])] += 1

    by_dir = defaultdict(list)
    for u in m["units"]:
        by_dir[u["dir"]].append(u)

    done = stale = missing = 0
    comps = Counter()
    out = [f"# File index: {m['project']}", ""]
    out.append(f"_Generated by deep-init {m['generated_at'][:10]}"
               + (f" at {m['git'].get('branch')}@{m['git'].get('commit')}" if m.get("git") else "")
               + f". {m['totals']['files']} files in {m['totals']['units']} entries. "
               "Do not hand-edit: refresh with the project-index skill._")
    out += ["", "How to use: search this file for a concept, symbol or component tag before running broad "
            "searches. Tags in [brackets] refer to sections of COMPONENTS.md.", ""]
    tree = build_tree(dcount, args.tree_depth)
    if tree:
        out += ["## Directory map", ""] + tree + [""]
    out.append("## Files")
    for d in sorted(by_dir, key=lambda x: (x != "", x)):
        out += ["", f"### {d + '/' if d else '(project root)'}"]
        for u in by_dir[d]:
            name = u["id"][len(d) + 1:] if d and u["id"].startswith(d + "/") else u["id"]
            s = have.get(u["id"])
            if u["summarize"]:
                if s and s.get("hash") == u["hash"]:
                    text, done = s["summary"], done + 1
                elif s:
                    text, stale = s["summary"] + " _(stale)_", stale + 1
                else:
                    text, missing = "_(not yet summarized)_", missing + 1
            else:
                text = f"_{u['auto']}_"
            tag = f" [{s['component']}]" if s and s.get("component") else ""
            if s and s.get("component"):
                for c in s["component"].split(","):
                    comps[c.strip()] += 1
            size = f" ({u['count']} files)" if u["kind"] == "group" else (f" (~{u['lines']} lines)" if u.get("lines") and u["lines"] > 1 else "")
            out.append(f"- `{name}`{size}: {text}{tag}")
    out.append("")
    dest = index_dir(root) / FILE_INDEX
    dest.write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {dest.relative_to(root).as_posix()}: {done} fresh, {stale} stale, {missing} missing"
          + (f", pruned {len(orphans)} orphaned summaries" if orphans and not args.keep_orphans else ""))
    if comps:
        print("component tags: " + ", ".join(f"{c} ({n})" for c, n in comps.most_common()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="walk the project and write manifest.json")
    s.add_argument("--root", default=".")
    s.add_argument("--max-files", type=int, default=25000)
    s.add_argument("--json", action="store_true", help="print manifest summary as JSON instead of a digest")
    s.add_argument("--force", action="store_true", help="allow scanning a home or filesystem root")
    s.set_defaults(func=cmd_scan)

    p = sub.add_parser("pending", help="list units needing summaries, in batches")
    p.add_argument("--root", default=".")
    p.add_argument("--batch-size", type=int, default=40)
    p.add_argument("--batch-lines", type=int, default=8000, help="approximate source lines per batch")
    p.add_argument("--split-areas", action="store_true", help="never mix top-level dirs in one batch")
    p.add_argument("--all", action="store_true", help="include fresh units too (full re-summarize)")
    p.add_argument("--count", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pending)

    st = sub.add_parser("set", help="merge summaries into summaries.json")
    st.add_argument("--root", default=".")
    st.add_argument("--from", dest="src", help="JSON file (default: stdin)")
    st.set_defaults(func=cmd_set)

    r = sub.add_parser("render", help="write FILE_INDEX.md")
    r.add_argument("--root", default=".")
    r.add_argument("--tree-depth", type=int, default=3)
    r.add_argument("--keep-orphans", action="store_true")
    r.set_defaults(func=cmd_render)

    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args.func(args)


if __name__ == "__main__":
    main()
