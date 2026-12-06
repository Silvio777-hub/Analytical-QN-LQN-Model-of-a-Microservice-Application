"""
Google Online Boutique - Queueing Network Model

Defines the Open Queueing Network model for the Google Online Boutique
microservice application, mapping each microservice to a service centre
and defining routing probabilities.

Architecture (11 services):
  Frontend → ProductCatalog, Currency, Cart, Recommendation, Ad, Checkout,
             Shipping
  Checkout → ProductCatalog, Currency, Cart, Shipping, Payment, Email
  Recommendation → ProductCatalog
  CartService → Redis

Service demands and routing probabilities can be:
  1. Estimated from Online Boutique source code and documentation (default)
  2. Loaded from empirical data collected via Prometheus/Jaeger

Usage:
  python queueing_network.py                        # Run with default parameters
  python queueing_network.py --data data/processed   # Use empirical data
  python queueing_network.py --sweep                 # Sweep arrival rates
"""

import argparse
import json
import os
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Add parent path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mva_solver import OpenNetworkMVASolver, ServiceCentre

# ─── Service Index Mapping ─────────────────────────────────────────────────
# Each microservice in Online Boutique maps to a service centre index
SERVICE_NAMES = [
    "Frontend",  # 0
    "ProductCatalogService",  # 1
    "CurrencyService",  # 2
    "CartService",  # 3
    "RecommendationService",  # 4
    "AdService",  # 5
    "CheckoutService",  # 6
    "ShippingService",  # 7
    "PaymentService",  # 8
    "EmailService",  # 9
    "Redis",  # 10
]

K = len(SERVICE_NAMES)  # 11 service centres


def get_default_service_times() -> list[float]:
    """
    Canonical model service times (in seconds) matching Table 5 and Table 12 in report.
    Derived empirically from Jaeger distributed trace spans (2,386 spans):
    - Frontend: 18.88 ms (exclusive CPU demand)
    - ProductCatalogService: 0.32 ms
    - CurrencyService: 1.60 ms
    - CartService: 35.23 ms
    - RecommendationService: 3.83 ms
    - AdService: 19.88 ms
    - CheckoutService: 33.52 ms
    - ShippingService: 13.44 ms
    - PaymentService: 47.94 ms
    - EmailService: 1.29 ms
    - Redis: 2.00 ms
    """
    params_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "queueing_network_parameters.json")
    if os.path.exists(params_file):
        with open(params_file, "r", encoding="utf-8") as f:
            parameters = json.load(f)
        service_times = parameters["service_times"]
        if (
            len(service_times) != K
            or any(
                not isinstance(value, (int, float))
                or not np.isfinite(value)
                or value <= 0
                for value in service_times
            )
        ):
            raise ValueError(
                f"service_times in {params_file} must contain {K} finite positive numbers"
            )
        return service_times

    return [
        0.01888023134953898,  # Frontend (Gateway)
        0.00032419567979669636,  # ProductCatalogService
        0.0016027269503546097,  # CurrencyService
        0.035229036199095023,  # CartService
        0.0038279009900990097,  # RecommendationService
        0.019881936708860758,  # AdService
        0.03352247983870968,  # CheckoutService
        0.013444778625954201,  # ShippingService
        0.047942354166666666,  # PaymentService
        0.001292536842105263,  # EmailService
        0.002000,  # Redis State Store
    ]


def get_default_routing_matrix() -> np.ndarray:
    """
    Default routing matrix matching Table 5 visit ratios and queueing_network_parameters.json.
    """
    params_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "queueing_network_parameters.json")
    if os.path.exists(params_file):
        with open(params_file, "r", encoding="utf-8") as f:
            parameters = json.load(f)
        matrix = np.asarray(parameters["routing_matrix"], dtype=float)
        if (
            matrix.shape != (K, K)
            or not np.all(np.isfinite(matrix))
            or np.any(matrix < 0)
        ):
            raise ValueError(
                f"routing_matrix in {params_file} must be a finite nonnegative {K}x{K} matrix"
            )
        return matrix

    P = np.zeros((K, K))
    P[0][1] = 0.5337  # Frontend -> ProductCatalogService
    P[0][2] = 0.2742  # Frontend -> CurrencyService
    P[0][3] = 0.0348  # Frontend -> CartService
    P[0][4] = 0.0898  # Frontend -> RecommendationService
    P[0][5] = 0.0218  # Frontend -> AdService
    P[0][6] = 0.0367  # Frontend -> CheckoutService
    P[0][7] = 0.0091  # Frontend -> ShippingService
    P[3][10] = 0.9500 # CartService -> Redis
    P[4][1] = 1.0000  # RecommendationService -> ProductCatalogService
    P[6][1] = 0.3658  # CheckoutService -> ProductCatalogService
    P[6][2] = 0.0800  # CheckoutService -> CurrencyService
    P[6][3] = 0.1391  # CheckoutService -> CartService
    P[6][7] = 0.1391  # CheckoutService -> ShippingService
    P[6][8] = 0.1384  # CheckoutService -> PaymentService
    P[6][9] = 0.1377  # CheckoutService -> EmailService
    return P


def get_default_num_servers() -> list[int]:
    """Load configured server counts, defaulting to one server per centre."""
    params_file = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "queueing_network_parameters.json",
    )
    if os.path.exists(params_file):
        with open(params_file, "r", encoding="utf-8") as file:
            parameters = json.load(file)
        counts = parameters.get("num_servers", [1] * K)
        if (
            len(counts) != K
            or any(not isinstance(count, int) or count < 1 for count in counts)
        ):
            raise ValueError(
                f"num_servers in {params_file} must contain {K} positive integers"
            )
        return counts
    return [1] * K


def resolve_num_servers(replicas: dict[str, int] | None = None) -> list[int]:
    """Apply per-service replica overrides to the configured server counts."""
    counts = get_default_num_servers()
    replicas = replicas or {}
    for index, name in enumerate(SERVICE_NAMES):
        for replica_name, replica_count in replicas.items():
            name_clean = name.lower().replace("service", "")
            replica_clean = replica_name.lower().replace("service", "")
            if (
                replica_clean == name_clean
                or replica_clean in name_clean
                or name_clean in replica_clean
            ):
                count = int(replica_count)
                if count < 1:
                    raise ValueError(
                        f"Replica count for {replica_name!r} must be positive"
                    )
                counts[index] = count
                break
    return counts


def get_default_external_arrivals(arrival_rate: float = 10.0) -> np.ndarray:
    """
    External arrival rates. Only the Frontend receives external requests.

    Args:
        arrival_rate: Total external arrival rate in requests/second.
    """
    ext = np.zeros(K)
    ext[0] = arrival_rate  # All external traffic enters via Frontend
    return ext


def load_empirical_data(data_dir: str) -> tuple:
    """
    Load empirical data from JSON files collected by data_collection scripts.

    Accepts two formats for service times:
      1. service_demands.json: {name: {mean_service_time: float, ...}, ...}
         (output from parse_traces.py)
      2. service_times.json: {name: float, ...}
         (legacy flat format)

    For routing:
      - routing_probabilities.json: {from_service: {to_service: prob, ...}, ...}

    Returns:
        Tuple of (service_times, routing_matrix)
    """
    defaults = get_default_service_times()

    # ── Load service times ──────────────────────────────────────────────────
    # Prefer service_demands.json (parse_traces.py output), fall back to service_times.json
    sd_file = os.path.join(data_dir, "service_demands.json")
    st_file = os.path.join(data_dir, "service_times.json")

    raw_st = {}
    if os.path.exists(sd_file):
        with open(sd_file, "r") as f:
            sd_data = json.load(f)
        print(f"  Loaded service demands from: {sd_file}")
        for name, metrics in sd_data.items():
            if isinstance(metrics, dict):
                raw_st[name] = metrics.get("mean_service_time", metrics.get("mean", 0.0))
            else:
                raw_st[name] = float(metrics)
    elif os.path.exists(st_file):
        with open(st_file, "r") as f:
            st_data = json.load(f)
        print(f"  Loaded service times from: {st_file}")
        raw_st = st_data
    else:
        print(f"  Warning: Neither service_demands.json nor service_times.json found. Using defaults.")

    service_times = []
    for i, name in enumerate(SERVICE_NAMES):
        if name in raw_st and raw_st[name] > 0:
            s_live = raw_st[name]
            service_times.append(s_live)
            print(f"  {name:<25} live={s_live*1000:.3f}ms")
        else:
            print(f"  Warning: No live data for {name:<25} using default={defaults[i]*1000:.1f}ms")
            service_times.append(defaults[i])

    # ── Load routing probabilities ──────────────────────────────────────────
    rp_file = os.path.join(data_dir, "routing_probabilities.json")

    routing = np.zeros((K, K))
    if os.path.exists(rp_file):
        with open(rp_file, "r") as f:
            rp_data = json.load(f)
        print(f"  Loaded routing probabilities from: {rp_file}")

        name_lower = {n.lower(): n for n in SERVICE_NAMES}
        services_with_routing = set()

        for from_svc, destinations in rp_data.items():
            from_match = name_lower.get(from_svc.lower())
            if from_match is None:
                continue
            i = SERVICE_NAMES.index(from_match)
            services_with_routing.add(from_match)
            for to_svc, prob in destinations.items():
                to_match = name_lower.get(to_svc.lower())
                if to_match is None:
                    continue
                j = SERVICE_NAMES.index(to_match)
                routing[i][j] = prob

        # Fill missing routing rows from defaults (for services not yet in Jaeger)
        default_routing = get_default_routing_matrix()
        for i, name in enumerate(SERVICE_NAMES):
            if name not in services_with_routing and np.sum(routing[i]) == 0:
                routing[i] = default_routing[i]
                if np.sum(default_routing[i]) > 0:
                    print(f"  [Routing fallback] {name}: using default routing row")
    else:
        print(f"  Warning: {rp_file} not found. Using default routing matrix.")
        routing = get_default_routing_matrix()

    return service_times, routing

def build_model(
    service_times: list[float],
    routing_matrix: np.ndarray,
    arrival_rate: float = 10.0,
    replicas: dict[str, int] | None = None,
) -> OpenNetworkMVASolver:
    """Build and return the MVA solver for the Online Boutique model."""
    replicas = replicas or {}
    if replicas:
        print(f"  [Model] Using replica counts: {replicas}")

    server_counts = resolve_num_servers(replicas)
    centres = []
    for i in range(K):
        name = SERVICE_NAMES[i]

        centres.append(
            ServiceCentre(
                name=name,
                service_time=service_times[i],
                num_servers=server_counts[i],
            )
        )

    external = get_default_external_arrivals(arrival_rate)

    return OpenNetworkMVASolver(centres, routing_matrix, external)


def run_analysis(
    service_times=None, routing_matrix=None, arrival_rate=10.0, replicas=None
):
    """Run the QN model analysis and print results."""
    if service_times is None:
        service_times = get_default_service_times()
    if routing_matrix is None:
        routing_matrix = get_default_routing_matrix()

    print("=" * 60)
    print("ONLINE BOUTIQUE - QN MODEL ANALYSIS")
    print("=" * 60)
    print(f"\nExternal arrival rate: {arrival_rate} req/s")
    print(f"Number of service centres: {K}")
    print()

    # Print service times
    print("Service Demands (mean service times):")
    for i, name in enumerate(SERVICE_NAMES):
        print(f"  {name:<25} S = {service_times[i]*1000:.1f} ms")
    print()

    # Build and solve
    solver = build_model(service_times, routing_matrix, arrival_rate, replicas)
    try:
        results = solver.solve()
        print(results.summary())
        return results
    except ValueError as e:
        print("\n" + "!" * 70)
        print(" ERROR: SYSTEM SATURATION DETECTED")
        print("!" * 70)
        print(f" Message: {e}")
        print("\n Hint: To resolve this, scale the bottleneck service horizontally.")
        print(
            " Example: python scripts/model/queueing_network.py --rate 15 --replicas '{\"Frontend\": 2}'"
        )
        print("!" * 70 + "\n")
        sys.exit(1)


def sweep_arrival_rates(
    service_times=None,
    routing_matrix=None,
    rates=None,
    output_dir="results/figures",
    replicas=None,
):
    """
    Sweep over different arrival rates to show how performance degrades
    as load increases. Generates plots of utilization and response time.
    """
    if service_times is None:
        service_times = get_default_service_times()
    if routing_matrix is None:
        routing_matrix = get_default_routing_matrix()
    if rates is None:
        rates = np.arange(1, 51, 1)  # 1 to 50 req/s

    print("Sweeping arrival rates from {} to {} req/s...".format(rates[0], rates[-1]))

    all_utilizations = []
    all_response_times = []
    system_response_times = []
    valid_rates = []

    for rate in rates:
        try:
            solver = build_model(service_times, routing_matrix, rate, replicas)
            results = solver.solve()
            all_utilizations.append(results.utilizations.copy())
            all_response_times.append(results.mean_response_times.copy() * 1000)
            system_response_times.append(results.system_response_time * 1000)
            valid_rates.append(rate)
        except ValueError:
            # System becomes unstable at this rate
            break

    if not valid_rates:
        print("System is unstable even at the lowest arrival rate!")
        return

    valid_rates = np.array(valid_rates)
    utils = np.array(all_utilizations)
    rts = np.array(all_response_times)
    sys_rts = np.array(system_response_times)

    # Ensure output directory exists
    os.makedirs(output_dir, exist_ok=True)

    # ─── Plot 1: Utilization vs Arrival Rate ───────────────────────────
    fig, ax = plt.subplots(figsize=(12, 6))
    # Only plot services with non-trivial utilization
    for i in range(K):
        max_util = np.max(utils[:, i])
        if max_util > 0.01:
            ax.plot(valid_rates, utils[:, i], label=SERVICE_NAMES[i], linewidth=2)

    ax.set_xlabel("External Arrival Rate (req/s)", fontsize=12)
    ax.set_ylabel("Utilization (ρ)", fontsize=12)
    ax.set_title("Service Centre Utilization vs. Arrival Rate", fontsize=14)
    ax.legend(loc="upper left", fontsize=9)
    ax.set_ylim(0, 1.05)
    ax.grid(True, alpha=0.3)
    ax.axhline(y=1.0, color="red", linestyle="--", alpha=0.5, label="Saturation")
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "utilization_vs_arrival_rate.png"), dpi=150)
    print(f"  Saved: {output_dir}/utilization_vs_arrival_rate.png")
    plt.close()

    # ─── Plot 2: Response Time vs Arrival Rate ─────────────────────────
    fig, ax = plt.subplots(figsize=(12, 6))
    for i in range(K):
        max_rt = np.max(rts[:, i])
        if max_rt > 0.1:
            ax.plot(valid_rates, rts[:, i], label=SERVICE_NAMES[i], linewidth=2)

    ax.set_xlabel("External Arrival Rate (req/s)", fontsize=12)
    ax.set_ylabel("Mean Response Time (ms)", fontsize=12)
    ax.set_title("Service Centre Response Time vs. Arrival Rate", fontsize=14)
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "response_time_vs_arrival_rate.png"), dpi=150)
    print(f"  Saved: {output_dir}/response_time_vs_arrival_rate.png")
    plt.close()

    # ─── Plot 3: System Response Time ──────────────────────────────────
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(
        valid_rates,
        sys_rts,
        "b-",
        linewidth=2.5,
        label="End-to-end response time",
    )
    ax.set_xlabel("External Arrival Rate (req/s)", fontsize=12)
    ax.set_ylabel("Mean System Response Time (ms)", fontsize=12)
    ax.set_title("End-to-End Response Time vs. Arrival Rate", fontsize=14)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=11)
    fig.tight_layout()
    fig.savefig(os.path.join(output_dir, "system_response_time.png"), dpi=150)
    print(f"  Saved: {output_dir}/system_response_time.png")
    plt.close()

    # Print the bottleneck
    last_utils = utils[-1]
    bottleneck_idx = np.argmax(last_utils)
    print(
        f"\n  Bottleneck at max load ({valid_rates[-1]} req/s): "
        f"{SERVICE_NAMES[bottleneck_idx]} (util = {last_utils[bottleneck_idx]:.4f})"
    )
    print(f"  Highest stable sampled arrival rate: {valid_rates[-1]} req/s")


def _current_git_commit() -> str:
    """Return short git commit hash if available, else 'unknown'."""
    try:
        import subprocess
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return "unknown"


def save_results(results, output_dir="results", replicas=None):
    """Save model results to JSON for later comparison with empirical data."""
    from datetime import datetime, timezone

    os.makedirs(output_dir, exist_ok=True)

    data = {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generated_by": "scripts/model/queueing_network.py",
            "source": "scripts/model/queueing_network_parameters.json",
            "git_commit": _current_git_commit(),
            "solver_version": "OpenNetworkMVASolver/1.0",
        },
        "service_names": results.service_names,
        "arrival_rates": results.arrival_rates.tolist(),
        "visit_ratios": results.visit_ratios.tolist(),
        "utilizations": results.utilizations.tolist(),
        "mean_response_times_ms": (results.mean_response_times * 1000).tolist(),
        "mean_queue_lengths": results.mean_queue_lengths.tolist(),
        "throughputs": results.throughputs.tolist(),
        "system_throughput": results.system_throughput,
        "system_response_time_ms": results.system_response_time * 1000,
        "external_arrival_rate_rps": results.system_throughput,
        "num_servers": resolve_num_servers(replicas),
        "replica_overrides": replicas or {},
        "utilization_definition": "per-server: lambda_i * service_time_i / num_servers_i",
    }

    out_file = os.path.join(output_dir, "model_predictions.json")
    with open(out_file, "w") as f:
        json.dump(data, f, indent=2)
    print(f"\nModel predictions saved to: {out_file}")


def save_parameters(service_names, service_times, routing_matrix, output_dir=None):
    """Save model parameters to JSON for the API server to use."""
    if output_dir is None:
        # Default to scripts/model relative to project root
        project_root = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..")
        )
        output_dir = os.path.join(project_root, "scripts", "model")

    os.makedirs(output_dir, exist_ok=True)

    # Check if routing_matrix is a numpy array
    if hasattr(routing_matrix, "tolist"):
        routing_list = routing_matrix.tolist()
    else:
        routing_list = routing_matrix

    out_file = os.path.join(output_dir, "queueing_network_parameters.json")
    existing_provenance = None
    if os.path.exists(out_file):
        try:
            with open(out_file, "r", encoding="utf-8") as f:
                existing_provenance = json.load(f).get("provenance")
        except Exception:
            existing_provenance = None

    data = {}
    if existing_provenance:
        data["provenance"] = existing_provenance
    data.update({
        "service_names": service_names,
        "service_times": service_times,
        "routing_matrix": routing_list,
        "num_servers": get_default_num_servers(),
    })

    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print(f"Model parameters saved to: {out_file}")


def main():
    parser = argparse.ArgumentParser(
        description="Online Boutique Queueing Network Model"
    )
    parser.add_argument(
        "--rate",
        "--arrival",
        "--arrival-rate",
        dest="rate",
        type=float,
        default=10.0,
        help="External arrival rate in req/s (default: 10)",
    )
    parser.add_argument(
        "--data",
        type=str,
        default=None,
        help="Path to empirical data directory",
    )
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="Sweep arrival rates and generate plots",
    )
    parser.add_argument(
        "--save", action="store_true", help="Save predictions to results/"
    )
    parser.add_argument(
        "--replicas",
        type=str,
        default=None,
        help="JSON string of per-service replica counts",
    )
    args = parser.parse_args()

    replicas_dict = {}
    if args.replicas:
        try:
            replicas_dict = json.loads(args.replicas)
        except json.JSONDecodeError as e:
            print(f"Error parsing --replicas JSON: {e}")
            sys.exit(1)

    # Load parameters
    if args.data:
        print(f"Loading empirical data from: {args.data}")
        service_times, routing_matrix = load_empirical_data(args.data)
    else:
        print("Using default (estimated) parameters")
        service_times = get_default_service_times()
        routing_matrix = get_default_routing_matrix()

    # Run analysis
    results = run_analysis(service_times, routing_matrix, args.rate, replicas_dict)

    # Save results
    if args.save:
        save_results(results, replicas=replicas_dict)
        # Also save parameters for API
        save_parameters(SERVICE_NAMES, service_times, routing_matrix)

    # Sweep arrival rates
    if args.sweep:
        print("\n" + "=" * 60)
        print("ARRIVAL RATE SWEEP ANALYSIS")
        print("=" * 60)
        sweep_arrival_rates(service_times, routing_matrix, replicas=replicas_dict)


if __name__ == "__main__":
    main()
