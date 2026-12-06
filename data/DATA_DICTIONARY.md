# Data Dictionary (`data/`)

## 1. Datasets Overview (Do Not Conflate)

| File | Rows / Cols | Role | Script Consumer(s) | Input vs Output |
|---|---:|---|---|---|
| `data/processed/empirical_measurements.csv` | 11 / 4 | Per-service single-run measurements (5 req/s baseline) | `scripts/api/app.py` (`/measurements`), `scripts/validation/generate_report_figures.py`, `scripts/validation/compare.py` | Input |
| `data/processed/multitier_empirical_measurements.csv` | 4 / 7 | Multi-tier load-test summary ($\lambda \in \{2, 5, 8, 10\}$ req/s) | `scripts/recompute_multitier_predictions.py`, `scripts/validate_report.py`, `scripts/validation/generate_publication_figures.py`, `scripts/validation/generate_multitier_figure.py` | Input (`empirical_*`) + Computed (`model_predicted_rt_ms`) |
| `data/processed/metrics_20261008_164134.csv` | 11 / 4 | Parsed Prometheus run (`2026-10-08 16:41:34` UTC) | `scripts/validation/compare.py` (optional `--measurements`) | Parsed output / Input |
| `data/processed/metrics_20261008_192548.csv` | 11 / 4 | Parsed Prometheus run (`2026-10-08 19:25:48` UTC, Frontend `26.37` req/s) | Historical comparison | Parsed output |

**Important**: `empirical_measurements.csv` and `multitier_empirical_measurements.csv` are **different datasets from different runs**—never substitute one for the other.

## 2. Why `Frontend` `cpu_utilization` Differs Across CSVs

- `empirical_measurements.csv` records `Frontend cpu_utilization = 0.5800` (58.0% of 1 vCPU in that run/aggregation).
- `metrics_20261008_164134.csv` records `Frontend cpu_utilization = 0.0048` (0.48% from `prometheus_data_20261008_164134.json`).
- These are **not contradictory**: they come from different collection runs and CPU aggregation windows.

## 3. Column Definitions & Units

- `service`: Microservice name (must match the 11 canonical names in `scripts/model/queueing_network_parameters.json`).
- `request_rate` / `target_rps` / `empirical_throughput`: Requests per second (`req/s`).
- `mean_response_time_s`: Mean response time in **seconds (`s`)**.
- `empirical_mean_rt_ms`, `empirical_p95_rt_ms`, `model_predicted_rt_ms`: Response times in **milliseconds (`ms`)**.
- `cpu_utilization`: Fractional utilization in **`[0, 1]`** (not `0–100%`).
- `success_rate`: Fractional HTTP success rate in **`[0, 1]`** (`0.723–0.84` in `multitier_empirical_measurements.csv`).
- `sample_count`: Positive integer count of observed requests.

## 4. Validation Rules

- `0 <= cpu_utilization <= 1`
- `mean_response_time_s > 0` and `*_rt_ms > 0`
- `request_rate >= 0`
- No `NaN`, empty cells, or duplicate `service` rows.
