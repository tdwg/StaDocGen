# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

<!-- deep-init:start (generated 2026-12-24; edits inside this block are replaced on refresh) -->
## Project overview
StaDocGen builds static HTML documentation websites for TDWG biodiversity data standards (Latimer Core, MIDS, Mineralogy Extension) from each standard's tabular term lists, SSSOM mappings and markdown. Each namespace folder is an independent Flask + Frozen-Flask instance; its frozen `app/build/` is mirrored into the standard's own repo for GitHub Pages. Maintained by the TDWG standards authors; the output is read by data publishers implementing the standards.

**Stack:** Python 3.11, Flask, Frozen-Flask, Jinja2, pandas, markdown2, PyYAML; vendored Bootstrap theme; no tests, linter or CI.

## Working in this repo
- Setup: `python -m venv .venv-stadocgen && .\.venv-stadocgen\Scripts\activate && pip install -r requirements.txt` (README; `init.bat` activates the venv)
- Run: `cd <ns>/app && python freeze.py` (dev server; mids/ltc :8001, minext :7000; from `freeze.py`)
- Build: `cd <ns>/app && python freeze.py build` (writes `app/build/`)
- Publish: `python publish_build.py <ns> [--dry-run]` (needs `<NS>_REPO` in `.env`; see `.env.example`)
- Test / lint: none. Verify by running the dev server and viewing pages.

## Architecture
| Component | Purpose | Where |
|---|---|---|
| `mids` | MIDS site app: routes, templates, md, custom CSS/JS, frozen `/api/*.json` | `mids/app/` |
| `mids-data` | MIDS source TSV/SSSOM, output TSVs, copy + transformer scripts | `mids/app/data/`, `mids/app/utils/` |
| `ltc` | Latimer Core site app incl. French `/fr/` pages | `ltc/app/` |
| `ltc-data` | LtC source/output CSVs, transformations, translation workflow | `ltc/app/data/`, `ltc/app/utils/` |
| `minext` | Mineralogy Extension site app | `minext/app/` |
| `minext-data` | MinExt source/output CSVs and transformations | `minext/app/data/`, `minext/app/utils/` |
| `theme` | Vendored Bootstrap theme copied into every instance (do not edit) | `<ns>/app/static/assets/` |
| `publishing` | Mirror a build into the standard repo's `docs/` | `publish_build.py`, `.env.example` |
| `docs` | Repo-level docs and legacy Writerside export | `README.md`, `instances.md`, `docs/` |
| `tdwg-metadata` | Metadata-field spreadsheets and rs.tdwg.org reference CSVs (not an instance) | `tdwg-metadata/` |
| `tooling` | venv, requirements, `globals.py`, git attributes | repo root |

Details, dependencies and gotchas: `.claude/index/COMPONENTS.md`.

## Finding things
- `.claude/index/FILE_INDEX.md` has a one-line summary of every file, grouped by directory and tagged by component. Search it (Grep for a concept, symbol or `[tag]`) before broad codebase searches.
- The index is refreshed with the `project-index` skill; if a summary looks wrong or stale, refresh rather than trusting it.
- Committed `app/build/` folders are generated output and are not in the index.

## Conventions
- Instances never import from each other; copy the pattern instead. New standard = copy an instance folder and rename it to the namespace.
- `freeze.py` is the application; `routes.py` is gone and `main.py`/`__init__.py` in `mids` and `minext` are stale.
- Routes carry leading and trailing slashes; `FREEZER_RELATIVE_URLS` is on, so links and static paths must be depth-relative.
- `data/source(s)/` is verbatim upstream; fix upstream and re-copy. `data/output/` is what templates read.
- Match each file's existing pandas `lineterminator`; four MIDS output TSVs are CRLF-pinned in `.gitattributes`.
- Naming: html/csv use hyphens, py/md/folders use underscores (not uniformly applied).
- Per-instance CSS/JS overrides live in `static/custom/`; `static/assets/` is the shared theme.

## Scope
Sessions here are scoped to this project: reads outside the working directory are blocked (see `.claude/settings.local.json`). Skills this project relies on are vendored in `.claude/skills/`.
<!-- deep-init:end -->

## What this is

StaDocGen generates static HTML documentation websites for TDWG data standards from tabular source data (CSV/TSV, SSSOM mappings) plus markdown content, using Flask + Jinja2 and Frozen-Flask. There is no test suite, linter, or CI; "testing" means running the dev server and viewing pages.

## Instances

Each top-level folder named after a standard namespace is an independent **instance** — its own Flask app, templates, static assets, data, and build. Instances share no code (copying patterns between them is expected; importing between them is not). `instances.md` lists them and their status.

- `ltc/` — Latimer Core (maintenance; has French translation routes/templates under `fr/`)
- `mids/` — Minimum Information about a Digital Specimen (most active; has public review pages and static JSON "API")
- `minext/` — Mineralogy Extension to Darwin Core
- `tdwg-metadata/` — metadata field spreadsheets/reference, not a Flask instance
- `docs/` — markdown docs exported from a legacy Writerside project (`docs/md/*.md` covers building, templates, utilities)
- `globals.py` (repo root) — `get_project_root()` etc. The MIDS utility scripts insert the repo root into `sys.path` before importing it; the LtC and MinExt copy scripts just `import globals`, so run those with the repo root on `PYTHONPATH` (or from PyCharm with the repo as content root).

## Instance structure (`<ns>/app/`)

- `freeze.py` — **the actual application**: defines all routes, reads `meta.yml`, renders markdown (`markdown2`) and TSVs (`pandas`) into Jinja templates, and freezes to `build/`. `routes.py` is deprecated/absent.
- `meta.yml` — standard metadata (title, links, source file URLs) passed to templates
- `md/` — page content markdown, copied from the standard's own GitHub repo (e.g. `tdwg/mids/source/md`)
- `data/source(s)/` — verbatim source files copied from the standard's repo; never hand-edit, change them upstream and re-copy
- `data/output/` — transformed TSVs that `freeze.py` actually reads
- `utils/` — copy-source scripts and transformers (source → output)
- `templates/` (`base.html` + `includes/<page>/` partials), `static/assets/` (shared theme, do not change), `static/custom/` (per-instance CSS/JS overrides), `static/.../images`
- `build/` — Frozen-Flask output, committed; this is what gets published

## Commands

Setup (Python 3.11, pip + venv; conda is known to break Frozen-Flask). The README calls the venv `.stadocgen-venv`, but the checked-out one and `init.bat` use `.venv-stadocgen`:
```
python -m venv .venv-stadocgen
.\.venv-stadocgen\Scripts\activate    # Windows (or run init.bat)
pip install -r requirements.txt       # note: requirements.txt is UTF-16 encoded
```

`freeze.py` opens `meta.yml`, `md/...`, and `data/...` with paths relative to the **app directory**, so run it from there:
```
cd mids/app
python freeze.py          # dev server: mids and ltc on http://127.0.0.1:8001, minext on :7000
python freeze.py build    # freeze static site into app/build/
```
`ltc` also supports `flask run` from `ltc/` (its `app/__init__.py` chdirs into `app/` and imports `freeze.app`). The `mids` and `minext` `__init__.py`/`main.py` files are stale (no routes / import a nonexistent `routes` module), so use `python freeze.py` for them.

Data refresh pipeline (per instance, before building):
- MIDS: `python mids/app/utils/copy-source-files.py` (downloads TSV/SSSOM/md/yml from tdwg/mids). Then, from `mids/app/utils/transformers/` (the scripts derive the instance path from the CWD as `cwd.parent.parent.parent`): `source_yaml_validator.py` first, then `process_files.py`, then `write_filters_json.py`, which writes `api/filters.json` / `api/data.json` into **both** `app/api/` and `app/build/api/`. The `/api/data.json` route also rewrites `app/api/data.json` whenever it is rendered.
- MinExt: `copy_source_files.py` then `utils/transformations/terms_transformations.py` (required source column headers are listed in `minext/README.md`).
- LtC: scripts in `ltc/app/utils/file-utils/` and `ltc/app/utils/transformations/`. The translation workflow requires manual cleanup (see `ltc/app/Translations-README.md`). `file-utils/copy_build_files.py` has a hardcoded target path and is superseded by `publish_build.py`.

Publishing: `python publish_build.py <ns>` (add `--dry-run` to preview). It fast-forward-pulls the target repo (path from `<NS>_REPO` in `.env`, see `.env.example`; aborts if the target is dirty), zips the current `docs/` to `backups/<ns>/`, then replaces `docs/` with `<ns>/app/build/`. It never touches the target's `docs/CNAME`. It doesn't commit; review and PR in the standard's repo.

## Conventions and gotchas

- In `freeze.py`, every route must have leading **and** trailing slashes (e.g. `/terms/`) so Frozen-Flask emits `terms/index.html`. `FREEZER_RELATIVE_URLS = True`, so templates must build links/static paths that work relative to page depth.
- GitHub Pages can't serve dynamic endpoints: MIDS's `/api/*.json` routes exist so they get frozen into static JSON files that the mappings page JS fetches (see `mids/app/README.md`).
- TSV reads are inconsistent about `lineterminator` (`'\n'` vs `'\r'`) per file; match the existing call for a given file rather than "fixing" it. `.gitattributes` normalizes everything to LF **except** four MIDS output TSVs (`discipline_terms`, `examples`, `mappings`, `master-list`) that are marked `-text` because `freeze.py` parses them with `lineterminator='\r'`; keep them CRLF byte-for-byte.
- File naming (from README): html and csv use hyphens (`quick-reference.html`); py, md, and folders use underscores. Existing files don't all follow this.
- New standards: copy an existing instance folder and rename it to the standard's namespace.
