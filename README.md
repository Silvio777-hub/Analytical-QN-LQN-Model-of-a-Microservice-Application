# Analytical Queueing Network (QN/LQN) Model of Google Online Boutique

**University of Florence — Software Performance Engineering**  
**Authors:** Essa Janneh & Modi JM Silvio  
**Academic Year:** 2025/2026  

[![SPE Performance Quality Gate](https://github.com/Silvio777-hub/Analytical-QN-LQN-Model-of-a-Microservice-Application/actions/workflows/performance-gate.yml/badge.svg)](https://github.com/Silvio777-hub/Analytical-QN-LQN-Model-of-a-Microservice-Application/actions)
[![Test Suite](https://img.shields.io/badge/pytest-tests%20run%20in%20CI-brightgreen.svg)](tests/)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](https://www.python.org/)

---

## 📌 Executive Summary

This repository contains the complete analytical performance engineering pipeline, Open Queueing Network (QN) and Layered Queueing Network (LQN) mathematical models, empirical telemetry extraction tools, and validation suite for the **Google Online Boutique** cloud-native microservice application.

### Key Architectural Findings:
1. **Single Structural Bottleneck**: The **Frontend** microservice is the sole structural bottleneck ($S_0 = 18.88\text{ ms}$ exclusive CPU demand), saturating at $\lambda_{\text{sat}} = 52.97\text{ req/s}$ with a $13.43\times$ demand imbalance ratio over downstream services.
2. **Single-Replica Saturation**: The canonical queueing model estimates Frontend saturation at **52.97 req/s**. This is a model boundary, not a measured SLA threshold.
3. **Replica Scaling Scenario**: **MODEL EXTRAPOLATION - NOT MEASURED**: the USL estimates **148.75 req/s** at three replicas using **ILLUSTRATIVE FIT - NOT MEASURED** coefficients (see `scripts/model/usl_analyzer.py:70`).
4. **HPA Policy Scenario**: The **250 ms operational target**, **500 ms policy assumption (not verified)**, **90.6% CPU target**, and **$130.34/month cost** are **POLICY ASSUMPTION - NOT DEPLOYED / NOT MEASURED**.

---

## 🏛️ Microservice Inventory (All 11 Services)

The application consists of 11 distinct microservices deployed in Docker containers and communicating via gRPC/HTTP:

| Node Index | Microservice | Implementation Language | Intrinsic Demand $S_i$ (ms) | Visit Ratio $V_i$ | Primary Downstream Dependencies |
| :---: | :--- | :---: | :---: | :---: | :--- |
| **0** | **Frontend** *(Bottleneck)* | Go | **18.88** | 1.0000 | ProductCatalog, Currency, Cart, Recommendation, Ad, Checkout |
| **1** | ProductCatalogService | Go | 0.32 | 0.6369 | None (Leaf node) |
| **2** | CurrencyService | Node.js | 1.60 | 0.2771 | None (Leaf node) |
| **3** | CartService | C# / .NET | 35.23 | 0.0399 | Redis State Store |
| **4** | RecommendationService | Python | 3.83 | 0.0898 | ProductCatalogService |
| **5** | AdService | Java | 19.88 | 0.0218 | None (Leaf node) |
| **6** | CheckoutService | Go | 33.52 | 0.0367 | ProductCatalog, Currency, Cart, Shipping, Payment, Email |
| **7** | ShippingService | Go | 13.44 | 0.0142 | None (Leaf node) |
| **8** | PaymentService | Node.js | 47.94 | 0.0051 | None (Leaf node) |
| **9** | EmailService | Python | 1.29 | 0.0051 | None (Leaf node) |
| **10** | Redis (State Store) | C | 2.00 | 0.0379 | None (Leaf node) |

---

Redis's 2 ms service-time input is a configured/default baseline, not a
trace-measured value.

## 📐 Mathematical Model Formulation

### 1. Open Jackson Queueing Network & Mean Value Analysis (MVA)
The microservices application is modeled as an Open Jackson Queueing Network with $K = 11$ single-server ($M/M/1$) or multi-server ($M/M/c$) service centres.

- **Traffic Equations**:
  $$V_i = q_i + \sum_{j=0}^{K-1} V_j P_{j,i} \implies \mathbf{V} = (\mathbf{I} - \mathbf{P}^T)^{-1} \mathbf{q}$$
- **Service Centre Utilization**:
  $$\rho_i = \frac{\lambda V_i S_i}{c_i} \quad (\rho_i < 1 \text{ for stability})$$
- **Residence Time ($M/M/1$)**:
  $$R_i(\lambda) = \frac{S_i}{1 - \rho_i} = \frac{S_i}{1 - \lambda V_i S_i}$$
- **Total System Response Time**:
  $$R_{\text{sys}}(\lambda) = \sum_{i=0}^{K-1} V_i R_i(\lambda)$$

---

## 📊 Canonical Model vs. Live Multi-Tier Empirical Run

| Metric | Canonical Model Parameters | Checked-in Multi-Tier Run (`multitier_empirical_measurements.csv`) |
| :--- | :--- | :--- |
| **Weighted system RT @ $\lambda=10$ req/s** | **27.90 ms (c=1) / 23.51 ms (c=3, current Frontend replicas=3)** | **2,887.90 ms** observed mean |
| **Frontend response @ $\lambda=10$ req/s** | **23.27 ms (c=1) / 18.89 ms (c=3)** | Not separately reported in this CSV |
| **Bottleneck Service** | **Frontend**; utilization is calculated from model demand and load | Not inferred from the measurement CSV |
| **Saturation Limit $\lambda_{\text{sat}}$** | **52.97 req/s** (model estimate) | Not measured |
| **Test Tiers** | Multi-tier analytical spectrum | **4 Tiers**: $\lambda \in \{2, 5, 8, 10\}\text{ req/s}$ |
| **Multi-Tier WMAPE** | — | **97.95%** |
| **Multi-Tier $R^2$** | — | **-1.6803** |

> **Interpretation:** The checked-in multi-tier run achieved 1.636-4.823 req/s against configured targets of 2-10 req/s, and its measured mean response times differ substantially from canonical model predictions. The available evidence does not establish a specific cause for the gap; the model and run should not be presented as a <5% validation.

> **Deliverable provenance:** `SPEFinal.docx`, `SPEFinal_final.pdf`, `EXPLANATION.docx`, `EXPLANATION.pdf`, and `SPE_2025-26_Final_Presentation_Janneh_Silvio.pptx` are local-only, not in GitHub `main`, and not verified by CI.

### Replica-utilization verification

| External rate | Frontend replicas | Frontend per-server utilization | Frontend response time | System response time |
|---:|---:|---:|---:|---:|
| 10 req/s | 3 | 0.0629341045 | 18.8868874 ms | 23.5095245 ms |
| 50 req/s | 3 | 0.314670522 | — | — |
| 100 req/s | 3 | 0.629341045 | 25.5561779 ms | 30.6067500 ms |

These are analytical model outputs using the canonical parameters, not live
measurements. Per-server utilization is \(\rho_i=\lambda_i S_i/c_i\).

---

## 🛠️ Key Technical Implementations

### 1. OpenTelemetry Spanmetrics Bridge
Configured `connectors: spanmetrics` in `deployment/otel-collector-config.yaml` to transform push-based gRPC OTLP spans into Prometheus pull metrics (`calls_total`, `duration_milliseconds`) on port `8889`.

### 2. Shift-Left CI/CD Performance Quality Gate
Located in [`scripts/ci_performance_gate.py`](scripts/ci_performance_gate.py) and executed on every commit via [`.github/workflows/performance-gate.yml`](.github/workflows/performance-gate.yml):
- GATE-01 checks the Frontend demand bound ($S_0 \le 85.0\text{ ms}$).
- GATE-02 checks the saturation throughput bound ($\lambda_{\text{sat}} \ge 11.5\text{ req/s}$).
- GATE-03 checks the visit-weighted response bound ($R_{\text{sys}} \le 250.0\text{ ms}$) at the stored 5 req/s prediction.
- GATE-04 checks the downstream-demand bottleneck condition.
- GATE-05 checks the near-saturation response-time margin.

### 3. Mathematical HPA Autoscaler & Cost Optimizer
Located in [`scripts/model/hpa_policy_optimizer.py`](scripts/model/hpa_policy_optimizer.py):
- Calculates a modeled CPU target and capacity under **POLICY ASSUMPTION - NOT DEPLOYED / NOT MEASURED**, including a 250 ms operational target and a 500 ms limit that is not verified by deployment measurements.
- Produces model-based replica capacity and cost scenarios; these are estimates, not a measured HPA rollout.

---

## 🚀 How to Run

### Prerequisites
- Python 3.10+
- Docker & Docker Compose (optional for live testing)

```bash
# Clone the repository
git clone https://github.com/Silvio777-hub/Analytical-QN-LQN-Model-of-a-Microservice-Application.git
cd "Analytical-QN-LQN-Model-of-a-Microservice-Application"

# Install Python dependencies
pip install -r requirements.txt
```

The Compose stack requires `GF_SECURITY_ADMIN_PASSWORD` in the environment. Do not commit credentials. In PowerShell, set it for the current shell before starting the stack:
```powershell
$env:GF_SECURITY_ADMIN_PASSWORD = "<choose-a-local-password>"
docker compose -f deployment/docker-compose.yaml up -d
```

### 1. Run the Full Test Suite
```bash
python -m pytest tests/ -v
```

### 2. Execute the CI Performance Quality Gate
```bash
python scripts/ci_performance_gate.py
```

### 3. Run the Queueing Network Model Solver
```bash
python scripts/model/queueing_network.py
```

### 4. Run the HPA Policy Optimizer & Cost Curve Generator
```bash
python scripts/model/hpa_policy_optimizer.py
```

### 5. Run Live Multi-Tier Empirical Load Test (against Docker)
```bash
python scripts/data_collection/run_multitier_load_test.py
```

To regenerate the figure from the checked-in measurements without running a
new Docker load test:
```bash
python scripts/validation/generate_multitier_figure.py
```

### 6. Launch the Interactive FastAPI REST API Server
```bash
python -m uvicorn api.app:app --host 127.0.0.1 --port 8000
# Open http://localhost:8000 or query the /solve endpoint
```

---

## 📁 Repository Structure

```
.
├── .github/workflows/
│   └── performance-gate.yml      # Automated GitHub Actions CI Performance Gate
├── api/
│   └── app.py                     # FastAPI REST API for interactive MVA solving
├── data/
│   ├── raw/                       # Raw telemetry traces and Prometheus metrics
│   └── processed/                 # Service demands, routing matrix, empirical CSVs
├── deployment/
│   ├── docker-compose.yaml        # Online Boutique services + monitoring
│   └── otel-collector-config.yaml # OTel Collector with spanmetrics bridge
├── docs/
│   ├── FINAL_REPORT.md            # Comprehensive Academic Markdown Report
│   └── model_description.md       # Detailed Mathematical QN/LQN Formulation
├── results/
│   ├── figures/                   # Generated model and measurement figures
│   ├── model_predictions.json     # Canonical MVA output at the nominal 5 req/s gate load
│   ├── ci_performance_gate_report.json
│   └── ci_performance_gate_summary.md
├── scripts/
│   ├── ci_performance_gate.py     # Automated CI/CD performance quality gate
│   ├── recompute_multitier_predictions.py # Regenerate tier predictions and validation metrics
│   ├── validate_report.py         # Verify report metrics against model data
│   ├── update_final_report.py     # Refresh canonical DOCX values and figures
│   ├── data_collection/           # Trace parsers, metrics collectors, multi-tier tests
│   ├── model/                     # MVA solver, QN parameters, HPA optimizer, USL
│   └── validation/                # Figure generators and validation helpers
├── tests/
│   ├── test_api.py                # FastAPI test cases
│   ├── test_pipeline.py           # End-to-end data processing pipeline tests
│   └── test_solver.py             # Queueing network mathematical solver tests
├── CITATION.cff                   # Citation Metadata (CFF 1.2.0)
├── LICENSE                        # Apache 2.0 Open Source License
└── requirements.txt               # Reproducible Python dependencies
```

---

## 📄 License & Attribution

This project is submitted for the **Software Performance Engineering** course at the **University of Florence**.  
Microservice benchmark based on the [Google Cloud Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo).
