import os
import sys

import numpy as np
import pytest

# Add the scripts/model directory to the python path to import the solver
sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts", "model")),
)

from mva_solver import OpenNetworkMVASolver, ServiceCentre


def test_mm1_single_node():
    """Test a basic M/M/1 queue with known analytical results."""
    # Arrival rate = 10 req/s, Service time = 0.05 s
    # Utilization rho = 10 * 0.05 = 0.5
    # Response time R = 0.05 / (1 - 0.5) = 0.1 s
    centres = [ServiceCentre("NodeA", service_time=0.05, num_servers=1)]
    routing = np.array([[0.0]])
    arrivals = np.array([10.0])

    solver = OpenNetworkMVASolver(centres, routing, arrivals)
    results = solver.solve()

    assert np.isclose(results.utilizations[0], 0.5), "Utilization calculation failed"
    assert np.isclose(
        results.mean_response_times[0], 0.1
    ), "Response time calculation failed"
    assert np.isclose(results.system_throughput, 10.0), "Throughput calculation failed"


def test_mmc_multi_server_stability():
    """Test M/M/c Erlang-C solver with large number of servers to ensure it does not overflow."""
    arrival_rate = 100.0
    service_time = 0.5
    num_servers = 100
    offered_load = arrival_rate * service_time
    expected_utilization = offered_load / num_servers

    # Offered load is 50 Erlangs; per-server utilization is 0.5.
    # An unstable math.factorial implementation would crash here.
    centres = [
        ServiceCentre(
            "NodeA", service_time=service_time, num_servers=num_servers
        )
    ]
    routing = np.array([[0.0]])
    arrivals = np.array([arrival_rate])

    solver = OpenNetworkMVASolver(centres, routing, arrivals)
    results = solver.solve()

    assert np.isclose(results.utilizations[0], expected_utilization)

    # Since c=100 and offered load is 50, queueing probability is very small,
    # so the response time should essentially be equal to the pure service time.
    assert np.isclose(results.mean_response_times[0], 0.5, atol=0.01)


def test_queueing_network_replica_overrides_set_per_centre_servers():
    import queueing_network

    service_times = queueing_network.get_default_service_times()
    routing = queueing_network.get_default_routing_matrix()
    solver = queueing_network.build_model(
        service_times, routing, arrival_rate=100.0, replicas={"Frontend": 3}
    )

    assert solver.centres[0].num_servers == 3
    results = solver.solve()
    assert np.isclose(results.utilizations[0], 100.0 * service_times[0] / 3)


def test_closed_loop_detection():
    """Test that a fully closed routing loop with no exits raises a ValueError."""
    centres = [
        ServiceCentre("NodeA", service_time=0.1),
        ServiceCentre("NodeB", service_time=0.1),
    ]
    routing = np.array(
        [
            [0.0, 1.0],  # NodeA routes 100% to NodeB
            [1.0, 0.0],  # NodeB routes 100% to NodeA
        ]
    )
    arrivals = np.array([10.0, 0.0])

    solver = OpenNetworkMVASolver(centres, routing, arrivals)

    with pytest.raises(ValueError, match="fully closed network"):
        solver.solve()


def test_textbook_example_visit_ratios():
    """Test visit ratio and arrival rate formulations against known textbook mathematics."""
    centres = [
        ServiceCentre("N0", 0.04),
        ServiceCentre("N1", 0.06),
        ServiceCentre("N2", 0.03),
    ]
    routing = np.array(
        [
            [0.0, 0.5, 0.0],  # N0 -> N1 (50%), Exit (50%)
            [0.0, 0.0, 0.8],  # N1 -> N2 (80%), Exit (20%)
            [0.3, 0.0, 0.0],  # N2 -> N0 (30%), Exit (70%)
        ]
    )
    external = np.array([10.0, 0.0, 0.0])  # 10 req/s enter N0

    solver = OpenNetworkMVASolver(centres, routing, external)
    results = solver.solve()

    # Expected analytical arrival rates
    expected_lambda0 = 10.0 / 0.88
    expected_lambda1 = 0.5 * expected_lambda0
    expected_lambda2 = 0.4 * expected_lambda0

    assert np.isclose(results.arrival_rates[0], expected_lambda0)
    assert np.isclose(results.arrival_rates[1], expected_lambda1)
    assert np.isclose(results.arrival_rates[2], expected_lambda2)


def test_mg1_pollaczek_khinchine_formula():
    """Test Pollaczek-Khinchine M/G/1 variance and tail latency formulations."""
    import mg1_variance_analyzer

    load_empirical_variances = mg1_variance_analyzer.load_empirical_variances
    solve_mg1_network = mg1_variance_analyzer.solve_mg1_network

    variances = load_empirical_variances()
    sol = solve_mg1_network(5.0, variances)

    # 1. Variance penalty must inflate M/G/1 response time over M/M/1
    assert sol["system_rt_mg1_ms"] > sol["system_rt_mm1_ms"], "M/G/1 RT must exceed M/M/1 when C_v > 1"
    assert sol["mg1_vs_mm1_gap_ms"] > 0, "Variance gap must be positive"

    # 2. Frontend tail latency ordering: p50 < p90 < p95 < p99
    fe = sol["nodes"][0]
    assert fe["service"] == "Frontend"
    assert fe["p50_ms"] < fe["p90_ms"] < fe["p95_ms"] < fe["p99_ms"], "Tail latencies must be strictly monotonically increasing"
    assert fe["pk_variance_penalty"] > 1.0, "Frontend P-K variance penalty must exceed 1.0"

    servers = [2, *mg1_variance_analyzer.NUM_SERVERS[1:]]
    multi_server = solve_mg1_network(5.0, variances, num_servers=servers)
    expected_frontend_utilization = (
        5.0
        * mg1_variance_analyzer.VISIT_RATIOS[0]
        * mg1_variance_analyzer.CANONICAL_DEMANDS[0]
        / servers[0]
    )
    assert multi_server["nodes"][0]["num_servers"] == 2
    assert np.isclose(
        multi_server["nodes"][0]["utilization"],
        expected_frontend_utilization,
        atol=5e-5,
    )
