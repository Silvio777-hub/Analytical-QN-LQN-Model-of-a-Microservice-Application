# Analytical Queueing Network Model: Validation Report

## Executive summary

This report documents the 11-centre open queueing network model of the Google
Online Boutique benchmark. The canonical inputs are maintained in
[`scripts/model/queueing_network_parameters.json`](../scripts/model/queueing_network_parameters.json)
and solved with the repository's MVA implementation. These results are
analytical estimates; they are not a claim that the checked-in Docker
multi-tier measurements validate the model closely.

At an external arrival rate of 10 requests/second, the model's visit-weighted
system response-time metric is **27.90 ms (c=1) / 23.51 ms (c=3, current
Frontend replicas=3)**. The Frontend centre alone has a modeled response time
of **23.27 ms (c=1) / 18.89 ms (c=3)** at that load. Its exclusive
service-time input is 18.88 ms, giving a **modeled single-Frontend saturation
estimate** of **52.97 req/s**; this is not a measurement.

The separate live multi-tier dataset reports observed mean response times of
354.16, 996.78, 856.99 and 2,887.90 ms at target rates of 2, 5, 8 and
10 req/s. Model predictions for those target rates are 24.21, 25.45, 26.85
and 27.90 ms (single Frontend replica). Across these four paired observations, WMAPE is **97.95%**,
MAPE is **96.63%**, MAE is **1,247.855 ms**, RMSE is **1,574.887 ms**, and
R² is **-1.6803** (computed comparison values—not measured accuracy; R² is negative because the model predictions of 24.21–27.90 ms have a larger squared residual against the observed 354.16–2,887.90 ms latencies than a constant-mean baseline). Note that `results/model_predictions.json` stores the canonical `Frontend c=3` scenario (`23.51 ms` at 10 req/s). The dataset's measured throughput is also lower than its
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

The canonical-parameter replica checks produce the following per-server
Frontend utilizations and response-time estimates:

| External rate | Frontend replicas | Frontend utilization | Frontend response time | System response time |
|---:|---:|---:|---:|---:|
| 10 req/s | 3 | 0.0629341045 | 18.8868874 ms | 23.5095245 ms |
| 50 req/s | 3 | 0.314670522 | — | — |
| 100 req/s | 3 | 0.629341045 | 25.5561779 ms | 30.6067500 ms |

These are analytical outputs, not live measurements. Per-server utilization
is \(\rho_i=\lambda_i S_i/c_i\); for \(c_i=1\), this reduces to
\(\rho_i=\lambda_i S_i\).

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
analysis uses coefficients \(\sigma=0.0248\) and \(\kappa=0.0031\), labeled
**ILLUSTRATIVE FIT - NOT MEASURED**; these inputs are not a
fitted forecast from the multi-tier run.

| Frontend replicas | USL capacity extrapolation (req/s; not measured) | USL efficiency |
|---:|---:|---:|
| 1 | 52.97 | 100.0% |
| 2 | 102.75 | 97.0% |
| 3 | 148.75 | 93.6% |
| 4 | 190.59 | 90.0% |
| 5 | 228.06 | 86.1% |
| 6 | 261.13 | 82.2% |

The separate HPA policy calculator uses a **250 ms operational target** and a
**500 ms hard-limit policy assumption (not verified)**. Its **90.6% CPU
target**, capacity outputs, and **$130.34/month** cost are labeled **POLICY
ASSUMPTION - NOT DEPLOYED / NOT MEASURED**. The cost uses illustrative pricing
assumptions, not a provider quote. Neither the HPA nor USL capacity results
are measurements or guarantees. The USL and HPA analyses are distinct and
should not be conflated.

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
- `SPEFinal.docx`, `SPEFinal_final.pdf`, `EXPLANATION.docx`, `EXPLANATION.pdf`,
  and `SPE_2025-26_Final_Presentation_Janneh_Silvio.pptx` are local-only, not
  in GitHub `main`, and not verified by CI.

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
