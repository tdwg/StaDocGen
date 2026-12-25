# Components: stadocgen

_Maintained by deep-init; edit freely, the refresh keeps your wording where it still holds._

StaDocGen turns each TDWG data standard's tabular term lists, SSSOM mappings and markdown into a static documentation website. Per instance, a copy script downloads the standard's source files from its GitHub repo into `data/source(s)/` and `md/`; transformer scripts reshape them into `data/output/`; `freeze.py` (a Flask app) renders those outputs plus `meta.yml` into Jinja templates and, with Frozen-Flask, writes the site to `app/build/`; `publish_build.py` then mirrors `build/` into the standard repo's `docs/` folder for GitHub Pages. The three instances (`ltc`, `mids`, `minext`) share no code: the pattern is copied, including the vendored theme.

```mermaid
flowchart LR
  upstream[standard repo on GitHub] -->|copy_source_files| src[data/source + md]
  src -->|transformers| out[data/output]
  out --> freeze[freeze.py + templates]
  meta[meta.yml] --> freeze
  freeze -->|python freeze.py build| build[app/build]
  build -->|publish_build.py ns| docs[standard repo docs/ for GitHub Pages]
```

## mids: MIDS instance app
- **Purpose:** Documentation site for Minimum Information about a Digital Specimen: home, information elements (with MIDS levels, disciplines, schemas), mappings, resources (tools and glossary), about, and public-review pages.
- **Key paths:** `mids/app/freeze.py`, `mids/app/meta.yml`, `mids/app/templates/` (`base.html` + `includes/<page>/`), `mids/app/md/`, `mids/app/static/custom/`, `mids/app/api/`
- **Entry points:** `cd mids/app && python freeze.py` (dev server :8001) / `python freeze.py build`
- **Depends on:** `mids-data` outputs, `theme`
- **Notes:** The `/api/data.json` and `/api/filters.json` routes exist so Frozen-Flask writes static JSON that `static/custom/js/mappings-filters.js` fetches on GitHub Pages; the data route also rewrites `app/api/data.json` on every render. `mids/main.py` and `mids/app/__init__.py` are stale (no routes). Several TSVs are read with `lineterminator='\r'`; see `.gitattributes`.

## mids-data: MIDS data and transformers
- **Purpose:** Verbatim source TSV/SSSOM/YAML from tdwg/mids and the transformed TSVs that `freeze.py` reads.
- **Key paths:** `mids/app/data/source/`, `mids/app/data/output/`, `mids/app/utils/copy-source-files.py`, `mids/app/utils/transformers/`
- **Entry points:** `python mids/app/utils/copy-source-files.py`; then from `mids/app/utils/transformers/`: `source_yaml_validator.py`, `process_files.py`, `write_filters_json.py`
- **Depends on:** raw.githubusercontent.com (tdwg/mids), repo-root `globals.py`
- **Notes:** Transformer scripts locate the instance as `Path().absolute().parent.parent.parent`, so they must run from the transformers folder. `write_filters_json.py` writes JSON into both `app/api/` and `app/build/api/`. Four output TSVs are pinned to CRLF in `.gitattributes`; never normalize them.

## ltc: Latimer Core instance app
- **Purpose:** Documentation site for Latimer Core: home, term list, quick reference, resources (class/ER diagrams), plus French translations under `/fr/` and `/terms/fr/`.
- **Key paths:** `ltc/app/freeze.py`, `ltc/app/meta.yml`, `ltc/app/templates/` (incl. `templates/fr/`), `ltc/app/md/` (incl. `md/fr/`), `ltc/app/static/custom/`
- **Entry points:** `cd ltc/app && python freeze.py` (:8001) / `python freeze.py build`; also `flask run` from `ltc/` via `ltc/app/__init__.py`
- **Depends on:** `ltc-data` outputs, `theme`
- **Notes:** Maintenance mode. The only instance whose `__init__.py` works with `flask run` (it chdirs into `app/`).

## ltc-data: LtC data and transformations
- **Purpose:** Source CSVs (terms, categories, datatypes, namespaces, SSSOM mapping, translations from rs.tdwg.org) and the output CSVs built from them, including the French translation term list.
- **Key paths:** `ltc/app/data/sources/`, `ltc/app/data/output/`, `ltc/app/utils/file-utils/`, `ltc/app/utils/transformations/`, `ltc/app/utils/translations.yml`
- **Entry points:** `copy_source_files.py`, then `terms_transformations.py`, `sssom_transformations.py`, `translation_transformations.py`
- **Depends on:** tdwg/ltc and tdwg/rs.tdwg.org on GitHub, repo-root `globals.py` (imported bare: needs repo root on `PYTHONPATH`)
- **Notes:** The translation workflow needs manual cleanup (duplicate terms across classes, untranslated borrowed terms); see `ltc/app/Translations-README.md`. `copy_build_files.py` has a hardcoded target and is superseded by `publish_build.py`.

## minext: Mineralogy Extension instance app
- **Purpose:** Documentation site for the Mineralogy Extension to Darwin Core: home, term list (incl. metadata terms), quick reference, material categories with diagrams.
- **Key paths:** `minext/app/freeze.py`, `minext/app/meta.yml`, `minext/app/templates/`, `minext/app/md/`, `minext/app/static/custom/`
- **Entry points:** `cd minext/app && python freeze.py` (dev server **:7000**) / `python freeze.py build`
- **Depends on:** `minext-data` outputs, `theme`
- **Notes:** `minext/main.py` is stale. Required source column headers are listed in `minext/README.md`.

## minext-data: MinExt data and transformations
- **Purpose:** Source CSVs from tdwg/mineralogy and the term-list/namespace outputs read by `freeze.py`.
- **Key paths:** `minext/app/data/sources/`, `minext/app/data/output/`, `minext/app/utils/copy_source_files.py`, `minext/app/utils/transformations/terms_transformations.py`
- **Entry points:** `copy_source_files.py` then `terms_transformations.py`
- **Depends on:** tdwg/mineralogy on GitHub, repo-root `globals.py` (bare import)

## theme: Vendored static theme
- **Purpose:** Bootstrap-based theme (CSS, JS, webfonts, Font Awesome, logos) copied identically into each instance's `static/assets/`.
- **Key paths:** `<ns>/app/static/assets/theme/`, `<ns>/app/static/assets/images/`
- **Notes:** Do not change. Per-instance styling goes in `static/custom/css/custom.css`; shared JS helpers (`app-script.js`, `fullscreen.js`, `svg-pan-zoom.js`) are duplicated under `static/custom/js/` in every instance. Minified files, fonts and images are auto-described in the index, not summarized.

## publishing: Build to standard repo
- **Purpose:** Copy a frozen `build/` into the local clone of the standard's repo so it can be committed and served by GitHub Pages.
- **Key paths:** `publish_build.py`, `.env.example` (`MIDS_REPO`, `LTC_REPO`, `MINEXT_REPO`, `BACKUP_DIR`), `backups/` (git-ignored)
- **Entry points:** `python publish_build.py <ns> [--dry-run]`
- **Notes:** Fast-forward pulls the target and aborts if it is dirty; zips the old `docs/` to `backups/<ns>/`; never touches `docs/CNAME`; does not commit. Each instance's `app/build/` is committed here too and is excluded from the file index.

## docs: Repository documentation
- **Purpose:** How StaDocGen works and how to build and publish: `README.md` (naming conventions, setup, build), `instances.md` (instance status), `CLAUDE.md`, and `docs/md/` (markdown exported from a legacy Writerside project: building, templates, markdown workflow, utilities, per-standard notes).
- **Key paths:** `README.md`, `instances.md`, `docs/`, per-folder `README.md` files inside instances

## tdwg-metadata: Metadata field reference
- **Purpose:** Spreadsheets of TDWG standards metadata fields and reference CSVs mirrored from rs.tdwg.org; intended to document table schemas. Not a Flask instance.
- **Key paths:** `tdwg-metadata/tdwg-metadata-fields.xlsx|.xlsm`, `tdwg-metadata/reference/rs.tdwg.org/*.csv`, `tdwg-metadata/main.py`

## tooling: Dev configuration
- **Purpose:** Environment and repo hygiene: `requirements.txt` (UTF-16 encoded), `init.bat` (activates `.venv-stadocgen`), `globals.py` (`get_project_root()`), `.gitattributes` (LF everywhere except four CRLF-pinned MIDS TSVs), `.gitignore`, `.claude/`.
- **Notes:** Python 3.11 with pip + venv; conda is known to break Frozen-Flask.

## Known loose ends (found while indexing, 2026-12-24)
Observations, not fixes. Verify before acting; the three marked ✓ were re-checked against the code.
- Resolved 2026-12-24: `mids/app/templates/resources.html` no longer prints the resources markdown; `md/resources-content.md` is a headings-only stub upstream in tdwg/mids. Restore a `{{ content_markdown }}` line in the template once the upstream content is filled in.
- ✓ `mids/app/static/custom/js/mappings-filters.js` fetches the hardcoded production URLs `https://mids.tdwg.org/api/*.json` (relative `/api/...` fetches are commented out), so the filterable mappings table reads live data even on the dev server; `base.html` loads it on every page.
- ✓ `minext/app/templates/includes/global/page-footer.html` still links to the Latimer Core GitHub repo.
- `mids/app/templates/levels.html` has no route and includes templates that do not exist; `includes/information-elements/mappings-table.html` is never rendered.
- Unreferenced files: `mids/app/md/mids_public_review_landing_page.md` (duplicate of the hyphenated file), `ltc/app/md/*-fr.md` at the `md/` root (duplicates of `md/fr/`), `ltc/app/static/custom/css/bs-callouts.css`, `logo.css`/`fullscreen.js`/`svg-pan-zoom.js` in MIDS, `minext/app/data/sources/chrono.csv`, `minext/app/data/output/minext-namespaces.csv` and `minext-target.csv`, `minext/app/md/requirements-header.md`.
- `mids/app/data/source/mids_abcd_biology_1.sssom.yml` is not in the copy script's download list (the current file is `mids_abcd2_biology_1`); the SSSOM `.yml` files are read only by `source_yaml_validator.py`.
- The LtC utils READMEs disagree on transformation script order.
