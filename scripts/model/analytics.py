"""Shared model-loading and validation helpers for reproducible analyses."""

import json
from pathlib import Path

import numpy as np

try:
    from .mva_solver import OpenNetworkMVASolver, ServiceCentre
except ImportError:
    from mva_solver import OpenNetworkMVASolver, ServiceCentre

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PARAMETERS_PATH = PROJECT_ROOT / "scripts" / "model" / "queueing_network_parameters.json"


def load_model_parameters(path=PARAMETERS_PATH):
    with open(path, encoding="utf-8") as file:
        parameters = json.load(file)

    names = parameters["service_names"]
    service_times = np.asarray(parameters["service_times"], dtype=float)
    routing = np.asarray(parameters["routing_matrix"], dtype=float)
    servers = parameters.get("num_servers", [1] * len(names))

    if service_times.shape != (len(names),):
        raise ValueError("service_times must contain one value per service")
    if routing.shape != (len(names), len(names)):
        raise ValueError("routing_matrix must be square and match service_names")
    if len(servers) != len(names) or any(
        not isinstance(count, int) or count < 1 for count in servers
    ):
        raise ValueError("num_servers must contain a positive count per service")
    if np.any(service_times <= 0) or not np.all(np.isfinite(service_times)):
        raise ValueError("service_times must be finite and positive")
    if np.any(routing < 0) or not np.all(np.isfinite(routing)):
        raise ValueError("routing probabilities must be finite and nonnegative")
    if max(abs(np.linalg.eigvals(routing))) >= 1:
        raise ValueError("routing matrix must describe a transient open network")

    return {
        "service_names": names,
        "service_times": service_times,
        "routing_matrix": routing,
        "num_servers": [int(count) for count in servers],
    }


def solve_model(parameters, arrival_rate, frontend_replicas=1):
    if not np.isfinite(arrival_rate) or arrival_rate <= 0:
        raise ValueError("arrival_rate must be finite and positive")
    if frontend_replicas < 1:
        raise ValueError("frontend_replicas must be positive")

    centres = [
        ServiceCentre(
            name=name,
            service_time=float(service_time),
            num_servers=frontend_replicas if index == 0 else parameters["num_servers"][index],
        )
        for index, (name, service_time) in enumerate(
            zip(parameters["service_names"], parameters["service_times"])
        )
    ]
    external = np.zeros(len(centres), dtype=float)
    external[0] = arrival_rate
    return OpenNetworkMVASolver(
        centres, parameters["routing_matrix"], external
    ).solve()


def validation_metrics(observed, predicted):
    observed = np.asarray(observed, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    if observed.shape != predicted.shape or observed.size == 0:
        raise ValueError("observed and predicted values must have the same nonempty shape")
    if not np.all(np.isfinite(observed)) or not np.all(np.isfinite(predicted)):
        raise ValueError("observed and predicted values must be finite")
    if np.any(observed <= 0):
        raise ValueError("observed values must be positive")

    errors = predicted - observed
    return {
        "mape_percent": float(np.mean(np.abs(errors / observed)) * 100),
        "wmape_percent": float(np.sum(np.abs(errors)) / np.sum(observed) * 100),
        "mae_ms": float(np.mean(np.abs(errors))),
        "rmse_ms": float(np.sqrt(np.mean(errors**2))),
        "r2": float(1 - np.sum(errors**2) / np.sum((observed - np.mean(observed)) ** 2)),
    }
