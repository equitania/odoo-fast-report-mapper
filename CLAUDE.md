# CLAUDE.md

odoo-fast-report-mapper (PyPI name `odoo-fast-report-mapper-equitania`) is a Click CLI that creates and manages FastReport entries in Odoo from YAML report definitions. It targets the FastReport module for Odoo (https://www.ownerp.com/odoo-fastreport). Console scripts: `odoo-fast-report-mapper` and the short alias `odoo-fr-mapper`; `odoo-fr-mapper --init` writes a `.env` template.

## Commands

```bash
uv sync && venv+          # .venv + project (editable) + dev dependency group
uv run pip-audit          # dependency vulnerability scan
python -m pytest tests/ -v
uv build
```

## Notes

- `OdooConnection` in `_connection.py` is a single merged class (no inheritance hierarchy since v1.0). The package is a single-package layout; the version lives in `odoo_fast_report_mapper/__version__.py` (dynamic in `pyproject.toml`).
- Connection settings come from a `.env` file (`--env_path` for another location); report definitions are YAML files (examples in `yaml_examples/reports_yaml/`). `ODOO_API_KEY` takes precedence over `ODOO_PASSWORD` (Odoo 14 or newer). `ODOO_LANGUAGE` takes an Odoo locale code such as `de_DE` (legacy values `ger`, `eng` still work).
- `ODOO_WORKFLOW`: 0 = mapping only (default), 1 = testing only, 2 = mapping and testing.
- Report names are bilingual (`ger` / `eng` keys). `eq_export_type` defaults to `pdf`.
- The minimum Python version 3.10 is set by the dependency `odoorpc-toolbox`.

## Branch strategy and releases

- Trunk is `develop`: the single long-lived branch and the default branch on both remotes. All work merges into `develop`.
- There are no `staging` or `production` branches. The old GitFlow branches were retired (dead since 2020, 238 commits behind); do not recreate them. Feature work uses short-lived topic branches off `develop`, merged via GitLab MR.
- Releases are tags, not branches: bump the version, tag `vX.Y.Z` on `develop` and push the tag to both remotes. Publishing to PyPI is done locally with `uvpublish` (no CI release).
- Dual-remote rule: push branches and tags to `origin` (GitLab, MR and source of truth) and `upstream` (GitHub mirror) so they stay identical.
