---
name: project-index
description: Keep this project's Claude index current and add skills to the project. Use when the user asks to refresh, rebuild or update the project index or CLAUDE.md after code changes, asks "where is X handled" and FILE_INDEX.md looks stale, or wants to add, list or copy existing skills into this project's .claude/skills folder.
---

# Project index (installed by deep-init)

This project was initialized with deep-init. Its map lives in `.claude/index/`:

- `FILE_INDEX.md`: one line per file (or per collapsed group of data files), grouped by directory, with component tags. Search it before broad greps.
- `COMPONENTS.md`: the major components, what each is for, key paths and entry points.
- `summaries.json`: the stored summaries, keyed by path, each with the content hash it was written against.
- `manifest.json`: raw scan output; regenerated on every scan and git-ignored.

The tools are in this skill's `scripts/` folder. Run them from the project root with `python` (or `python3`, or `py` on Windows).

## Refresh the index

1. `python .claude/skills/project-index/scripts/scan_project.py scan` to rescan. Only changed files get new hashes.
2. `python .claude/skills/project-index/scripts/scan_project.py pending --json` to list units that are missing or stale. Stale entries include the previous summary, so revise it rather than starting over.
3. Read each pending file and write a one-line summary (at most about 25 words: what the file is responsible for, key symbols it defines, notable dependencies). Tag each with an existing component name from `COMPONENTS.md`, or a new one if something genuinely new appeared. Save them as a JSON object `{"path": {"summary": "...", "component": "..."}}` in a scratch file. With more than about 60 pending units, split the batches across subagents and have each return that JSON.
4. `python .claude/skills/project-index/scripts/scan_project.py set --from <file.json>` for each batch.
5. `python .claude/skills/project-index/scripts/scan_project.py render` to rebuild `FILE_INDEX.md`.
6. If components were added, removed or reshaped, update `COMPONENTS.md` and the block between `<!-- deep-init:start -->` and `<!-- deep-init:end -->` in `CLAUDE.md`. Leave everything outside that block alone; it belongs to the people who work here.

Report what changed in a few lines: how many summaries were refreshed, and any component-level change.

## Add skills to this project

Interactive picker (best run by the user in their own terminal, since it prompts):

```
python .claude/skills/project-index/scripts/add_skills.py
```

From within a session, where there is no terminal to prompt in:

1. `python .claude/skills/project-index/scripts/add_skills.py --list --json` to see what is available (user skills, plugin skills, and any extra sources in `$DEEP_INIT_SKILL_SOURCES` or passed with `--source PATH`).
2. Ask the user which ones they want. With four or fewer candidates, use a multi-select question; otherwise show a short numbered list and let them reply with names.
3. `python .claude/skills/project-index/scripts/add_skills.py --add name1,name2` (add `--force` only after the user agrees to overwrite).

Skills are copied by default so the project stays self-contained for teammates; `--mode link` symlinks instead (falls back to copy where symlinks are not allowed, such as Windows without Developer Mode). Installs are recorded in `.claude/skills.lock.json`.
