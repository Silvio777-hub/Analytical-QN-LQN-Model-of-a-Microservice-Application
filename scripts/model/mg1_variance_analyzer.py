"""
mg1_variance_analyzer.py
========================
Pollaczek-Khinchine (M/G/1) Non-Exponential Variance & Tail Latency Analyzer
for the Google Online Boutique Queueing Network.

Theory:
  In distributed microservices, service time distributions are rarely exponential (C_v = 1).
  Empirical traces show high variance (C_v = sigma / mu >> 1) due to GC pauses, IO waits,
  and payload size divergence.

  The Pollaczek-Khinchine (P-K) formula calculates queueing waiting time as:
      W_q = [ rho * S / (1 - rho) ] * [ (1 + C_v^2) / 2 ]
  Where:
      rho = lambda * V_i * S_i / c_i
      C_v = sigma_i / S_i (Coefficient of Variation)
      Variance Penalty Factor = (1 + C_v^2) / 2

  Tail latencies (p90, p95, p99) are derived analytically using Kingman's
  heavy-traffic asymptotic approximation and Gamma/lognormal tail models.

Outputs:
  - data/processed/mg1_variance_metrics.json
  - results/figures/figure8_mg1_tail_latency_analysis.png
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')
import os
import json
import math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts", "model"))
from analytics import load_model_parameters

MODEL = load_model_parameters()
SERVICE_NAMES = MODEL["service_names"]
CANONICAL_DEMANDS = MODEL["service_times"].tolist()
NUM_SERVERS = MODEL["num_servers"]
VISIT_RATIOS = np.linalg.solve(
    np.eye(len(SERVICE_NAMES)) - MODEL["routing_matrix"].T,
    np.eye(len(SERVICE_NAMES))[0],
).tolist()


def load_empirical_variances():
    """Load per-service variance data from the processed trace measurements."""
    demands_path = os.path.join(PROJECT_ROOT, "data", "processed", "service_demands.json")
    with open(demands_path, "r", encoding="utf-8") as file:
        raw = json.load(file)

    variances = {}
    for idx, name in enumerate(SERVICE_NAMES):
        key = next((candidate for candidate in raw if candidate.lower() == name.lower()), None)
        if key is None:
            raise ValueError(f"Missing measured variance data for {name} in {demands_path}")
        values = raw[key]
        mean_s = float(values["mean_service_time"])
        std_s = float(values["std_service_time"])
        if not math.isfinite(mean_s) or mean_s <= 0 or not math.isfinite(std_s) or std_s < 0:
            raise ValueError(f"Invalid measured mean or standard deviation for {name}")

        cv = std_s / mean_s
        canonical_s = CANONICAL_DEMANDS[idx]
        variances[name] = {
            "mean_sec": canonical_s,
            "std_sec": canonical_s * cv,
            "cv": cv,
            "p95_sec": float(values["p95_service_time"]),
            "p99_sec": float(values["p99_service_time"]),
        }

    return variances


def solve_mg1_network(
    lam: float, variances: dict, num_servers: list[int] | None = None
):
    """
    Uses a per-server M/G/1 approximation with evenly balanced arrivals.

    Pollaczek-Khinchine is exact for M/G/1. For centres with multiple servers,
    treating each server as an independent M/G/1 queue is an approximation,
    not an exact M/G/c solution.
    """
    if not math.isfinite(lam) or lam <= 0:
        raise ValueError("arrival rate must be finite and positive")
    server_counts = NUM_SERVERS if num_servers is None else num_servers
    if len(server_counts) != len(SERVICE_NAMES) or any(
        not isinstance(count, int) or count < 1 for count in server_counts
    ):
        raise ValueError("num_servers must contain one positive integer per service")

    results = []
    total_mm1_ms = 0.0
    total_mg1_ms = 0.0

    for i, name in enumerate(SERVICE_NAMES):
        s_i = CANONICAL_DEMANDS[i]
        v_i = VISIT_RATIOS[i]
        cv_i = variances[name]["cv"]

        lambda_i = lam * v_i
        c_i = server_counts[i]
        rho_i = lambda_i * s_i / c_i
        if rho_i >= 1.0:
            raise ValueError(
                f"Per-server M/G/1 approximation is saturated at {name}: "
                f"rho = {rho_i:.4f} >= 1.0"
            )

        # Penalty factor: (1 + Cv^2) / 2
        var_factor = (1.0 + cv_i ** 2) / 2.0

        # M/M/1 waiting time for one evenly loaded server.
        wq_mm1 = (rho_i * s_i) / (1.0 - rho_i)
        # M/G/1 P-K waiting time for one evenly loaded server.
        wq_mg1 = wq_mm1 * var_factor

        r_mm1 = s_i + wq_mm1
        r_mg1 = s_i + wq_mg1

        # Tail latency calculation using Kingman approximation
        # P(Wq > t) ~ rho * exp(-2*(1-rho)*t / (S * (1+Cv^2)))
        theta = (2.0 * max(0.001, 1.0 - rho_i)) / (s_i * (1.0 + cv_i ** 2)) if s_i > 0 else 1.0

        # Percentiles of response time: S_p + Wq_p
        def calc_tail_p(p_val):
            # If rho is small, tail is dominated by service time
            if rho_i > (1.0 - p_val):
                wq_p = (1.0 / max(1e-5, theta)) * math.log(max(1e-9, rho_i / (1.0 - p_val)))
            else:
                wq_p = 0.0
            # Service time percentile (log-normal approximation with given C_v)
            sigma_ln = math.sqrt(math.log(1.0 + cv_i ** 2))
            mu_ln = math.log(s_i) - 0.5 * sigma_ln ** 2
            z_p = {0.50: 0.0, 0.90: 1.282, 0.95: 1.645, 0.99: 2.326}[p_val]
            s_p = math.exp(mu_ln + z_p * sigma_ln)
            return (s_p + max(0.0, wq_p)) * 1000.0

        p50_ms = calc_tail_p(0.50)
        p90_ms = calc_tail_p(0.90)
        p95_ms = calc_tail_p(0.95)
        p99_ms = calc_tail_p(0.99)

        res_node = {
            "service": name,
            "num_servers": c_i,
            "demand_ms": round(s_i * 1000.0, 2),
            "visit_ratio": round(v_i, 3),
            "cv": round(cv_i, 3),
            "pk_variance_penalty": round(var_factor, 2),
            "utilization": round(rho_i, 4),
            "r_mm1_ms": round(r_mm1 * 1000.0, 2),
            "r_mg1_ms": round(r_mg1 * 1000.0, 2),
            "p50_ms": round(p50_ms, 2),
            "p90_ms": round(p90_ms, 2),
            "p95_ms": round(p95_ms, 2),
            "p99_ms": round(p99_ms, 2)
        }
        results.append(res_node)

        total_mm1_ms += v_i * r_mm1 * 1000.0
        total_mg1_ms += v_i * r_mg1 * 1000.0

    return {
        "arrival_rate_rps": lam,
        "system_rt_mm1_ms": round(total_mm1_ms, 2),
        "system_rt_mg1_ms": round(total_mg1_ms, 2),
        "mg1_vs_mm1_gap_ms": round(total_mg1_ms - total_mm1_ms, 2),
        "nodes": results
    }


def generate_publication_figure(variances: dict, out_path: str):
    """
    Generates a 3-panel publication-grade figure:
      Panel 1: M/M/1 vs M/G/1 Mean Response Time Hockey Stick Curves
      Panel 2: Tail Latency Spectrum (p50, p90, p95, p99) vs Arrival Rate
      Panel 3: Coefficient of Variation (C_v) and P-K Variance Penalty per Service
    """
    fig = plt.figure(figsize=(16, 5.5))
    gs = fig.add_gridspec(1, 3, width_ratios=[1.2, 1.2, 1.1])

    ax1 = fig.add_subplot(gs[0])
    ax2 = fig.add_subplot(gs[1])
    ax3 = fig.add_subplot(gs[2])

    frontend_sat = (
        NUM_SERVERS[0] / (CANONICAL_DEMANDS[0] * VISIT_RATIOS[0])
    )
    lams = np.linspace(0.5, frontend_sat * 0.99, 60)
    rt_mm1 = []
    rt_mg1 = []
    p50_sys = []
    p90_sys = []
    p95_sys = []
    p99_sys = []

    for lam in lams:
        sol = solve_mg1_network(lam, variances)
        rt_mm1.append(sol["system_rt_mm1_ms"])
        rt_mg1.append(sol["system_rt_mg1_ms"])

        # System tail latencies (Frontend dominated)
        fe = sol["nodes"][0]
        p50_sys.append(fe["p50_ms"])
        p90_sys.append(fe["p90_ms"])
        p95_sys.append(fe["p95_ms"])
        p99_sys.append(fe["p99_ms"])

    # ── Panel 1: M/M/1 vs M/G/1 Mean Curves ──
    ax1.plot(lams, rt_mm1, "b--", linewidth=2.2, label=r"M/M/1 Model ($C_v = 1$)")
    ax1.plot(lams, rt_mg1, "r-", linewidth=2.5, label=r"M/G/1 Pollaczek-Khinchine ($C_v > 1$)")
    ax1.axhline(
        y=500.0,
        color="darkred",
        linestyle=":",
        linewidth=1.5,
        label="500 ms policy assumption (not verified)",
    )
    ax1.axvline(
        x=frontend_sat,
        color="gray",
        linestyle="-.",
        linewidth=1.2,
        label=f"Model saturation (not measured): {frontend_sat:.2f} req/s",
    )

    # Annotate variance gap at nominal load (5 req/s)
    idx_5 = int(np.argmin(np.abs(lams - 5.0)))
    gap_5 = rt_mg1[idx_5] - rt_mm1[idx_5]
    ax1.annotate(f"P-K Variance Gap:\n+{gap_5:.1f} ms",
                 xy=(5.0, rt_mg1[idx_5]), xytext=(2.0, rt_mg1[idx_5] + 150),
                 arrowprops=dict(facecolor="red", arrowstyle="->", lw=1.5),
                 fontsize=8.5, fontweight="bold",
                 bbox=dict(boxstyle="round,pad=0.25", fc="lightyellow", ec="red", alpha=0.9))

    ax1.set_title("Per-Server M/G/1 Approximation", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Arrival Rate λ (req/s)", fontsize=10, fontweight="bold")
    ax1.set_ylabel("System Response Time (ms)", fontsize=10, fontweight="bold")
    ax1.set_ylim(0, 1000)
    ax1.set_xlim(0.5, frontend_sat * 1.02)
    ax1.grid(True, linestyle="--", alpha=0.3)
    ax1.legend(loc="upper left", fontsize=8.5, frameon=True)

    # ── Panel 2: Tail Latency Spectrum ──
    ax2.plot(lams, p50_sys, "g-", linewidth=1.8, label=r"$p_{50}$ (Median)")
    ax2.plot(lams, p90_sys, "orange", linestyle="-", linewidth=2.0, label=r"$p_{90}$ Tail")
    ax2.plot(lams, p95_sys, "red", linestyle="-", linewidth=2.2, label=r"$p_{95}$ Tail Estimate")
    ax2.plot(lams, p99_sys, "purple", linestyle="--", linewidth=2.2, label=r"$p_{99}$ Worst-Case")
    ax2.axhline(
        y=500.0,
        color="darkred",
        linestyle=":",
        linewidth=1.5,
        label="500 ms policy assumption (not verified)",
    )

    ax2.fill_between(lams, p50_sys, p95_sys, alpha=0.15, color="orange", label="p50-p95 Tail Spread")

    ax2.set_title("M/G/1 Tail Latency Spectrum ($p_{50}$–$p_{99}$)", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Arrival Rate λ (req/s)", fontsize=10, fontweight="bold")
    ax2.set_ylabel("Latency (ms)", fontsize=10, fontweight="bold")
    ax2.set_ylim(0, 1800)
    ax2.set_xlim(0.5, frontend_sat * 1.02)
    ax2.grid(True, linestyle="--", alpha=0.3)
    ax2.legend(loc="upper left", fontsize=8.5, frameon=True)

    # ── Panel 3: Variance Penalty per Service ──
    names_short = [
        "Frontend", "Catalog", "Currency", "Cart",
        "Recom", "Ad", "Checkout", "Shipping",
        "Payment", "Email", "Redis"
    ]
    cv_vals = [variances[name]["cv"] for name in SERVICE_NAMES]
    pk_penalties = [(1.0 + c**2)/2.0 for c in cv_vals]

    y_pos = np.arange(len(names_short))
    bars = ax3.barh(y_pos, pk_penalties, color="teal", alpha=0.8, edgecolor="black")
    ax3.axvline(x=1.0, color="black", linestyle="--", linewidth=1.2, label=r"M/M/1 Baseline ($C_v=1$)")

    # Annotate values
    for i, (bar, cv) in enumerate(zip(bars, cv_vals)):
        ax3.text(bar.get_width() + 0.5, bar.get_y() + bar.get_height()/2,
                 f"{bar.get_width():.1f}x ($C_v$={cv:.1f})",
                 va="center", fontsize=7.5, fontweight="bold")

    ax3.set_yticks(y_pos)
    ax3.set_yticklabels(names_short, fontsize=8.5)
    ax3.invert_yaxis()
    ax3.set_title("P-K Variance Penalty Factor", fontsize=11, fontweight="bold")
    ax3.set_xlabel("Queueing Delay Multiplier: (1 + C_v²) / 2", fontsize=9.5, fontweight="bold")
    ax3.set_xlim(0, 35)
    ax3.grid(True, linestyle="--", alpha=0.3)
    ax3.legend(loc="lower right", fontsize=8.0, frameon=True)

    plt.tight_layout()
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved M/G/1 publication figure to: {out_path}")


def main():
    print("=" * 70)
    print("POLLACZEK-KHINCHINE PER-SERVER M/G/1 APPROXIMATION")
    print("Multi-server centres use balanced-arrival approximation, not exact M/G/c.")
    print("=" * 70)

    variances = load_empirical_variances()

    print("\n--- EMPIRICAL COEFFICIENT OF VARIATION & P-K PENALTY ---")
    print(f"{'Service':<24} | {'Demand (ms)':<12} | {'C_v (σ/μ)':<10} | {'P-K Factor':<12} | {'Tail Impact'}")
    print("-" * 75)
    for name in SERVICE_NAMES:
        v = variances[name]
        pk = (1.0 + v["cv"]**2) / 2.0
        impact = "EXTREME" if pk > 10 else ("HIGH" if pk > 4 else "MODERATE")
        print(f"{name:<24} | {v['mean_sec']*1000:<12.2f} | {v['cv']:<10.2f} | {pk:<11.2f}x | {impact}")
    print("-" * 75)

    # Solve at nominal load (5 req/s) and high load (10 req/s)
    sol_5 = solve_mg1_network(5.0, variances)
    sol_10 = solve_mg1_network(10.0, variances)

    print(f"\n--- NOMINAL LOAD COMPARISON (λ = 5.0 req/s) ---")
    print(f"  M/M/1 Response Time (Exponential) : {sol_5['system_rt_mm1_ms']:.2f} ms")
    print(f"  M/G/1 Response Time (P-K Adjusted): {sol_5['system_rt_mg1_ms']:.2f} ms")
    print(f"  P-K Variance Inflation Gap        : +{sol_5['mg1_vs_mm1_gap_ms']:.2f} ms")
    print(f"  Frontend p95 Tail Latency         : {sol_5['nodes'][0]['p95_ms']:.2f} ms")
    print(f"  Frontend p99 Tail Latency         : {sol_5['nodes'][0]['p99_ms']:.2f} ms")

    print(f"\n--- HIGH LOAD COMPARISON (λ = 10.0 req/s) ---")
    print(f"  M/M/1 Response Time (Exponential) : {sol_10['system_rt_mm1_ms']:.2f} ms")
    print(f"  M/G/1 Response Time (P-K Adjusted): {sol_10['system_rt_mg1_ms']:.2f} ms")
    print(f"  Frontend p95 Tail Latency         : {sol_10['nodes'][0]['p95_ms']:.2f} ms")

    # Export JSON
    out_json = os.path.join(PROJECT_ROOT, "data", "processed", "mg1_variance_metrics.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({
            "service_variances": variances,
            "utilization_method": (
                "Per-server M/G/1 approximation with evenly balanced arrivals; "
                "M/G/c is not solved exactly."
            ),
            "nominal_solution_lambda_5": sol_5,
            "high_load_solution_lambda_10": sol_10
        }, f, indent=2)
    print(f"\nSaved M/G/1 metrics to: {out_json}")

    # Generate Figure
    out_fig = os.path.join(PROJECT_ROOT, "results", "figures", "figure8_mg1_tail_latency_analysis.png")
    generate_publication_figure(variances, out_fig)

    print("\n[SUCCESS] M/G/1 Pollaczek-Khinchine variance analysis completed cleanly!")


if __name__ == "__main__":
    main()
