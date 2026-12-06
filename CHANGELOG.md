# Changelog

All notable changes are recorded from repository git history.

## Unreleased (Audit & Reliability Fixes — 2026-12-06)
- **Fixed** Erlang-C queueing probability bug in `scripts/api/app.py` (`/api/v1/scale-prediction`): pass offered load `a = rho * c` to overflow-free `erlang_c_pq(a, c)` instead of dividing `rho` by `c` twice; added `c < 1` input validation returning HTTP 400.
- **Added** 6 Erlang-C unit & API tests in `tests/test_api.py`.
- **Fixed** `deployment/docker-compose.yaml` Grafana header port comment (`3000` -> `3100`) and added default `${GF_SECURITY_ADMIN_PASSWORD:-changeme}` fallback; added `.env.example`.
- **Fixed** `scripts/capture_docker_digests.py` to fall back to `docker image inspect` for `RepoDigests`.
- **Added** `metadata` (`generated_at`, `generated_by`, `source`, `git_commit`, `solver_version`) to `results/model_predictions.json` via `scripts/model/queueing_network.py`, `provenance` to `scripts/model/queueing_network_parameters.json`, and fit metadata to `results/usl_parameters.json`.
- **Added** `data/DATA_DICTIONARY.md`, `ARCHITECTURE.md`, `run_all.ps1`, `run_all.sh`, and updated `README.md`, `docs/model_description.md`, `docs/Complete_Project_Explanation.md`, `docs/FINAL_REPORT.md`, and `data/raw/README.md`.
- **Unignored** `scripts/generate_project_explanation_docx.py` and `scripts/api/static/` in `.gitignore`.

## `50b5541` — 2026-12-06
- Added `data/raw/sample_jaeger_traces.json` CI fixture so `tests/test_pipeline.py` passes on GitHub Actions.

## `a13b554` — 2026-12-06
- Fixed `PROJECT_ROOT` path in `scripts/api/app.py` resolving 500 errors in `/solve` and `/measurements`.

## `5797d1e` — 2026-12-06
- Final cleanup and professional repository packaging.

## `294b030` — 2026-12-06
- Fixed per-server utilization `rho_i / c_i`, labeled `c=1` vs `c=3`, labeled USL/HPA as illustrative/policy assumptions, and fixed `deployment/Dockerfile` `CMD`.

## `2220495` — 2026-10-08
- Synchronized processed telemetry data and model parameters with canonical October 8, 2026 Jaeger traces.
