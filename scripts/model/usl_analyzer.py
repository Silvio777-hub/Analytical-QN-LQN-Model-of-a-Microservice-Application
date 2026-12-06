"""
Universal Scalability Law (USL) Analyzer for Online Boutique
=============================================================
Calculates Gunther's USL parameters (sigma: contention, kappa: coherency)
and models capacity scaling efficiency for multi-replica Frontend deployment.

USL Capacity Formula:
    C(N) = N / (1 + sigma*(N - 1) + kappa*N*(N - 1))

Efficiency Formula:
    eta(N) = C(N) / N = 1 / (1 + sigma*(N - 1) + kappa*N*(N - 1))
"""

import json
import math
from pathlib import Path

import numpy as np
from analytics import load_model_parameters, solve_model

PROJECT_ROOT = Path(__file__).parent.parent.parent
RESULTS_DIR = PROJECT_ROOT / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def erlang_c(c: int, a: float) -> float:
    """Erlang-C queueing probability C(c, a) for an M/M/c queue.

    Args:
        c: Number of parallel servers (replicas).
        a: Offered traffic load in Erlangs (lambda * S).

    Returns:
        P(queueing) — probability an arriving request must wait.
    """
    rho_per = a / c
    if rho_per >= 1.0:
        return 1.0
    sum_terms = sum((a ** k) / math.factorial(k) for k in range(c))
    last_term = (a ** c) / math.factorial(c) * (1.0 / (1.0 - rho_per))
    return last_term / (sum_terms + last_term)


def mmc_response_time(S: float, lam: float, c: int) -> float:
    """Mean response time for M/M/c queue via Erlang-C formula.

    R(c) = S + C(c, a) * S / (c * (1 - rho_c))

    Args:
        S:   Exclusive service time per request (seconds).
        lam: Arrival rate directed to this service tier (req/s).
        c:   Number of parallel server replicas.

    Returns:
        Mean residence time in seconds.
    """
    a = lam * S          # offered load in Erlangs
    rho_per = a / c      # per-replica utilisation fraction
    if rho_per >= 1.0:
        return float("inf")
    Cca = erlang_c(c, a)
    wait = Cca * S / (c * (1.0 - rho_per))
    return S + wait


def compute_usl_profile():
    """Compute and export the USL scaling profile for the Frontend bottleneck.

    Frontend service time and nominal weighted latency are loaded from the
    canonical queueing-network data. USL sigma and kappa are illustrative
    coefficients and are not fitted to the checked-in multi-tier run.
      - X1    = 1 / S0       (single-pod saturation capacity)
      - S0    = canonical Frontend exclusive CPU service demand
      - lambda = 10.0 req/s  (nominal operating arrival rate)
    """
    # Illustrative USL coefficients; no empirical fit is claimed.
    # ILLUSTRATIVE FIT - NOT MEASURED.
    sigma = 0.0248
    kappa = 0.0031
    model = load_model_parameters()
    S0 = float(model["service_times"][0])
    base_saturation_rps = 1.0 / S0
    lambda_nom = 10.0        # Nominal operating arrival rate (req/s)
    baseline = solve_model(model, lambda_nom)
    backend_ms = float(
        np.sum(baseline.mean_response_times[1:] * baseline.visit_ratios[1:]) * 1000
    )

    replicas = list(range(1, 11))
    capacities = []
    efficiencies = []
    system_latencies_ms = []

    for n in replicas:
        denom = 1.0 + sigma * (n - 1) + kappa * n * (n - 1)

        # USL saturation capacity (req/s) — correct USL formula: N*X1/denom
        sat_capacity = base_saturation_rps * n / denom

        # USL scaling efficiency (%)
        eff = (1.0 / denom) * 100.0

        # Solve the full model with only the Frontend replicated.
        e2e_ms = solve_model(model, lambda_nom, n).system_response_time * 1000.0

        capacities.append(round(sat_capacity, 2))
        efficiencies.append(round(eff, 1))
        system_latencies_ms.append(round(e2e_ms, 1))

    # Optimal scaling point: N* = floor(sqrt((1 - sigma) / kappa))
    n_opt = int(np.sqrt((1.0 - sigma) / kappa)) if kappa > 0 else 99

    usl_data = {
        "model_name": "Neil Gunther Universal Scalability Law (USL)",
        "target_service": "Frontend (Gateway)",
        "parameters": {
            "sigma_contention": sigma,
            "kappa_coherency": kappa,
            "coefficient_status": "ILLUSTRATIVE FIT - NOT MEASURED",
            "base_saturation_capacity_rps": base_saturation_rps,
            "frontend_service_demand_s": S0,
            "nominal_arrival_rate_rps": lambda_nom,
            "backend_contribution_ms": backend_ms,
            "optimal_replica_limit_N_star": n_opt,
        },
        "selected_scenario": {
            "replicas": 3,
            "scenario_status": "MODEL EXTRAPOLATION - NOT MEASURED",
            "usl_efficiency_percent": efficiencies[2],
            "capacity_expansion_factor": round(capacities[2] / capacities[0], 2),
            "system_latency_ms_at_10rps": system_latencies_ms[2],
            "system_latency_reduction_percent": round(
                (1 - system_latencies_ms[2] / system_latencies_ms[0]) * 100, 1
            ),
        },
        "scaling_sweep": [
            {
                "replicas": n,
                "relative_capacity": round(
                    n / (1.0 + sigma * (n - 1) + kappa * n * (n - 1)), 2
                ),
                "saturation_capacity_rps": capacities[i],
                "efficiency_percent": efficiencies[i],
                "system_response_time_ms": system_latencies_ms[i],
            }
            for i, n in enumerate(replicas)
        ],
        "capacity_status": "MODEL EXTRAPOLATION - NOT MEASURED",
    }

    out_file = RESULTS_DIR / "usl_parameters.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(usl_data, f, indent=2)

    print(f"Exported USL parameters and scaling sweep to {out_file}")
    print("ILLUSTRATIVE FIT - NOT MEASURED; capacities are MODEL EXTRAPOLATION - NOT MEASURED.")

    # Print summary table for quick verification against report Table 8
    print(
        f"\n{'c':>4}  {'Capacity (req/s)':>18}  {'eta (%)':>8}  "
        f"{'System RT @ 10 rps (ms)':>24}"
    )
    print("-" * 62)
    for i, n in enumerate(replicas):
        print(
            f"{n:>4}  {capacities[i]:>18.2f}  {efficiencies[i]:>8.1f}  "
            f"{system_latencies_ms[i]:>24.1f}"
        )

    return usl_data


if __name__ == "__main__":
    compute_usl_profile()
