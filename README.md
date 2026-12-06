# Analytical Queueing Network Model of Google Online Boutique

[![Performance quality gate](https://github.com/Silvio777-hub/Analytical-QN-LQN-Model-of-a-Microservice-Application/actions/workflows/performance-gate.yml/badge.svg)](https://github.com/Silvio777-hub/Analytical-QN-LQN-Model-of-a-Microservice-Application/actions/workflows/performance-gate.yml)

An analytical performance-engineering project for the 11-centre Google Online Boutique microservice application. It solves an open queueing network, evaluates replica scenarios, compares model estimates with checked-in empirical runs, and provides reproducible validation and figure-generation scripts.

The reported queueing values are model outputs, not production guarantees. The checked-in multi-tier measurements diverge substantially from the canonical model; see [the validation report](docs/FINAL_REPORT.md) for the comparison and its limitations.

## Architecture

The model has 11 service centres. External requests enter at Frontend, then follow the configured routing matrix through Product Catalog, Currency, Cart/Redis, Recommendation, Ad, Checkout, Shipping, Payment, and Email services. Service-time, routing, and default replica inputs are stored in [`scripts/model/queueing_network_parameters.json`](scripts/model/queueing_network_parameters.json).

```mermaid
flowchart LR
  User --> Frontend
  Frontend --> ProductCatalog
  Frontend --> Currency
  Frontend --> Cart
  Frontend --> Recommendation
  Frontend --> Ad
  Frontend --> Checkout
  Cart --> Redis
  Recommendation --> ProductCatalog
  Checkout --> ProductCatalog
  Checkout --> Currency
  Checkout --> Cart
  Checkout --> Shipping
  Checkout --> Payment
  Checkout --> Email
```

## Quick start

**Version:** `1.0.0` (matches [`CITATION.cff`](CITATION.cff)) — tested on **Python 3.11–3.13** in [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -v
python scripts/model/queueing_network.py --arrival-rate 10.0 --replicas '{"Frontend":3}'
```

*(Note: `--arrival-rate` is the canonical flag used in CI; `--rate` and `--arrival` are supported aliases.)*

Or run the full reproducible pipeline (`.\run_all.ps1` on Windows, `./run_all.sh` on Linux/macOS).

## FastAPI service

Start the local-only API server (no authentication; bind to `127.0.0.1`, not `0.0.0.0` in untrusted networks):

```powershell
python -m uvicorn scripts.api.app:app --host 127.0.0.1 --port 8000
```

Endpoints:
1. **`POST /solve`** — Solve the 11-centre network:
   ```bash
   curl -s -X POST http://127.0.0.1:8000/solve -H "Content-Type: application/json" -d '{"arrival_rate": 10.0, "replicas": {"Frontend": 3}}'
   ```
2. **`GET /measurements`** — Return the 11-row `data/processed/empirical_measurements.csv` dataset as JSON:
   ```bash
   curl -s http://127.0.0.1:8000/measurements
   ```
3. **`POST /api/v1/scale-prediction`** — Return per-service `utilization`, Erlang-C `P_Q`, `response_time_ms`, and `queue_length`:
   ```bash
   curl -s -X POST http://127.0.0.1:8000/api/v1/scale-prediction -H "Content-Type: application/json" -d '{"lambda": 10.0, "replicas": {"Frontend": 3}}'
   ```

Run the analytical model in Docker from the repository root:

```powershell
docker build -f deployment/Dockerfile -t qn-model .
docker run --rm qn-model
```

The default container command runs `scripts/model/queueing_network.py` and prints its calculated system response time. *(Environment note: behind a corporate TLS-intercepting proxy, `docker build` may fail on `auth.docker.io` with `x509: certificate signed by unknown authority`; use pre-pulled base images or configure Docker Desktop's proxy/CA trust.)*

## Canonical model and evidence

Per-server utilization is

```text
rho_i = lambda_i * S_i / c_i
```

where `lambda_i` is the arrival rate reaching centre *i*, `S_i` is its mean service time, and `c_i` is its server count. For one server, this reduces to `lambda_i * S_i`. For M/M/1, `R_i = S_i / (1 - rho_i)`; replicated M/M/c centres use Erlang-C. The system metric is the visit-weighted sum `R_sys = sum(V_i * R_i)`.

The canonical model checks report the following analytical results:

| Input scenario | Model output |
|---|---|
| 10 req/s, Frontend c=1 | System response time 27.8971 ms |
| 10 req/s, Frontend c=3 | System response time 23.5095 ms |
| 100 req/s, Frontend c=3 | Frontend per-server utilization 0.629341045; Frontend response time 25.5562 ms; system response time 30.606750 ms |
| 50 req/s, Frontend c=3 | Frontend per-server utilization 0.314670522 |

These are analytical estimates using the canonical parameters. The checked-in multi-tier run is a separate empirical dataset and is not evidence that the model accurately predicts that run. USL coefficients are illustrative, and HPA thresholds/costs are policy scenarios—not measured or deployed configurations.

## Project structure

```text
.
├── .github/workflows/       CI and performance quality gate
├── data/processed/          Processed measurements and model inputs
├── deployment/              Dockerfile, Compose, and monitoring configuration
├── docs/                    Markdown report, model description, and project guide
├── results/*.json           Retained machine-readable analysis outputs
├── scripts/
│   ├── api/                 FastAPI application
│   ├── cli/                 Workflow command-line entry point
│   ├── data_collection/     Trace parsing and measurement tools
│   ├── model/               MVA, M/G/1, USL, and HPA analyses
│   └── validation/          Figure generation and validation helpers
├── tests/                   Solver, pipeline, and API tests
├── LICENSE
└── requirements.txt
```

Generated PNGs, dashboards, Word/PDF documents, presentations, raw data, caches, and local configuration are intentionally excluded from Git. Generated figures are reproducible from the committed scripts and processed inputs; no binary figure gallery is linked here.

## Reproduce analyses

From the repository root:

```powershell
python scripts/model/queueing_network.py --arrival-rate 100 --replicas '{"Frontend":3}' --save
python scripts/model/queueing_network.py --arrival-rate 50 --replicas '{"Frontend":3}' --save
python scripts/model/queueing_network.py --arrival-rate 10 --replicas '{"Frontend":3}' --save
python scripts/model/queueing_network.py --sweep --replicas '{"Frontend":3}'
python scripts/model/mg1_variance_analyzer.py
python scripts/model/usl_analyzer.py
python scripts/model/hpa_policy_optimizer.py
python scripts/recompute_multitier_predictions.py
python scripts/validation/generate_publication_figures.py
python scripts/validation/generate_report_figures.py
python scripts/validation/generate_multitier_figure.py
python scripts/ci_performance_gate.py
python scripts/validate_report.py
python -m pytest tests/ -q
```

The scripts write generated image files beneath `results/figures/`; these files are local-only and ignored by Git. [`docs/Complete_Project_Explanation.md`](docs/Complete_Project_Explanation.md) describes the equations, evidence boundaries, and source/data provenance for each figure. To create the local Word version, run:

```powershell
python scripts/generate_project_explanation_docx.py
```

## Validation and deployment

- [`docs/FINAL_REPORT.md`](docs/FINAL_REPORT.md) records canonical outputs and the separate empirical comparison.
- [`docs/model_description.md`](docs/model_description.md) documents the model structure, traffic equations, utilization, M/M/1 & M/M/c Erlang-C response time, and assumptions.
- [`data/DATA_DICTIONARY.md`](data/DATA_DICTIONARY.md) documents CSV schemas, units, and dataset separation.
- [`ARCHITECTURE.md`](ARCHITECTURE.md) shows the service call graph and telemetry/solver data flow.
- The CI workflows run on Python 3.11–3.13.
- `deployment/docker-compose.yaml` describes the optional Online Boutique + monitoring stack (OFF by default). The canonical thesis evidence comes from the October 8, 2026 run (`start_time: 2026-10-08T17:58:26Z`, Locust `5.0` req/s, `687` traces / `6,642` spans). To start/stop the live stack locally:
  ```powershell
  Copy-Item .env.example .env
  docker compose -f deployment/docker-compose.yaml --env-file .env up -d
  # Expected ports: Frontend :8081 (or :8080), Prometheus :9090, Jaeger :16686, Grafana :3100, cAdvisor :8081/:8082
  docker compose -f deployment/docker-compose.yaml --env-file .env down
  ```

## License and attribution

This project is distributed under the license in [`LICENSE`](LICENSE). The benchmark application is based on [Google Cloud Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo).
