# Analytical Queueing Network Model: Validation Report

## Executive summary

This report documents the 11-centre open queueing network model of the Google
Online Boutique benchmark. The canonical inputs are maintained in
[`scripts/model/queueing_network_parameters.json`](../scripts/model/queueing_network_parameters.json)
and solved with the repository's MVA implementation. These results are
analytical estimates; they are not a claim that the checked-in Docker
multi-tier measurements validate the model closely.

At an external arrival rate of 10 requests/second, the model's visit-weighted
system response-time metric is **27.90 ms**. The Frontend centre alone has a
modeled response time of **23.27 ms** at that load. Its exclusive service-time
input is 18.88 ms, giving the single-Frontend saturation estimate of
**52.97 req/s**.

The separate live multi-tier dataset reports observed mean response times of
354.16, 996.78, 856.99 and 2,887.90 ms at target rates of 2, 5, 8 and
10 req/s. Model predictions for those target rates are 24.21, 25.45, 26.85
and 27.90 ms. Across these four paired observations, WMAPE is **97.95%**,
MAPE is **96.63%**, MAE is **1,247.855 ms**, RMSE is **1,574.887 ms**, and
R² is **-1.6803**. The dataset's measured throughput is also lower than its
configured target at every tier. These results indicate substantial
model-to-run divergence; the available evidence does not establish a specific
cause.

## Model and assumptions

The model has 11 service centres, an open transient routing matrix, and
single-server queues by default. Service-time and routing inputs are loaded
from the canonical parameter JSON. Redis uses a configured 2 ms service-time
baseline; it is not identified as a trace-measured value. For each centre,
the model computes its visit ratio and response time; the reported system
metric is the visit-weighted sum of centre response times.

For centre \(i\), with external arrival rate \(\lambda_0\), visit ratio \(V_i\),
service time \(S_i\), and server count \(c_i\):

\[
\lambda_i = \lambda_0 V_i,\qquad
\rho_i = \frac{\lambda_i S_i}{c_i}
\]

For a single-server M/M/1 centre:

\[
R_i = \frac{S_i}{1-\rho_i},\qquad
R_{\mathrm{sys}} = \sum_i V_i R_i
\]

The system response-time metric is a Jackson-network visit-weighted measure.
It should not be interpreted as client-observed wall-clock latency for
synchronous fan-out without an explicit layered/parallel-call model.

## Multi-tier validation data

| Target rate (req/s) | Measured throughput (req/s) | Observed mean RT (ms) | Predicted weighted RT (ms) | Success rate |
|---:|---:|---:|---:|---:|
| 2 | 1.636 | 354.16 | 24.21 | 81.7% |
| 5 | 4.214 | 996.78 | 25.45 | 84.0% |
| 8 | 4.597 | 856.99 | 26.85 | 74.2% |
| 10 | 4.823 | 2,887.90 | 27.90 | 72.3% |

These are paired outputs from
[`data/processed/multitier_empirical_measurements.csv`](../data/processed/multitier_empirical_measurements.csv)
and
[`results/multitier_validation_metrics.json`](../results/multitier_validation_metrics.json).
Do not substitute measurements from `empirical_measurements.csv`: that file
is a different dataset/run.

## Capacity and scaling analyses

The single-replica saturation estimate is based on the largest visit-weighted
service demand, not on a measured throughput boundary. The independent USL
analysis uses coefficients \(\sigma=0.0248\) and \(\kappa=0.0031\). These
inputs are illustrative parameters in the current analysis, not a fitted
forecast from the multi-tier run.

| Frontend replicas | USL saturation capacity (req/s) | USL efficiency |
|---:|---:|---:|
| 1 | 52.97 | 100.0% |
| 2 | 102.75 | 97.0% |
| 3 | 148.75 | 93.6% |
| 4 | 190.59 | 90.0% |
| 5 | 228.06 | 86.1% |
| 6 | 261.13 | 82.2% |

The separate HPA policy calculator uses a **250 ms operational target** and a
**500 ms hard limit**. Its checked-in output recommends a **90.6% CPU target**,
a modeled scale-up trigger of **47.99 req/s per pod**, and a modeled
500 ms-boundary rate of **50.97 req/s per pod**. Its three-replica scenario
estimates **152.90 req/s** at that boundary and **$130.34/month** under the
pricing assumptions in the output JSON. These are analytical estimates, not
validated Kubernetes behavior or cold-start guarantees. The USL and HPA
capacity estimates are distinct analyses and should not be conflated.

## Data provenance and limitations

- Ten service-time inputs originate from the project's trace-derived parameter
  data; Redis uses a 2 ms configured/default baseline.
- The multi-tier observations and the separate service-level empirical
  measurements are different datasets and must be labeled separately.
- The observed multi-tier success rates and throughput shortfalls make those
  measurements unsuitable as evidence of a stable 2-10 req/s workload.
- No historical Docker image IDs or repository digests were available from
  the original audit. The empty evidence is recorded as unavailable rather
  than reconstructed from mutable image tags.
- USL, HPA, and single-server queueing results depend on their stated model
  assumptions and do not establish production performance.

## Reproducibility

From the repository root:

```powershell
python scripts/recompute_multitier_predictions.py
python scripts/model/usl_analyzer.py
python scripts/model/hpa_policy_optimizer.py
python scripts/validation/generate_publication_figures.py
python scripts/validation/generate_report_figures.py
python scripts/ci_performance_gate.py
python -m pytest tests/ -q
```

The model, measurements, and metric outputs are committed with the project so
that these analyses can be regenerated without external data archives.

Older supplemental figures with `_10` in their filenames are retained for
historical comparison and are not the current 5 req/s report outputs.
