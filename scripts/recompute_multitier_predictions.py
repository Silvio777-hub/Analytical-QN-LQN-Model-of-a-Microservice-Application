"""Recompute model predictions and fit metrics for the empirical workload tiers."""

import csv
import json
from pathlib import Path

from model.analytics import (
    PARAMETERS_PATH,
    PROJECT_ROOT,
    load_model_parameters,
    solve_model,
    validation_metrics,
)

MEASUREMENTS_PATH = PROJECT_ROOT / "data" / "processed" / "multitier_empirical_measurements.csv"
METRICS_PATH = PROJECT_ROOT / "results" / "multitier_validation_metrics.json"


def recompute():
    parameters = load_model_parameters()
    with open(MEASUREMENTS_PATH, newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
        fieldnames = list(rows[0].keys()) if rows else []
    if not rows or "target_rps" not in fieldnames or "empirical_mean_rt_ms" not in fieldnames:
        raise ValueError(f"{MEASUREMENTS_PATH} has no valid workload measurement rows")

    observed = []
    predicted = []
    for row in rows:
        arrival_rate = float(row["target_rps"])
        observed.append(float(row["empirical_mean_rt_ms"]))
        prediction = solve_model(parameters, arrival_rate).system_response_time * 1000
        row["model_predicted_rt_ms"] = f"{prediction:.2f}"
        predicted.append(float(row["model_predicted_rt_ms"]))

    metrics = validation_metrics(observed, predicted)
    with open(MEASUREMENTS_PATH, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    result = {
        "model_parameters": str(PARAMETERS_PATH.relative_to(PROJECT_ROOT)),
        "measurement_data": str(MEASUREMENTS_PATH.relative_to(PROJECT_ROOT)),
        "predictions": [
            {
                "target_rps": float(row["target_rps"]),
                "observed_mean_rt_ms": float(row["empirical_mean_rt_ms"]),
                "model_predicted_rt_ms": float(row["model_predicted_rt_ms"]),
            }
            for row in rows
        ],
        **metrics,
    }
    METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(METRICS_PATH, "w", encoding="utf-8") as file:
        json.dump(result, file, indent=2)
        file.write("\n")

    return result


if __name__ == "__main__":
    print(json.dumps(recompute(), indent=2))
