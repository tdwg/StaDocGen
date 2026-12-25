#!/usr/bin/env python3
"""Add existing Claude skills to a project (.claude/skills/), interactively or by name.

Where skills are found (in this order):
  user      ~/.claude/skills/<name>/SKILL.md          ($CLAUDE_CONFIG_DIR respected)
  plugin    ~/.claude/plugins/**/skills/<name>/SKILL.md
  extra     --source PATH (repeatable) and $DEEP_INIT_SKILL_SOURCES (os.pathsep-separated).
            A source can be one skill folder, a folder of skill folders, or a
            .zip / .skill archive (or a folder of them, e.g. a skill vault).

Run with no action flags in a terminal for the interactive picker:
  python add_skills.py --root .

Non-interactive:
  python add_skills.py --list [--json]
  python add_skills.py --add name1,name2 [--mode copy|link] [--force]
  python add_skills.py --installed
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

LOCK = Path(".claude") / "skills.lock.json"
SKIP_NAMES = {"deep-init"}  # the initializer itself lives at user level
MAX_PLUGIN_DEPTH = 7


# --------------------------------------------------------------------------- terminal
def _color_ok() -> bool:
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    return os.name != "nt" or bool(os.environ.get("WT_SESSION") or os.environ.get("TERM_PROGRAM"))


C = _color_ok()


def c(text, code):
    return f"\033[{code}m{text}\033[0m" if C else text


def bold(t): return c(t, "1")
def dim(t): return c(t, "2")
def green(t): return c(t, "32")
def yellow(t): return c(t, "33")
def cyan(t): return c(t, "36")


class InputClosed(Exception):
    """stdin reached EOF; treat as cancel rather than looping."""


def ask(prompt: str, default: str = "") -> str:
    try:
        ans = input(prompt)
    except EOFError:
        print()
        raise InputClosed
    return ans.strip() or default


# --------------------------------------------------------------------------- discovery
@dataclass
class Skill:
    name: str
    description: str
    source: str            # user | plugin:<name> | extra:<label>
    path: Path             # skill directory (extracted temp dir for archives)
    archive: Path | None = None
    files: int = 0
    digest: str = ""
    extras: dict = field(default_factory=dict)

    @property
    def label(self):
        return self.source


def parse_frontmatter(text: str) -> dict:
    m = re.match(r"^﻿?---\s*\r?\n(.*?)\r?\n---\s*(\r?\n|$)", text, flags=re.S)
    if not m:
        return {}
    out, key, buf, block = {}, None, [], False
    for line in m.group(1).splitlines():
        if block:
            if line.startswith((" ", "\t")) or not line.strip():
                buf.append(line.strip())
                continue
            out[key] = " ".join(x for x in buf if x)
            block = False
        mm = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not mm:
            continue
        key, val = mm.group(1), mm.group(2).strip()
        if val in {">", "|", ">-", "|-", ">+", "|+"}:
            block, buf = True, []
            continue
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        out[key] = val
    if block:
        out[key] = " ".join(x for x in buf if x)
    return out


def dir_digest(d: Path) -> tuple[int, str]:
    h = hashlib.sha1()
    n = 0
    for p in sorted(d.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            n += 1
            h.update(p.relative_to(d).as_posix().encode())
            try:
                h.update(p.read_bytes())
            except OSError:
                pass
    return n, h.hexdigest()[:12]


def read_skill(d: Path, source: str, archive: Path | None = None) -> Skill | None:
    md = d / "SKILL.md"
    if not md.is_file():
        return None
    fm = parse_frontmatter(md.read_text(encoding="utf-8", errors="replace"))
    name = (fm.get("name") or d.name).strip()
    n, dig = dir_digest(d)
    return Skill(name=name, description=(fm.get("description") or "").strip(), source=source,
                 path=d, archive=archive, files=n, digest=dig)


def config_home() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".claude"


_TMP: list[tempfile.TemporaryDirectory] = []


def skills_in_archive(z: Path, label: str) -> list[Skill]:
    try:
        zf = zipfile.ZipFile(z)
    except (zipfile.BadZipFile, OSError):
        return []
    tmp = tempfile.TemporaryDirectory(prefix="deep-init-")
    _TMP.append(tmp)
    base = Path(tmp.name).resolve()
    with zf:
        for member in zf.infolist():
            target = (base / member.filename).resolve()
            if not str(target).startswith(str(base)):   # zip-slip guard
                continue
            zf.extract(member, base)
    found = []
    for md in base.rglob("SKILL.md"):
        s = read_skill(md.parent, f"extra:{label}", archive=z)
        if s:
            found.append(s)
    return found


def scan_source(p: Path, label: str) -> list[Skill]:
    p = p.expanduser()
    if p.is_file() and p.suffix.lower() in {".zip", ".skill"}:
        return skills_in_archive(p, label)
    if not p.is_dir():
        return []
    if (p / "SKILL.md").is_file():
        s = read_skill(p, f"extra:{label}")
        return [s] if s else []
    found = []
    for child in sorted(p.iterdir()):
        if child.is_dir() and (child / "SKILL.md").is_file():
            s = read_skill(child, f"extra:{label}")
            if s:
                found.append(s)
        elif child.is_dir() and (child / "skills").is_dir():
            found += scan_source(child / "skills", label)
        elif child.is_file() and child.suffix.lower() in {".zip", ".skill"}:
            found += skills_in_archive(child, label)
    return found


def discover(extra_sources: list[str], include_plugins: bool = True) -> list[Skill]:
    home = config_home()
    skills: list[Skill] = []
    user_dir = home / "skills"
    if user_dir.is_dir():
        for d in sorted(user_dir.iterdir()):
            if d.is_dir():
                s = read_skill(d, "user")
                if s:
                    skills.append(s)
    plug = home / "plugins"
    if include_plugins and plug.is_dir():
        seen = set()
        for root, dirs, files in os.walk(plug):
            depth = Path(root).relative_to(plug).parts
            if len(depth) > MAX_PLUGIN_DEPTH:
                dirs[:] = []
                continue
            dirs[:] = sorted((d for d in dirs if d not in {"node_modules", ".git", "__pycache__"}), reverse=True)
            if "SKILL.md" in files and Path(root).parent.name == "skills":
                d = Path(root)
                owner = d.parent.parent
                # cache layouts nest a version or commit folder: .../<plugin>/<1.2.0|a1b2c3d>/skills/<name>
                while owner != plug and re.fullmatch(r"v?\d+(\.\d+)*([-+].*)?|[0-9a-f]{7,40}|latest", owner.name):
                    owner = owner.parent
                plugin_name = owner.name
                key = (d.name, plugin_name)
                if key in seen:  # same plugin in several versions or marketplace copies
                    continue
                seen.add(key)
                s = read_skill(d, f"plugin:{plugin_name}")
                if s:
                    skills.append(s)
    env = os.environ.get("DEEP_INIT_SKILL_SOURCES", "")
    for src in [*extra_sources, *[x for x in env.split(os.pathsep) if x.strip()]]:
        sp = Path(src).expanduser()
        skills += scan_source(sp, sp.name or str(sp))
    return [s for s in skills if s.name not in SKIP_NAMES]


# --------------------------------------------------------------------------- install
def load_lock(root: Path) -> dict:
    p = root / LOCK
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"skills": {}}


def save_lock(root: Path, lock: dict):
    p = root / LOCK
    p.parent.mkdir(parents=True, exist_ok=True)
    lock["skills"] = dict(sorted(lock["skills"].items()))
    p.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")


def installed_names(root: Path) -> set[str]:
    d = root / ".claude" / "skills"
    return {x.name for x in d.iterdir() if (x / "SKILL.md").exists()} if d.is_dir() else set()


def safe_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")
    return slug or "skill"


def _tilde(p: Path) -> str:
    """Record paths relative to home so the committed lock file doesn't leak a username."""
    try:
        return "~/" + Path(p).resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return Path(p).as_posix()


def install(root: Path, s: Skill, mode: str, force: bool, dest_name: str | None = None, dry: bool = False) -> str:
    dest = root / ".claude" / "skills" / safe_slug(dest_name or s.name)
    if dest.exists() or dest.is_symlink():
        if not force:
            return f"skip   {dest.name} (already installed; use --force or choose overwrite)"
        if not dry:
            if dest.is_symlink() or dest.is_file():
                dest.unlink()
            else:
                shutil.rmtree(dest)
    used = mode
    if not dry:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if mode == "link" and s.archive is None:
            try:
                os.symlink(s.path, dest, target_is_directory=True)
            except (OSError, NotImplementedError):
                used = "copy"  # Windows without Developer Mode, or unsupported FS
        else:
            used = "copy"
        if used == "copy":
            shutil.copytree(s.path, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
        lock = load_lock(root)
        lock["skills"][dest.name] = {
            "name": s.name, "source": s.source,
            "from": _tilde(s.archive or s.path), "mode": used, "digest": s.digest,
            "installed": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        }
        save_lock(root, lock)
    note = " (symlink unavailable, copied)" if mode == "link" and used == "copy" and s.archive is None else ""
    return f"{'would add' if dry else 'added'}  {dest.name}  <- {s.source}  [{used}]{note}"


# --------------------------------------------------------------------------- UI
def parse_selection(text: str, n: int) -> list[int]:
    picks = []
    for part in re.split(r"[,\s]+", text.strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)-(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            picks += list(range(min(a, b), max(a, b) + 1))
        elif part.isdigit():
            picks.append(int(part))
        else:
            raise ValueError(part)
    bad = [p for p in picks if p < 1 or p > n]
    if bad:
        raise ValueError(",".join(map(str, bad)))
    out = []
    for p in picks:
        if p not in out:
            out.append(p)
    return out


def trunc(t: str, w: int) -> str:
    t = " ".join(t.split())
    return t if len(t) <= w else t[: w - 1] + "…"


def show(skills: list[Skill], have: set[str], chosen: set[int], flt: str):
    width = shutil.get_terminal_size((100, 20)).columns
    print()
    print(bold(f"Available skills{' matching /' + flt if flt else ''}") + dim("   (* = selected, ✓ = already in project)"))
    for i, s in enumerate(skills, 1):
        if flt and flt.lower() not in (s.name + " " + s.description + " " + s.source).lower():
            continue
        mark = green("*") if i in chosen else " "
        tick = green("✓") if safe_slug(s.name) in have else " "
        head = f"{mark}{tick}{i:>3}. {bold(s.name)} {dim('[' + s.source + ']')}"
        room = max(20, width - len(s.name) - len(s.source) - 12)
        print(f"{head}  {trunc(s.description, room)}")


HELP = """Commands
  1 3 5-7    toggle skills by number (ranges and commas work)
  /text      filter the list (just "/" clears the filter)
  i N        show full details for skill N
  a          select every skill currently shown     n   clear selection
  d          done: review and install               q   quit without changes
  ?          this help"""


def interactive(root: Path, skills: list[Skill], default_mode: str, dry: bool):
    have = installed_names(root)
    chosen: set[int] = set()
    flt = ""
    print(bold(f"\nAdd skills to {root.name}/.claude/skills/"))
    print(dim(f"{len(skills)} skills found; {len(have)} already installed in this project. Type ? for help."))
    while True:
        show(skills, have, chosen, flt)
        cmd = ask(cyan("\nselect> "))
        if not cmd:
            continue
        if cmd in {"q", "quit", "exit"}:
            print("No changes made.")
            return
        if cmd == "?":
            print(HELP)
            continue
        if cmd.startswith("/"):
            flt = cmd[1:].strip()
            continue
        if cmd == "n":
            chosen.clear()
            continue
        if cmd == "a":
            for i, s in enumerate(skills, 1):
                if not flt or flt.lower() in (s.name + " " + s.description + " " + s.source).lower():
                    chosen.add(i)
            continue
        if cmd.startswith("i "):
            try:
                s = skills[int(cmd[2:].strip()) - 1]
            except (ValueError, IndexError):
                print(yellow("usage: i N"))
                continue
            print(f"\n{bold(s.name)}  {dim(s.source)}\n  from: {s.archive or s.path}\n  files: {s.files}\n\n  {s.description}")
            continue
        if cmd == "d":
            if not chosen:
                print(yellow("Nothing selected."))
                continue
            break
        try:
            for i in parse_selection(cmd, len(skills)):
                chosen.symmetric_difference_update({i})
        except ValueError as exc:
            print(yellow(f"Not understood: {exc}. Type ? for help."))

    picked = [skills[i - 1] for i in sorted(chosen)]
    # duplicate names from different sources
    names = {}
    for s in picked:
        names.setdefault(safe_slug(s.name), []).append(s)
    mode = default_mode
    m = ask(f"\nInstall as (c)opy or (l)ink? [{'c' if default_mode == 'copy' else 'l'}] ").lower()
    if m.startswith("l"):
        mode = "link"
    elif m.startswith("c"):
        mode = "copy"
    if mode == "link":
        print(dim("  Links keep the project in sync with the original but break for teammates and on "
                  "machines without that path. Archives are always copied."))

    plan = []
    for slug, group in names.items():
        for k, s in enumerate(group):
            dest = slug if k == 0 else f"{slug}-{s.source.split(':')[-1]}"
            force = False
            if dest in have:
                a = ask(f"  {dest} already exists. (o)verwrite, (s)kip, (r)ename? [s] ").lower()
                if a.startswith("o"):
                    force = True
                elif a.startswith("r"):
                    dest = ask("    new folder name: ", dest + "-2")
                else:
                    continue
            plan.append((s, dest, force))
    if not plan:
        print("Nothing to install.")
        return
    print(bold("\nAbout to install:"))
    for s, dest, force in plan:
        print(f"  {dest:<32} <- {s.source}{'  (overwrite)' if force else ''}")
    if ask("Proceed? [Y/n] ", "y").lower().startswith("n"):
        print("No changes made.")
        return
    for s, dest, force in plan:
        print("  " + install(root, s, mode, force, dest, dry))
    print(green("\nDone.") + " Claude Code picks up new project skills automatically; run /skills to check.")
    print(dim("Commit .claude/skills/ (and .claude/skills.lock.json) to share them with your team."))


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".")
    ap.add_argument("--source", action="append", default=[], help="extra skill source (dir, zip, or .skill)")
    ap.add_argument("--no-plugins", action="store_true", help="skip skills bundled in installed plugins")
    ap.add_argument("--list", action="store_true", help="list available skills and exit")
    ap.add_argument("--installed", action="store_true", help="list skills already in the project")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--add", help="comma-separated skill names to add (non-interactive)")
    ap.add_argument("--from-source", help="with --add: only take skills whose source contains this text")
    ap.add_argument("--mode", choices=["copy", "link"], default="copy")
    ap.add_argument("--force", action="store_true", help="overwrite skills already in the project")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--interactive", action="store_true", help="force the picker even without a TTY")
    args = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    root = Path(args.root).resolve()
    if not root.is_dir():
        sys.exit(f"error: {root} is not a directory")

    if args.installed:
        lock = load_lock(root)["skills"]
        rows = []
        for name in sorted(installed_names(root)):
            info = lock.get(name, {})
            link = (root / ".claude" / "skills" / name).is_symlink()
            default_src = "deep-init" if name == "project-index" else "manual"
            rows.append({"folder": name, "source": info.get("source", default_src),
                         "mode": "link" if link else info.get("mode", "copy"), "installed": info.get("installed")})
        print(json.dumps(rows, indent=2) if args.json else
              "\n".join(f"{r['folder']:<32} {r['source']:<24} {r['mode']}" for r in rows) or "No project skills yet.")
        return

    skills = discover(args.source, include_plugins=not args.no_plugins)
    skills.sort(key=lambda s: (0 if s.source == "user" else 1 if s.source.startswith("extra") else 2, s.name.lower()))

    if args.list or (not args.add and not (sys.stdin.isatty() or args.interactive)):
        have = installed_names(root)
        if args.json:
            print(json.dumps([{"name": s.name, "source": s.source, "description": s.description,
                               "path": str(s.archive or s.path), "files": s.files,
                               "installed": safe_slug(s.name) in have} for s in skills], indent=2))
        else:
            if not skills:
                print("No skills found. Add sources with --source PATH or $DEEP_INIT_SKILL_SOURCES.")
            for s in skills:
                tick = "✓" if safe_slug(s.name) in have else " "
                print(f"{tick} {s.name:<34} [{s.source}]  {trunc(s.description, 90)}")
            if not args.list:
                print("\n(no terminal detected: run this in a terminal for the picker, or use --add name1,name2)")
        return

    if args.add:
        wanted = [w.strip() for w in args.add.split(",") if w.strip()]
        rc = 0
        for w in wanted:
            cands = [s for s in skills if s.name == w or safe_slug(s.name) == w]
            if args.from_source:
                cands = [s for s in cands if args.from_source in s.source]
            if not cands:
                print(f"not found  {w}")
                rc = 1
                continue
            if len(cands) > 1:
                print(f"note: {w} exists in {', '.join(s.source for s in cands)}; using {cands[0].source} "
                      f"(pick another with --from-source)")
            print(install(root, cands[0], args.mode, args.force, dry=args.dry_run))
        sys.exit(rc)

    if not skills:
        print("No skills found in ~/.claude/skills, installed plugins, or extra sources.")
        print("Point at a folder or archive of skills with --source PATH (repeatable) or $DEEP_INIT_SKILL_SOURCES.")
        return
    try:
        interactive(root, skills, args.mode, args.dry_run)
    except (KeyboardInterrupt, InputClosed):
        print("\nCancelled; no further changes.")


if __name__ == "__main__":
    main()
