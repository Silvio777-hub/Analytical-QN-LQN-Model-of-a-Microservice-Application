"""Plot the checked-in multi-tier measurements against the canonical QN model."""

import csv
import os
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "scripts" / "model"))
from analytics import load_model_parameters, solve_model, validation_metrics


def main():
    measurements_path = PROJECT_ROOT / "data" / "processed" / "multitier_empirical_measurements.csv"
    with measurements_path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        raise ValueError(f"No measurement rows found in {measurements_path}")

    targets = np.asarray([float(row["target_rps"]) for row in rows])
    observed = np.asarray([float(row["empirical_mean_rt_ms"]) for row in rows])
    predicted = np.asarray([float(row["model_predicted_rt_ms"]) for row in rows])
    p95 = np.asarray([float(row["empirical_p95_rt_ms"]) for row in rows])
    throughput = np.asarray([float(row["empirical_throughput"]) for row in rows])
    success = np.asarray([float(row["success_rate"]) for row in rows])
    metrics = validation_metrics(observed, predicted)

    model = load_model_parameters()
    visits = np.linalg.solve(
        np.eye(len(model["service_names"])) - model["routing_matrix"].T,
        np.eye(len(model["service_names"]))[0],
    )
    saturation = 1.0 / np.max(visits * model["service_times"])
    rates = np.linspace(max(0.1, float(targets.min()) * 0.25), saturation * 0.99, 250)
    model_curve = np.asarray([
        solve_model(model, float(rate)).system_response_time * 1000 for rate in rates
    ])

    fig, (latency_ax, throughput_ax) = plt.subplots(1, 2, figsize=(14, 6))
    fig.suptitle("Checked-In Multi-Tier Measurements and Canonical QN Estimates", fontweight="bold")

    latency_ax.plot(rates, model_curve, color="#2563EB", linewidth=2.2, label="Canonical QN estimate")
    latency_ax.scatter(targets, predicted, marker="^", s=65, color="#2563EB", label="Predicted at target tiers")
    latency_ax.errorbar(
        targets,
        observed,
        yerr=np.vstack([np.zeros_like(observed), np.maximum(p95 - observed, 0)]),
        fmt="o",
        capsize=4,
        color="#B45309",
        label="Observed mean and P95",
    )
    latency_ax.set_yscale("log")
    latency_ax.set_xlabel("Configured target rate (req/s)")
    latency_ax.set_ylabel("Response time (ms, log scale)")
    latency_ax.set_title("Response-Time Comparison")
    latency_ax.grid(True, which="both", alpha=0.25)
    latency_ax.legend()
    latency_ax.text(
        0.03,
        0.97,
        f"WMAPE {metrics['wmape_percent']:.2f}%\n"
        f"MAPE {metrics['mape_percent']:.2f}%\n"
        f"R² {metrics['r2']:.4f}",
        transform=latency_ax.transAxes,
        va="top",
        bbox={"boxstyle": "round", "facecolor": "white", "alpha": 0.9},
    )

    throughput_ax.plot(targets, targets, "--", color="#6B7280", label="Throughput = target")
    throughput_ax.plot(targets, throughput, "s-", color="#B45309", label="Observed throughput")
    for target, actual, rate in zip(targets, throughput, success):
        throughput_ax.annotate(
            f"{actual:.2f} req/s\n{rate:.1%} success",
            (target, actual),
            xytext=(5, 7),
            textcoords="offset points",
            fontsize=8,
        )
    throughput_ax.set_xlabel("Configured target rate (req/s)")
    throughput_ax.set_ylabel("Measured throughput (req/s)")
    throughput_ax.set_title("Achieved Throughput by Target")
    throughput_ax.grid(True, alpha=0.25)
    throughput_ax.legend()

    fig.tight_layout()
    output_path = PROJECT_ROOT / "results" / "figures" / "multitier_empirical_validation.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved multi-tier validation figure to {output_path}")


if __name__ == "__main__":
    main()
