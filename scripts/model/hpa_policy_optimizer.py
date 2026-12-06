"""Estimate a Frontend HPA threshold and replica cost-capacity scenarios.

The policy uses the selected response-time targets and an explicit 2% utilization
margin. It is an analytical estimate, not a deployed or cold-start-tested HPA.

Outputs:
  - data/processed/hpa_scaling_policy.json
  - results/figures/hpa_cost_optimization.png
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')
import os
import json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts", "model"))
from analytics import load_model_parameters

MODEL = load_model_parameters()
S_0_SEC = float(MODEL["service_times"][0])
LAMBDA_SAT_SINGLE = 1.0 / S_0_SEC
SLA_RT_MS = 500.0
SLA_TARGET_MS = 250.0

# Illustrative cloud pricing assumptions; these are not a provider quote.
COST_PER_VCPU_HR = 0.0445
COST_PER_GB_HR = 0.0059
HOURS_PER_MONTH = 730.0
POD_VCPU_REQ = 0.5
POD_MEM_GB_REQ = 0.512
CLUSTER_OVERHEAD_MONTHLY = 75.00  # Control plane + Jaeger + Prometheus + cAdvisor


def derive_hpa_policy():
    """Derive Frontend-centre utilization limits from the selected RT targets."""
    # M/M/1 response-time thresholds; the margin is a policy choice, not a
    # modeled pod-startup or burst-absorption guarantee.
    max_rho_target = 1.0 - (S_0_SEC / (SLA_TARGET_MS / 1000.0))
    # The 500 ms threshold is an unverified policy assumption.
    max_rho_hard = 1.0 - (S_0_SEC / (SLA_RT_MS / 1000.0))

    u_hpa_recommended = round(max_rho_target * 0.98, 3)

    return {
        "status": "POLICY ASSUMPTION - NOT DEPLOYED / NOT MEASURED",
        "sla_status": "POLICY ASSUMPTION - NOT VERIFIED",
        "sla_target_ms": SLA_TARGET_MS,
        "sla_hard_limit_ms": SLA_RT_MS,
        "max_utilization_target_rho": round(max_rho_target, 4),
        "max_utilization_hard_rho": round(max_rho_hard, 4),
        "recommended_hpa_cpu_percent": round(u_hpa_recommended * 100, 1),
        "scale_up_trigger_rps_per_pod": round(u_hpa_recommended * LAMBDA_SAT_SINGLE, 2),
        "saturation_cliff_rps_per_pod": round(max_rho_hard * LAMBDA_SAT_SINGLE, 2)
    }


def compute_multi_replica_metrics(max_replicas=5):
    """
    Computes capacity, SLA bounds, and monthly infrastructure cost for c replicas.
    """
    per_pod_monthly_cost = (POD_VCPU_REQ * COST_PER_VCPU_HR + POD_MEM_GB_REQ * COST_PER_GB_HR) * HOURS_PER_MONTH

    replica_configs = []
    for c in range(1, max_replicas + 1):
        # Saturation capacity
        cap_sat = c * LAMBDA_SAT_SINGLE
        # Safe SLA capacity (R <= SLA_RT_MS)
        cap_sla = c * (1.0 - (S_0_SEC / (SLA_RT_MS / 1000.0))) * LAMBDA_SAT_SINGLE
        # Recommended operational capacity (R <= SLA_TARGET_MS)
        cap_safe = c * (1.0 - (S_0_SEC / (SLA_TARGET_MS / 1000.0))) * LAMBDA_SAT_SINGLE

        monthly_cost = CLUSTER_OVERHEAD_MONTHLY + (c * per_pod_monthly_cost)
        cost_per_rps_capacity = monthly_cost / cap_sla

        replica_configs.append({
            "replicas": c,
            "saturation_capacity_rps": round(cap_sat, 2),
            "sla_capacity_rps": round(cap_sla, 2),
            "operational_capacity_rps": round(cap_safe, 2),
            "sla_capacity_500ms_rps": round(cap_sla, 2),
            "monthly_cost_usd": round(monthly_cost, 2),
            "cost_per_rps_capacity_usd": round(cost_per_rps_capacity, 2)
        })

    return replica_configs, per_pod_monthly_cost


def generate_optimization_figure(replica_configs, hpa_policy, out_path):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.5))

    # Subplot 1: Response Time vs CPU Utilization Curve & HPA Trigger
    rhos = np.linspace(0.05, 0.95, 100)
    rt_ms = (S_0_SEC / (1.0 - rhos)) * 1000.0

    ax1.plot(rhos * 100, rt_ms, "b-", linewidth=2.5, label="M/M/1 Frontend Response Time")
    ax1.axhline(
        y=SLA_RT_MS,
        color="r",
        linestyle="--",
        linewidth=1.8,
        label=f"Hard-limit policy assumption (not verified): {SLA_RT_MS:.0f} ms",
    )
    ax1.axhline(
        y=SLA_TARGET_MS,
        color="g",
        linestyle=":",
        linewidth=1.8,
        label=f"Operational policy assumption: {SLA_TARGET_MS:.0f} ms",
    )
    ax1.axvline(x=hpa_policy["recommended_hpa_cpu_percent"], color="purple", linestyle="-.", linewidth=2,
                label=f"Policy target, not deployed ({hpa_policy['recommended_hpa_cpu_percent']:.1f}% CPU)")

    ax1.scatter([hpa_policy["recommended_hpa_cpu_percent"]],
                [(S_0_SEC / (1.0 - hpa_policy["recommended_hpa_cpu_percent"]/100.0)) * 1000.0],
                color="purple", s=90, zorder=5)

    ax1.fill_between(rhos * 100, 0, rt_ms, where=(rhos * 100 <= hpa_policy["recommended_hpa_cpu_percent"]),
                     alpha=0.12, color="green", label="Safe Operational Zone")
    ax1.fill_between(rhos * 100, 0, rt_ms, where=(rhos * 100 > hpa_policy["recommended_hpa_cpu_percent"]),
                     alpha=0.12, color="red", label="Queueing Explosion Risk")

    ax1.set_xlim(10, 95)
    ax1.set_ylim(50, 800)
    ax1.set_title("Illustrative HPA Policy (Not Deployed)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Frontend Pod CPU Utilization (%)", fontsize=10, fontweight="bold")
    ax1.set_ylabel("Response Time (ms)", fontsize=10, fontweight="bold")
    ax1.grid(True, linestyle="--", alpha=0.3)
    ax1.legend(loc="upper left", fontsize=8.5, frameon=True)

    # Subplot 2: Multi-Replica Capacity vs Monthly Infrastructure Cost
    reps = [r["replicas"] for r in replica_configs]
    sla_caps = [r["sla_capacity_500ms_rps"] for r in replica_configs]
    costs = [r["monthly_cost_usd"] for r in replica_configs]

    color = "tab:blue"
    ax2.set_xlabel("Frontend Replica Count (Pods)", fontsize=10, fontweight="bold")
    ax2.set_ylabel("Modeled capacity at 500 ms policy limit (not verified)", color=color, fontsize=10, fontweight="bold")
    bar = ax2.bar(np.array(reps) - 0.15, sla_caps, width=0.3, color=color, alpha=0.85, label="Modeled capacity (not measured)")
    ax2.tick_params(axis="y", labelcolor=color)

    ax2_twin = ax2.twinx()
    color2 = "tab:red"
    ax2_twin.set_ylabel("Monthly Infrastructure Cost ($USD)", color=color2, fontsize=10, fontweight="bold")
    line = ax2_twin.plot(reps, costs, color=color2, marker="o", linewidth=2.5, markersize=7, label="Illustrative cost (not measured)")
    ax2_twin.tick_params(axis="y", labelcolor=color2)

    # Show the selected three-replica scenario without claiming it is optimal.
    ax2.annotate(f"Illustrative c=3 policy scenario\n({sla_caps[2]:.1f} req/s, ${costs[2]:.0f}/mo; not measured)", xy=(3 - 0.15, sla_caps[2]),
                 xytext=(2.2, sla_caps[2] + 6),
                 arrowprops=dict(facecolor="black", shrink=0.08, width=1, headwidth=6),
                 fontsize=8.5, fontweight="bold")

    ax2.set_title("Modeled Capacity and Illustrative Cost (Not Measured)", fontsize=11, fontweight="bold")
    ax2.set_xticks(reps)
    ax2.grid(True, linestyle="--", alpha=0.3)

    plt.tight_layout()
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved HPA cost optimization figure to: {out_path}")


def main():
    print("=" * 65)
    print("MATHEMATICAL HPA AUTOSCALING POLICY & COST OPTIMIZER")
    print("=" * 65)

    hpa_policy = derive_hpa_policy()
    print("\n--- HPA POLICY ASSUMPTION - NOT DEPLOYED / NOT MEASURED ---")
    print(f"  Operational policy target (not verified): {hpa_policy['sla_target_ms']} ms")
    print(f"  Hard-limit policy assumption (not verified): {hpa_policy['sla_hard_limit_ms']} ms")
    print(f"  Modeled HPA target (not deployed): {hpa_policy['recommended_hpa_cpu_percent']:.1f}%")
    print(f"  Per-Pod Autoscaling Trigger Arrival Rate:        {hpa_policy['scale_up_trigger_rps_per_pod']:.2f} req/s")
    print(f"  Per-Pod Hard Saturation Boundary:                {hpa_policy['saturation_cliff_rps_per_pod']:.2f} req/s")

    replica_configs, per_pod_cost = compute_multi_replica_metrics(max_replicas=5)
    print(f"\n--- POLICY ASSUMPTION - NOT DEPLOYED / NOT MEASURED (Per Pod: ${per_pod_cost:.2f}/mo) ---")
    print(f"{'Replicas':<9} | {'SLA Cap (req/s)':<17} | {'Sat Cap (req/s)':<17} | {'Cost ($/mo)':<13} | {'Efficiency ($/rps)'}")
    print("-" * 75)
    for r in replica_configs:
        print(f"{r['replicas']:<9} | {r['sla_capacity_500ms_rps']:<17.2f} | {r['saturation_capacity_rps']:<17.2f} | ${r['monthly_cost_usd']:<12.2f} | ${r['cost_per_rps_capacity_usd']:<10.2f}")
    print("-" * 75)

    # Save policy JSON
    out_json = os.path.join(PROJECT_ROOT, "data", "processed", "hpa_scaling_policy.json")
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({
            "hpa_policy": hpa_policy,
            "replica_capacity_tradeoffs": replica_configs,
            "cloud_pricing": {
                "vcpu_hourly_usd": COST_PER_VCPU_HR,
                "ram_gb_hourly_usd": COST_PER_GB_HR,
                "monthly_cluster_overhead_usd": CLUSTER_OVERHEAD_MONTHLY,
                "monthly_per_pod_usd": round(per_pod_cost, 2)
            },
            "cost_status": "POLICY ASSUMPTION - NOT DEPLOYED / NOT MEASURED"
        }, f, indent=2)
    print(f"\nSaved HPA policy JSON to: {out_json}")

    # Generate figure
    out_fig = os.path.join(PROJECT_ROOT, "results", "figures", "hpa_cost_optimization.png")
    generate_optimization_figure(replica_configs, hpa_policy, out_fig)

    print("\n[SUCCESS] HPA autoscaling policy and cost analysis completed cleanly!")


if __name__ == "__main__":
    main()
