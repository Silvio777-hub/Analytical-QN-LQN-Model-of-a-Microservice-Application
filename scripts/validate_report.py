"""Recompute and verify the multi-tier values consumed by the reports."""

import csv
import json
import math
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts" / "model"))
from analytics import load_model_parameters, solve_model, validation_metrics


def assert_close(label, actual, expected, tolerance=1e-6):
    if not math.isclose(actual, expected, rel_tol=tolerance, abs_tol=tolerance):
        raise ValueError(f"{label} mismatch: computed {actual}, recorded {expected}")


def main():
    measurements_path = PROJECT_ROOT / "data" / "processed" / "multitier_empirical_measurements.csv"
    metrics_path = PROJECT_ROOT / "results" / "multitier_validation_metrics.json"
    report_path = PROJECT_ROOT / "docs" / "FINAL_REPORT.md"

    with measurements_path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        raise ValueError(f"No multi-tier measurements found in {measurements_path}")

    model = load_model_parameters()
    observed = []
    predicted = []
    for row in rows:
        observed_rt = float(row["empirical_mean_rt_ms"])
        predicted_rt = solve_model(model, float(row["target_rps"])).system_response_time * 1000
        recorded_prediction = float(row["model_predicted_rt_ms"])
        assert_close(
            f"prediction at {row['target_rps']} req/s",
            predicted_rt,
            recorded_prediction,
            tolerance=0.005,
        )
        observed.append(observed_rt)
        predicted.append(recorded_prediction)

    computed_metrics = validation_metrics(observed, predicted)
    with metrics_path.open(encoding="utf-8") as file:
        recorded_metrics = json.load(file)
    for key, value in computed_metrics.items():
        assert_close(key, value, float(recorded_metrics[key]), tolerance=1e-5)

    report = report_path.read_text(encoding="utf-8")
    for required_value in (
        f"{computed_metrics['wmape_percent']:.2f}%",
        f"{computed_metrics['mape_percent']:.2f}%",
        f"{computed_metrics['r2']:.4f}",
    ):
        if required_value not in report:
            raise ValueError(f"Report {report_path} does not contain recomputed value {required_value}")

    print(f"Verified {len(rows)} multi-tier predictions against the canonical model.")
    for key, value in computed_metrics.items():
        print(f"{key}: {value:.6f}")


if __name__ == "__main__":
    main()
