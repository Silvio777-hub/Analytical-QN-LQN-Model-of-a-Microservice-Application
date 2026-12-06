import os
import argparse
import csv
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "scripts" / "model"))
from analytics import load_model_parameters, solve_model

# Minimalist style helper
def apply_minimalist_style():
    """Apply a simple, clean Matplotlib/Seaborn style.
    Uses muted colors, disables grid, and sets modest font sizes.
    """
    import matplotlib.pyplot as plt
    import seaborn as sns
    # Muted palette for up to 10 series
    sns.set_palette(["#2563EB", "#F59E0B", "#EF4444", "#10B981", "#D946EF", "#64748B", "#D97706", "#818CF8", "#A3E635", "#F472B6"])
    sns.set_style("white")  # no background grid
    plt.rcParams.update({
        "font.family": "serif",
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.labelsize": 10,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 9,
        "figure.dpi": 300,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
        "axes.grid": False,
        "grid.alpha": 0,
    })

# Command‑line argument handling
parser = argparse.ArgumentParser(description="Generate report figures with optional style.")
parser.add_argument("--style", choices=["default", "minimalist"], default="minimalist",
                    help="Visual style for the figures. Default is minimalist.")
args, unknown = parser.parse_known_args()

if args.style == "minimalist":
    apply_minimalist_style()

import matplotlib
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns

MODEL = load_model_parameters()
SERVICE_ALIASES = {
    "ProductCatalogService": "ProductCatalog",
    "CurrencyService": "Currency",
    "CartService": "Cart",
    "RecommendationService": "Recommendation",
    "AdService": "Ad",
    "CheckoutService": "Checkout",
    "ShippingService": "Shipping",
    "PaymentService": "Payment",
    "EmailService": "Email",
    "Redis": "Redis",
}
SERVICES = [SERVICE_ALIASES.get(name, name) for name in MODEL["service_names"]]
S = MODEL["service_times"]
V = np.linalg.solve(
    np.eye(len(SERVICES)) - MODEL["routing_matrix"].T,
    np.eye(len(SERVICES))[0],
)
NUM_SERVERS = np.asarray(MODEL["num_servers"], dtype=float)
LAM_SAT = float(np.min(NUM_SERVERS / (V * S)))
MEASUREMENTS_PATH = PROJECT_ROOT / "data" / "processed" / "empirical_measurements.csv"
with open(MEASUREMENTS_PATH, newline="", encoding="utf-8") as file:
    measurement_rows = list(csv.DictReader(file))
measured_by_service = {row["service"]: row for row in measurement_rows}
MEAS_RT = np.array([
    float(measured_by_service[name]["mean_response_time_s"]) * 1000
    for name in MODEL["service_names"]
])
COMPARISON_RATE = 5.0
PRED_RT = solve_model(MODEL, COMPARISON_RATE).mean_response_times * 1000

OUTPUT_DIR = str(PROJECT_ROOT / "results" / "figures")
os.makedirs(OUTPUT_DIR, exist_ok=True)

plt.rcParams.update(
    {
        "font.family": "serif",
        "font.size": 11,
        "axes.titlesize": 14,
        "axes.labelsize": 12,
        "xtick.labelsize": 9,
        "ytick.labelsize": 10,
        "legend.fontsize": 10,
        "figure.dpi": 300,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
        "axes.grid": True,
        "grid.alpha": 0.3,
    }
)
BLUE, ORANGE, RED_DASH = "#2563EB", "#F59E0B", "#EF4444"


def fig_7_1():
    fig, ax = plt.subplots(figsize=(13, 6.5))
    x = np.arange(len(SERVICES))
    width = 0.35
    ax.bar(
        x - width / 2,
        PRED_RT,
        width,
        label="Predicted (MVA)",
        color=BLUE,
        alpha=0.88,
        edgecolor="white",
        zorder=3,
    )
    ax.bar(
        x + width / 2,
        MEAS_RT,
        width,
        label="Measured (Empirical)",
        color=ORANGE,
        alpha=0.88,
        edgecolor="white",
        zorder=3,
    )

    ax.annotate(
        f"{PRED_RT[0]:.1f}",
        xy=(x[0] - width / 2, PRED_RT[0]),
        ha="center",
        va="bottom",
        fontsize=8,
        fontweight="bold",
        color=BLUE,
    )
    ax.annotate(
        f"{MEAS_RT[0]:.1f}",
        xy=(x[0] + width / 2, MEAS_RT[0]),
        ha="center",
        va="bottom",
        fontsize=8,
        fontweight="bold",
        color="#B45309",
    )

    ax.set_xlabel("Service Centre")
    ax.set_ylabel("Mean Response Time (ms)")
    ax.set_title(
        f"Per-Service QN Estimates vs. Observations ($\\lambda_0 = {COMPARISON_RATE:g}$ req/s)",
        fontweight="bold",
    )
    ax.set_xticks(x)
    ax.set_xticklabels(SERVICES, rotation=40, ha="right")
    ax.legend(loc="upper right", framealpha=0.9)
    ax.set_ylim(0, max(MEAS_RT) * 1.15)

    path = os.path.join(OUTPUT_DIR, "fig_7_1_predicted_vs_measured_5.png")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_7_2():
    abs_err = np.abs(PRED_RT - MEAS_RT)
    rel_err = abs_err / MEAS_RT * 100
    data = np.vstack([abs_err, rel_err])
    fig, ax = plt.subplots(figsize=(14, 4))
    sns.heatmap(
        data,
        annot=True,
        fmt=".1f",
        cmap="YlOrRd",
        xticklabels=SERVICES,
        yticklabels=["Absolute Error (ms)", "Relative Error (%)"],
        linewidths=0.8,
        linecolor="white",
        ax=ax,
    )
    ax.set_title(
        f"Per-Service Model Error at Baseline ($\\lambda_0 = {COMPARISON_RATE:g}$ req/s)",
        fontweight="bold",
        pad=12,
    )
    ax.set_xticklabels(SERVICES, rotation=40, ha="right")
    path = os.path.join(OUTPUT_DIR, "fig_7_2_error_heatmap_5.png")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_7_3():
    saturation_rate = LAM_SAT
    lambdas = np.linspace(0, saturation_rate * 0.99, 200)
    fig, ax = plt.subplots(figsize=(12, 6.5))
    colors = plt.cm.tab10(np.linspace(0, 1, 10))
    colors = np.vstack([colors, [[0.5, 0.0, 0.5, 1.0]]])
    for i in range(len(SERVICES)):
        rho = lambdas * V[i] * S[i] / NUM_SERVERS[i]
        ax.plot(
            lambdas,
            rho,
            label=SERVICES[i],
            color=colors[i],
            linewidth=2.5 if i == 0 else 1.3,
            linestyle="-" if i == 0 else "--",
        )

    ax.axhline(
        y=1.0,
        color=RED_DASH,
        linestyle=":",
        linewidth=2,
        alpha=0.8,
        label="Saturation ($\\rho = 1.0$)",
    )
    lambda_max = saturation_rate
    ax.axvline(x=lambda_max, color="gray", linestyle=":", linewidth=1, alpha=0.6)
    ax.annotate(
        f"$\\lambda_{{max}}$ = {lambda_max:.1f}",
        xy=(lambda_max, 0.5),
        xytext=(lambda_max - 2.0, 0.55),
        fontsize=9,
        color="gray",
        arrowprops=dict(arrowstyle="->", color="gray", lw=1),
    )

    ax.set_xlabel("External Arrival Rate $\\lambda$ (req/s)")
    ax.set_ylabel("Utilization $\\rho_i$")
    ax.set_title(
        "Figure 8: Per-Server Utilization vs. Arrival Rate",
        fontweight="bold",
    )
    ax.set_ylim(0, 1.1)
    ax.set_xlim(0, saturation_rate * 1.03)
    ax.legend(loc="upper left", ncol=2, fontsize=8.5, framealpha=0.9)
    path = os.path.join(OUTPUT_DIR, "fig_7_3_utilization_sweep.png")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_7_4():
    saturation_rate = LAM_SAT
    lambdas = np.linspace(0.1, saturation_rate * 0.99, 300)
    Rsys = np.full_like(lambdas, np.nan)
    for idx, lam in enumerate(lambdas):
        Rsys[idx] = solve_model(MODEL, float(lam)).system_response_time * 1000

    valid = ~np.isnan(Rsys)
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.plot(
        lambdas[valid],
        Rsys[valid],
        color=BLUE,
        linewidth=2.5,
        zorder=3,
        label="$R_{sys}$ (configured M/M/c centres)",
    )

    Rsys_10 = solve_model(MODEL, 10.0).system_response_time * 1000
    ax.plot(
        10.0,
        Rsys_10,
        "o",
        color=ORANGE,
        markersize=10,
        zorder=5,
        label=f"Operating point ($\\lambda_0=10$, $R_{{sys}}={Rsys_10:.2f}$ ms)",
    )

    lambda_max = saturation_rate
    ax.axvline(
        x=lambda_max,
        color=RED_DASH,
        linestyle=":",
        linewidth=1.8,
        alpha=0.7,
        label=f"$\\lambda_{{max}}$ = {lambda_max:.1f} req/s",
    )

    ax.set_xlabel("External Arrival Rate $\\lambda$ (req/s)")
    ax.set_ylabel("Visit-weighted QN response estimate $R_{sys}$ (ms)")
    ax.set_title(
        "Weighted QN Response Estimate vs. Arrival Rate",
        fontweight="bold",
    )
    ax.legend(loc="upper left", framealpha=0.9)
    path = os.path.join(OUTPUT_DIR, "fig_7_4_e2e_response_time_sweep_10.png")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


if __name__ == "__main__":
    fig_7_1()
    fig_7_2()
    fig_7_3()
    fig_7_4()
