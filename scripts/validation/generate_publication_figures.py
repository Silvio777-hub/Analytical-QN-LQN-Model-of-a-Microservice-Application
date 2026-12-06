#!/usr/bin/env python3
"""Generate publication figures from the canonical model and measurements."""
import math
import os
import csv
import json
import sys
from pathlib import Path

import matplotlib
import matplotlib.patches as patches
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

np.random.seed(42)

PROJECT_ROOT = Path(__file__).parent.parent.parent
FIGURES_DIR = PROJECT_ROOT / "results" / "figures"
FIGURES_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(PROJECT_ROOT / "scripts" / "model"))
from analytics import load_model_parameters, solve_model, validation_metrics

OUT = str(FIGURES_DIR)

# ---------- Publication style ----------
plt.rcParams.update({
    "font.family":      "sans-serif",
    "font.sans-serif":  ["DejaVu Sans", "Arial", "Helvetica"],
    "font.size":         10,
    "axes.titlesize":    12,
    "axes.titleweight": "bold",
    "axes.labelsize":    10,
    "axes.labelweight": "bold",
    "legend.fontsize":    9,
    "figure.dpi":       300,
    "savefig.dpi":      300,
    "savefig.bbox":     "tight",
    "axes.grid":        True,
    "grid.alpha":       0.25,
    "grid.linestyle":   "--",
})

# Colorblind-safe palette (Okabe-Ito)
CB = {
    "blue":   "#0072B2",
    "orange": "#E69F00",
    "green":  "#009E73",
    "red":    "#D55E00",
    "purple": "#CC79A7",
    "sky":    "#56B4E9",
    "yellow": "#F0E442",
    "black":  "#000000",
    "grey":   "#999999",
    "amber":  "#D97706",
}

# Named aliases
BLUE   = CB["blue"]
RED    = CB["red"]
GREEN  = CB["green"]
AMBER  = CB["amber"]
GRAY   = CB["grey"]
LIGHT_BG = "#F8FAFC"

MODEL = load_model_parameters()
SERVICE_NAMES = MODEL["service_names"]
SERVICE_TIMES = MODEL["service_times"]
NUM_SERVERS = np.asarray(MODEL["num_servers"], dtype=float)
V = np.linalg.solve(
    np.eye(len(SERVICE_NAMES)) - MODEL["routing_matrix"].T,
    np.eye(len(SERVICE_NAMES))[0],
)
S0_MS = float(SERVICE_TIMES[0] * 1000)
LAM_NOM = 10.0
LAM_SAT = float(np.min(NUM_SERVERS / (V * SERVICE_TIMES)))

SHORT_NAMES = {
    "ProductCatalogService": "ProductCatalog",
    "CurrencyService": "Currency",
    "CartService": "Cart",
    "RecommendationService": "Recommendation",
    "CheckoutService": "Checkout",
    "ShippingService": "Shipping",
    "PaymentService": "Payment",
    "EmailService": "Email",
}
DISPLAY_NAMES = [SHORT_NAMES.get(name, name) for name in SERVICE_NAMES]
SERVICE_COLORS = {
    "Frontend": RED,
    "ProductCatalog": BLUE,
    "Currency": CB["orange"],
    "Cart": CB["sky"],
    "Recommendation": GREEN,
    "AdService": CB["yellow"],
    "Checkout": CB["purple"],
    "Shipping": "#8B4513",
    "Payment": "#808080",
    "Email": "#FF69B4",
    "Redis": CB["black"],
}

baseline = solve_model(MODEL, LAM_NOM)
SERVICES = [
    (
        DISPLAY_NAMES[i],
        float(V[i]),
        float(SERVICE_TIMES[i] * 1000),
        float(V[i] * SERVICE_TIMES[i] * 1000),
        float(baseline.utilizations[i] * 100),
    )
    for i in range(len(SERVICE_NAMES))
]
SENS = {
    DISPLAY_NAMES[i]: float(V[i] / (1 - baseline.utilizations[i]) ** 2)
    for i in range(len(SERVICE_NAMES))
}

measurements_path = PROJECT_ROOT / "data" / "processed" / "multitier_empirical_measurements.csv"
with open(measurements_path, newline="", encoding="utf-8") as file:
    measurements = list(csv.DictReader(file))
LAMBDA_TIERS = np.array([float(row["target_rps"]) for row in measurements])
R_OBS = np.array([float(row["empirical_mean_rt_ms"]) for row in measurements])
R_PRED = np.array([
    solve_model(MODEL, float(row["target_rps"])).system_response_time * 1000
    for row in measurements
])
FIT = validation_metrics(R_OBS, R_PRED)
WMAPE = FIT["wmape_percent"]
R2 = FIT["r2"]

C_REPLICAS = np.arange(1, 7)
replica_results = [solve_model(MODEL, LAM_NOM, int(c)) for c in C_REPLICAS]
LAT_10 = np.array([result.system_response_time * 1000 for result in replica_results])
usl_parameters_path = PROJECT_ROOT / "results" / "usl_parameters.json"
with open(usl_parameters_path, encoding="utf-8") as file:
    usl_parameters = json.load(file)["parameters"]
SIGMA = float(usl_parameters["sigma_contention"])
KAPPA = float(usl_parameters["kappa_coherency"])
USL_EFF = np.array([
    100 / (1 + SIGMA * (c - 1) + KAPPA * c * (c - 1))
    for c in C_REPLICAS
])
BACKEND = float(
    np.sum(baseline.mean_response_times[1:] * baseline.visit_ratios[1:]) * 1000
)


# ── Erlang-C M/M/c helpers ────────────────────────────────────────────────────
def _erlang_c(c: int, a: float) -> float:
    """Erlang-C delay probability C(c,a) for an M/M/c queue."""
    rho_per = a / c
    if rho_per >= 1.0:
        return 1.0
    sum_terms = sum((a ** k) / math.factorial(k) for k in range(c))
    last = (a ** c) / math.factorial(c) / (1.0 - rho_per)
    return last / (sum_terms + last)


def _mmc_rt_ms(S_ms: float, lam: float, c: int) -> float:
    """Mean M/M/c response time in ms.  R = S + C(c,a)*S / (c*(1-rho_c))."""
    S_s = S_ms / 1000.0
    a   = lam * S_s
    rho_per = a / c
    if rho_per >= 1.0:
        return float("inf")
    Cca    = _erlang_c(c, a)
    wait_s = Cca * S_s / (c * (1.0 - rho_per))
    return (S_s + wait_s) * 1000.0


def _system_rt_ms(arrival_rate: float) -> float:
    return solve_model(MODEL, arrival_rate).system_response_time * 1000


def _sla_breach_rate(sla_ms: float) -> float:
    """Find the modeled arrival rate where the weighted QN metric reaches an SLA."""
    low, high = 0.0, LAM_SAT * (1 - 1e-10)
    if _system_rt_ms(low + 1e-9) >= sla_ms:
        raise ValueError("SLA target is below the model's zero-load response time")
    for _ in range(80):
        middle = (low + high) / 2
        if _system_rt_ms(middle) < sla_ms:
            low = middle
        else:
            high = middle
    return (low + high) / 2


# ============================================================
# Figure 1 — Reconstructed Microservice Call Graph
# ============================================================
def figure1_call_graph(path):
    """Draw model services and non-zero transitions from the canonical inputs."""
    fig, ax = plt.subplots(figsize=(10, 6.5))
    ax.set_facecolor(LIGHT_BG)
    ax.axis("off")

    positions = {0: (0.5, 0.80)}
    for index in range(1, len(SERVICE_NAMES)):
        offset = index - 1
        positions[index] = (0.10 + (offset % 5) * 0.20, 0.51 if offset < 5 else 0.22)

    routing = MODEL["routing_matrix"]
    for source in range(len(SERVICE_NAMES)):
        for target in range(len(SERVICE_NAMES)):
            probability = routing[source, target]
            if probability <= 0:
                continue
            ax.annotate(
                "",
                xy=positions[target],
                xytext=positions[source],
                xycoords="axes fraction",
                textcoords="axes fraction",
                arrowprops={
                    "arrowstyle": "->",
                    "color": "#64748B",
                    "lw": 0.8 + 1.8 * probability,
                    "alpha": 0.65,
                    "shrinkA": 18,
                    "shrinkB": 18,
                    "connectionstyle": f"arc3,rad={0.16 if target < source else -0.16}",
                },
                zorder=1,
            )

    ax.text(0.5, 0.95, f"External ingress (λ₀ = {LAM_NOM:g} req/s)",
            ha="center", va="center", fontsize=10, fontweight="bold",
            transform=ax.transAxes)
    for index, name in enumerate(SERVICE_NAMES):
        x, y = positions[index]
        service_ms = SERVICE_TIMES[index] * 1000
        label = f"{DISPLAY_NAMES[index]}\nS={service_ms:.2f} ms | V={V[index]:.3f}"
        is_frontend = index == 0
        ax.text(
            x, y, label, ha="center", va="center",
            bbox={
                "boxstyle": "round,pad=0.4",
                "facecolor": "#FEE2E2" if is_frontend else "#F1F5F9",
                "edgecolor": RED if is_frontend else "#64748B",
                "lw": 2 if is_frontend else 1,
            },
            fontsize=7.5, fontweight="bold" if is_frontend else "normal",
            transform=ax.transAxes, zorder=2,
        )
    ax.text(0.5, 0.04, "Edges show non-zero transitions in the canonical routing matrix.",
            ha="center", va="bottom", fontsize=8, transform=ax.transAxes)
    ax.set_title("Figure 1: Reconstructed Microservice Call Graph for Google Online Boutique",
                 pad=15)
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Figure 2 — LQN Three-Tier Architecture
# ============================================================
def figure2_lqn_tiers(path):
    """Show the canonical Frontend and service-centre values by model tier."""
    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.set_facecolor(LIGHT_BG)
    ax.axis("off")

    # Tier boxes — all y coordinates in [0,1] axes fraction
    backend_lines = []
    for index in range(1, len(SERVICE_NAMES), 3):
        group = []
        for service_index in range(index, min(index + 3, len(SERVICE_NAMES))):
            name = DISPLAY_NAMES[service_index]
            service_ms = SERVICE_TIMES[service_index] * 1000
            suffix = " (baseline)" if name == "Redis" else ""
            group.append(f"{name}: {service_ms:.2f} ms{suffix}")
        backend_lines.append(" | ".join(group))

    tiers = [
        (
            "Tier 1: Client & Ingress Tier",
            ["User Browser / Locust Traffic Generator → Kubernetes Ingress"],
            0.76, "#E0E7FF", "#4F46E5",
        ),
        (
            "Tier 2: Application API Gateway (Bottleneck)",
            [f"Frontend: S₀ = {S0_MS:.2f} ms; modeled utilization = {SERVICES[0][4]:.2f}% at {LAM_NOM:g} req/s"],
            0.50, "#FEE2E2", RED,
        ),
        (
            "Tier 3: Polyglot Backend Services & Data Store",
            backend_lines,
            0.18, "#F1F5F9", "#64748B",
        ),
    ]

    for title, items, y_center, bg, border in tiers:
        height = 0.18
        rect = patches.FancyBboxPatch(
            (0.05, y_center - height / 2), 0.90, height,
            boxstyle="round,pad=0.02", facecolor=bg, edgecolor=border, lw=2,
            transform=ax.transAxes,
        )
        ax.add_patch(rect)
        ax.text(0.5, y_center + 0.04, title,
                ha="center", va="center", fontsize=10.5, fontweight="bold",
                color=border, transform=ax.transAxes)
        ax.text(0.5, y_center - 0.02,
                "\n".join(items),
                ha="center", va="center", fontsize=8.5, color="#1E293B",
                transform=ax.transAxes)

    # Arrows between tiers
    ax.annotate("", xy=(0.5, 0.60), xytext=(0.5, 0.67),
                xycoords="axes fraction", textcoords="axes fraction",
                arrowprops=dict(arrowstyle="->", lw=2, color="#4F46E5"))
    ax.annotate("", xy=(0.5, 0.29), xytext=(0.5, 0.41),
                xycoords="axes fraction", textcoords="axes fraction",
                arrowprops=dict(arrowstyle="->", lw=2, color=RED))

    ax.set_title("Figure 2: Layered Queueing Network (LQN) Three-Tier Architecture", pad=15)
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Figure 3 — Utilisation Spectrum @ 10 req/s
# ============================================================
def figure3_utilisation_spectrum(path):
    """Figure 3: CPU utilisation bar chart — log scale, all 11 services."""
    names  = [s[0] for s in SERVICES]
    utils  = [s[4] for s in SERVICES]           # rho_i * 100 at lambda=10
    colors = [SERVICE_COLORS[n] for n in names]

    fig, ax = plt.subplots(figsize=(10, 5.5))
    bars = ax.bar(names, utils, color=colors, edgecolor="#1E293B", linewidth=0.8)

    ax.set_yscale("log")
    ax.set_ylabel("CPU Utilisation @ 10 req/s (%)  [log scale]")
    ax.set_title("Figure 3: Microservice Utilisation Spectrum at 10 req/s Nominal Load")
    ax.set_ylim(max(min(utils) * 0.5, 0.001), max(utils) * 3)
    ax.axhline(100, color=RED, linestyle="--", linewidth=1.2, label="100% ceiling")
    frontend_utilization = SERVICES[0][4]
    ax.axhline(frontend_utilization, color=RED, linestyle=":", linewidth=1, alpha=0.6)
    ax.text(7.5, frontend_utilization * 1.02, f"Frontend = {frontend_utilization:.2f}%",
            color=RED, fontweight="bold", fontsize=9)

    for bar, v in zip(bars, utils):
        label = f"{v:.2f}%" if v < 10 else f"{v:.1f}%"
        ax.text(bar.get_x() + bar.get_width() / 2, v * 1.25, label,
                ha="center", va="bottom", fontsize=8,
                fontweight="bold" if v > 10 else "normal")

    ax.legend(loc="upper right")
    plt.xticks(rotation=35, ha="right")
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Figure 4 — Model Predictions vs. Measurements
# ============================================================
def figure4_predictions_vs_measurements(path):
    """Compare model-derived QN estimates with recorded Docker HTTP means."""
    rates_cont = np.linspace(0.5, LAM_SAT * 0.98, 250)
    pred_cont = [
        solve_model(MODEL, float(rate)).system_response_time * 1000
        for rate in rates_cont
    ]

    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.plot(rates_cont, pred_cont, color=BLUE, lw=2.5,
            label="QN weighted-sojourn estimate (model)", marker="s",
            markevery=40, markersize=5)
    ax.scatter(LAMBDA_TIERS, R_OBS, color=RED, s=70, zorder=6,
               label="Observed Docker HTTP means (CSV)",
               edgecolor="black", linewidth=0.8)
    ax.scatter(LAMBDA_TIERS, R_PRED, color=BLUE, s=45, marker="^", zorder=5,
               label="QN predictions (four workload tiers)",
               edgecolor="white", alpha=0.8)

    # Annotation box (report Section 6)
    ax.text(1.4, max(R_OBS) * 0.62,
            f"WMAPE = {WMAPE:.2f}%\n$R^2$ = {R2:.4f}\n(4 workload tiers, 2–10 req/s)",
            fontsize=9, color="#374151",
            bbox=dict(boxstyle="round,pad=0.4", facecolor="white",
                      edgecolor=GRAY, alpha=0.95))

    ax.set_xlabel(r"Arrival Rate $\lambda_0$ (req/s)")
    ax.set_ylabel("Mean response time (ms)")
    ax.set_title("Figure 4: Queueing-Network Estimate vs. Docker HTTP Measurements")
    ax.set_ylim(0, max(R_OBS) * 1.1)
    ax.set_xlim(0, LAM_SAT * 0.98)
    ax.legend(loc="upper left")
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Figure 5 — Hockey-Stick Knee & 500 ms policy assumption
# ============================================================
def figure5_hockey_stick(path):
    """Plot the weighted QN response estimate and its modeled 500 ms crossing."""
    sla_breach = _sla_breach_rate(500.0)
    rates = np.linspace(0.5, min(LAM_SAT * 0.999, sla_breach * 1.05), 300)
    lat = np.array([_system_rt_ms(float(rate)) for rate in rates])

    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.plot(rates, lat, color=BLUE, lw=2.5, label=r"System Latency $R(\lambda_0)$")
    ax.axhline(
        500.0,
        color=RED,
        linestyle="--",
        lw=2,
        label="500 ms policy assumption (not verified)",
    )
    ax.axvline(sla_breach, color=RED, linestyle=":", lw=1.5, alpha=0.8,
               label=f"Modeled crossing of assumed limit @ {sla_breach:.1f} req/s")
    ax.axvline(LAM_SAT, color=GRAY, linestyle=":", lw=1.5,
               label=fr"Model saturation $\lambda_{{sat}}$ = {LAM_SAT:.2f} req/s")

    # Annotate the modeled crossing of the assumed policy limit.
    ax.annotate(
        f"Modeled crossing\n{sla_breach:.1f} req/s",
        xy=(sla_breach, 500), xytext=(sla_breach - 4.5, 600),
        arrowprops=dict(arrowstyle="->", color=RED, lw=1.5),
        color=RED, fontweight="bold", fontsize=9,
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#FEE2E2", edgecolor=RED),
    )

    ax.set_xlabel(r"Workload Arrival Rate $\lambda_0$ (req/s)")
    ax.set_ylabel(r"Weighted QN response estimate $R_{sys}$ (ms)")
    ax.set_title("Figure 5: Modeled QN Response and Unverified 500 ms Policy Limit")
    ax.set_ylim(0, 700)
    ax.set_xlim(0, min(LAM_SAT, sla_breach * 1.05))
    ax.legend(loc="upper left")
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Figure 6 — Multi-Replica Scaling (c = 1..6)
# ============================================================
def figure6_multi_replica_scaling(path):
    """Compare modeled latency and USL efficiency across replica counts."""
    replicas = C_REPLICAS
    latencies = LAT_10
    # USL efficiency: η(c) = 1 / (1 + σ(c-1) + κ·c·(c-1))
    efficiency = np.array([
        100.0 / (1.0 + SIGMA * (c - 1) + KAPPA * c * (c - 1)) for c in replicas
    ])

    fig, ax1 = plt.subplots(figsize=(9, 5.5))
    ax1.set_xlabel("Frontend Replica Count ($c$)")
    ax1.set_ylabel("Weighted QN response estimate @ 10 req/s (ms)", color=BLUE)
    line1 = ax1.plot(replicas, latencies, "-o", color=BLUE, lw=2.5,
                     markersize=8, label="System Latency (ms)")
    ax1.tick_params(axis="y", labelcolor=BLUE)
    ax1.set_ylim(0, max(latencies) * 1.25)

    ax2 = ax1.twinx()
    ax2.set_ylabel(
        r"Illustrative USL efficiency $\eta(c)$ (not measured) (%)", color=GREEN
    )
    line2 = ax2.plot(replicas, efficiency, marker="s", linestyle="--", color=GREEN,
                     lw=2, markersize=8, label="USL efficiency (illustrative, not measured)")
    ax2.tick_params(axis="y", labelcolor=GREEN)
    ax2.set_ylim(50, 110)

    latency_reduction = (1 - latencies[2] / latencies[0]) * 100
    ax1.annotate(
        f"Illustrative c=3\n{latency_reduction:.1f}% modeled latency reduction\n{efficiency[2]:.1f}% USL efficiency",
        xy=(3, latencies[2]), xytext=(3.6, max(latencies) * 0.8),
        arrowprops=dict(facecolor="black", shrink=0.08, width=1, headwidth=6),
        fontweight="bold", fontsize=9,
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#FEF3C7", edgecolor=AMBER),
    )

    lines  = line1 + line2
    labels = [l.get_label() for l in lines]
    ax1.legend(lines, labels, loc="upper right")
    ax1.set_title(
        "Figure 6: Modeled Latency and Illustrative USL Scenario (not measured)"
    )
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Figure 7 — Sensitivity Tornado
# ============================================================
def figure7_sensitivity_tornado(path):
    """Figure 7: dR/dS_i = V_i/(1-rho_i)^2 — tornado chart sorted ascending."""
    # Sort ascending for tornado display (highest at top)
    items = sorted(SENS.items(), key=lambda x: x[1])
    names = [k for k, _ in items]
    vals  = [v for _, v in items]
    colors = [RED if k == "Frontend" else BLUE for k in names]

    total_sens = sum(SENS.values())

    fig, ax = plt.subplots(figsize=(10, 6))
    bars = ax.barh(names, vals, color=colors, edgecolor="#1E293B", height=0.6)
    ax.set_xlabel(
        r"Sensitivity $\partial R_{\mathrm{sys}} / \partial S_i$ "
        r"(ms latency saved per 1 ms optimised)"
    )
    ax.set_title("Figure 7: Sensitivity Tornado Chart — Where System Speedup Comes From")
    ax.set_xlim(0, max(vals) * 1.65)

    # Value & ROI annotations
    for bar, val in zip(bars, vals):
        x   = bar.get_width()
        roi = val / total_sens * 100
        if val > 1.0:
            ax.text(x + 0.05, bar.get_y() + bar.get_height() / 2,
                    f"{val:.4f} ms/ms  ({roi:.2f}% ROI)",
                    va="center", fontweight="bold", color=RED, fontsize=9)
        else:
            ax.text(x + 0.2, bar.get_y() + bar.get_height() / 2,
                    f"{val:.4f}",
                    va="center", fontsize=8, color="#475569")

    ax.axvline(0.5, color=RED, linestyle="--", alpha=0.7,
               label="Negligible ROI threshold (< 0.5 ms/ms)")
    ax.text(0.55, 1.5, "Negligible ROI Threshold", color=RED, fontsize=8.5)
    ax.legend(loc="lower right")
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Figure 8 — Utilisation vs. Arrival Rate
# ============================================================
def figure8_utilisation_vs_arrival(path):
    """Figure 8: CPU utilisation curves for all 11 services vs. lambda."""
    lam = np.linspace(0.0, LAM_SAT * 0.99, 200)
    fig, ax = plt.subplots(figsize=(9, 5.5))

    # Show label only for top 3 services
    label_set = {"Frontend", "ProductCatalog", "Checkout"}
    for index, (name, V_i, S_ms, _, _) in enumerate(SERVICES):
        rho = lam * V_i * S_ms / 1000.0 / NUM_SERVERS[index] * 100.0
        ax.plot(lam, rho, color=SERVICE_COLORS[name],
                linewidth=2.0 if name == "Frontend" else 1.2,
                label=name if name in label_set else "_nolegend_")

    ax.axvline(LAM_SAT, color=RED, linestyle="--", linewidth=1.5,
               label=f"Saturation @ {LAM_SAT:.2f} req/s")
    ax.axhline(100, color="black", linestyle=":", linewidth=1)
    ax.set_xlabel(r"Arrival Rate $\lambda_0$ (req/s)")
    ax.set_ylabel("Per-server CPU Utilisation (%)")
    ax.set_title("Figure 8: Per-server Utilisation vs. Arrival Rate")
    ax.set_ylim(0, 110)
    ax.legend(loc="upper left", ncol=2)
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Figure 9 — System Response Time vs. Arrival Rate
# ============================================================
def figure9_system_response_time(path):
    """Plot weighted network response and Frontend residence time vs. load."""
    sla_breach = _sla_breach_rate(500.0)
    r_valid = np.linspace(0.5, min(LAM_SAT * 0.999, sla_breach * 1.05), 300)
    R_sys = np.array([_system_rt_ms(float(rate)) for rate in r_valid])
    R_fe = np.array([
        solve_model(MODEL, float(rate)).mean_response_times[0] * 1000
        for rate in r_valid
    ])

    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.plot(r_valid, R_sys, color=BLUE, lw=2.5,
            label=r"$R_{sys}$ (visit-weighted QN estimate)")
    ax.plot(r_valid, R_fe, color=CB["orange"], lw=1.5, linestyle="--",
            label="$R_{{Frontend}}$ (M/M/1 only)")
    ax.axhline(
        500,
        color=RED,
        linestyle="--",
        lw=1.5,
        label="500 ms policy assumption (not verified)",
    )
    ax.scatter([LAM_NOM], [_system_rt_ms(LAM_NOM)], color=RED, s=80, zorder=6,
               label=f"Operating point: λ={LAM_NOM:g} → {_system_rt_ms(LAM_NOM):.1f} ms")
    ax.set_xlabel(r"Arrival Rate $\lambda_0$ (req/s)")
    ax.set_ylabel("Mean response time (ms)")
    ax.set_title("Figure 9: Modeled QN Response vs. External Arrival Rate")
    ax.set_ylim(0, 700)
    ax.legend(loc="upper left")
    plt.tight_layout()
    plt.savefig(path)
    plt.close()
    print(f"Generated {os.path.basename(path)}")


# ============================================================
# Main
# ============================================================
def main():
    print("Generating all 9 publication figures...")
    figure1_call_graph(os.path.join(OUT, "figure1_reconstructed_call_graph.png"))
    figure2_lqn_tiers(os.path.join(OUT, "figure2_lqn_three_tier_architecture.png"))
    figure3_utilisation_spectrum(os.path.join(OUT, "figure3_utilisation_spectrum.png"))
    figure4_predictions_vs_measurements(os.path.join(OUT, "figure4_predictions_vs_measurements.png"))
    figure5_hockey_stick(os.path.join(OUT, "figure5_hockey_stick_knee_curve.png"))
    figure6_multi_replica_scaling(os.path.join(OUT, "figure6_multi_replica_scaling.png"))
    figure7_sensitivity_tornado(os.path.join(OUT, "figure7_sensitivity_tornado.png"))
    figure8_utilisation_vs_arrival(os.path.join(OUT, "utilization_vs_arrival_rate.png"))
    figure9_system_response_time(os.path.join(OUT, "system_response_time.png"))
    print(f"\nAll 9 figures generated successfully in {OUT}")


if __name__ == "__main__":
    main()
