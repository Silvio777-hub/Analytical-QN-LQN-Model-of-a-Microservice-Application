"""Refresh audited values in the canonical Word report without touching equations."""

import json
import math
import sys
import csv
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts" / "model"))
from analytics import load_model_parameters, solve_model, validation_metrics

from docx import Document


REPORT_PATH = PROJECT_ROOT / "SPEFinal.docx"
MEASUREMENTS_PATH = PROJECT_ROOT / "data" / "processed" / "multitier_empirical_measurements.csv"
METRICS_PATH = PROJECT_ROOT / "results" / "multitier_validation_metrics.json"
USL_PATH = PROJECT_ROOT / "results" / "usl_parameters.json"


def set_paragraph(document, index, text):
    paragraph = document.paragraphs[index]
    if paragraph._p.xpath(".//m:oMath") or paragraph._p.xpath(".//m:oMathPara"):
        raise ValueError(f"Refusing to replace paragraph {index}: it contains native OMML")
    paragraph.text = text


def replace_table(table, rows):
    expected_columns = len(rows[0])
    if len(table.columns) != expected_columns:
        raise ValueError(
            f"Table has {len(table.columns)} columns; expected {expected_columns}"
        )
    while len(table.rows) > len(rows):
        table._tbl.remove(table.rows[-1]._tr)
    while len(table.rows) < len(rows):
        table.add_row()
    for row_index, values in enumerate(rows):
        for column_index, value in enumerate(values):
            table.cell(row_index, column_index).text = str(value)


def set_formula_matrix(table, metrics):
    rows = [
        ["ID", "Formula Name", "Mathematical Expression (LaTeX)", "Report Application"],
        ["Eq (1)", "M/M/1 Residence Time", r"R_i = \frac{S_i}{1-\rho_i}", "Frontend at 10 req/s: 23.27 ms centre response."],
        ["Eq (2)", "Little's Law Queue Population", r"N_i = \lambda_i R_i = \frac{\rho_i}{1-\rho_i}", "Frontend at 10 req/s: 0.233 requests in the centre."],
        ["Eq (3)", "Visit-Weighted System Response", r"R_{\mathrm{sys}} = \sum_{i=1}^{K} V_i R_i", "Canonical 11-centre weighted response at 10 req/s: 27.90 ms."],
        ["Eq (4)", "LQN Exclusive-Demand Decomposition", r"S_i = D_{\mathrm{parent},i} - \sum_{j\in Children(i)}D_{\mathrm{child},j}", "Separates a parent span from its child spans; model inputs are in the canonical parameter file."],
        ["Eq (5)", "Traffic Balance Equation", r"\boldsymbol{\lambda} = (\mathbf{I}-\mathbf{P}^{T})^{-1}\boldsymbol{\lambda}_{\mathrm{ext}}", "Solved for the 11-centre routing matrix."],
        ["Eq (6)", "Visit Ratio", r"V_i = \frac{\lambda_i}{\lambda_0}", "ProductCatalogService: 6.369 / 10 = 0.6369 visits per external request."],
        ["Eq (7)", "Total Service Demand per Transaction", r"D_i = V_i S_i", "Frontend demand: 18.88 ms; largest canonical service demand."],
        ["Eq (8)", "Single-Replica Saturation Bound", r"\lambda_{\mathrm{sat}} = \frac{1}{\max_i(D_i)}", "Canonical model estimate: 52.97 req/s; not measured throughput."],
        ["Eq (9)", "Sensitivity Derivative", r"\frac{\partial R_{\mathrm{sys}}}{\partial S_i} = \frac{V_i}{(1-\rho_i)^2}", "Frontend sensitivity at 10 req/s: approximately 1.5197 ms/ms."],
        ["Eq (10)", "Erlang-C Delay Probability", r"C(c,a)=\frac{\frac{a^c}{c!(1-a/c)}}{\sum_{k=0}^{c-1}\frac{a^k}{k!}+\frac{a^c}{c!(1-a/c)}}", "Used for the illustrative multi-server Frontend response calculation."],
        ["Eq (11)", "M/M/c Residence Time", r"R(c)=S+\frac{C(c,a)S}{c(1-a/c)}", "Frontend replicas modelled at 10 req/s; c=3 gives approximately 18.89 ms."],
        ["Eq (12)", "USL Capacity", r"X(N)=\frac{N X_1}{1+\sigma(N-1)+\kappa N(N-1)}", "With illustrative coefficients, c=3 estimates 148.75 req/s saturation capacity."],
        ["Eq (13)", "USL Scaling Efficiency", r"\eta(N)=\frac{X(N)}{N X_1}", "At c=3, estimated USL efficiency is 93.6%; coefficients are not fitted to this run."],
        ["A.14", "Multi-Tier Validation (WMAPE)", r"\mathrm{WMAPE}=\frac{\sum |R_{\mathrm{pred}}-R_{\mathrm{obs}}|}{\sum R_{\mathrm{obs}}}\times100\%", f"WMAPE {metrics['wmape_percent']:.2f}%; MAPE {metrics['mape_percent']:.2f}%; R² {metrics['r2']:.4f}."],
        ["A.15", "Empirical Workload Tiers", r"n=4", "Configured target rates: 2, 5, 8 and 10 req/s."],
        ["A.16", "Canonical Input Provenance", "10 trace-derived service-time inputs; Redis uses a configured 2 ms baseline.", "The Redis baseline is not trace-measured."],
        ["A.17", "Historical Container Digests", "Unavailable", "No running containers were available during the audit; historical image digests cannot be reconstructed."],
    ]
    replace_table(table, rows)


def main():
    if not REPORT_PATH.exists():
        raise FileNotFoundError(f"Canonical report not found: {REPORT_PATH}")

    model = load_model_parameters()
    baseline = solve_model(model, 10.0)
    with MEASUREMENTS_PATH.open(encoding="utf-8", newline="") as file:
        measurements = list(csv.DictReader(file))
    if len(measurements) != 4:
        raise ValueError(f"Expected four multi-tier rows, found {len(measurements)}")

    observed = [float(row["empirical_mean_rt_ms"]) for row in measurements]
    predicted = []
    for row in measurements:
        exact_prediction = solve_model(model, float(row["target_rps"])).system_response_time * 1000
        recorded_prediction = float(row["model_predicted_rt_ms"])
        if not math.isclose(exact_prediction, recorded_prediction, abs_tol=0.005):
            raise ValueError(f"CSV prediction for {row['target_rps']} req/s is stale")
        predicted.append(recorded_prediction)
    metrics = validation_metrics(observed, predicted)
    with METRICS_PATH.open(encoding="utf-8") as file:
        recorded_metrics = json.load(file)
    for key, value in metrics.items():
        if not math.isclose(value, float(recorded_metrics[key]), rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(f"Recorded {key} does not match the canonical recomputation")

    with USL_PATH.open(encoding="utf-8") as file:
        usl = json.load(file)

    document = Document(REPORT_PATH)
    omml_before = len(document.element.body.xpath(".//m:oMath")) + len(
        document.element.body.xpath(".//m:oMathPara")
    )
    expected_omml = 14
    if omml_before != expected_omml:
        raise ValueError(f"Expected {expected_omml} native OMML objects, found {omml_before}")

    replacements = {
        3: "Authors: Essa Janneh | Opoka JM Silvio\nDate: Not recorded",
        6: (
            f"This report presents an analytical 11-centre open queueing network model of the "
            f"Google Online Boutique. At 10 req/s, the canonical model estimates a visit-weighted "
            f"system response of {baseline.system_response_time * 1000:.2f} ms; the Frontend "
            f"centre response is {baseline.mean_response_times[0] * 1000:.2f} ms. The separate "
            f"four-tier measurement run has WMAPE {metrics['wmape_percent']:.2f}% and R² "
            f"{metrics['r2']:.4f}, so it does not demonstrate close model validation. Ten "
            f"service-time inputs are trace-derived; Redis uses a configured 2 ms baseline. "
            f"The three-replica USL scenario estimates {usl['scaling_sweep'][2]['saturation_capacity_rps']:.2f} "
            f"req/s using illustrative, non-fitted coefficients."
        ),
        29: (
            f"The canonical model uses the checked-in 11-service parameter set. At a nominal "
            f"10 req/s it predicts a {baseline.system_response_time * 1000:.2f} ms "
            f"visit-weighted response metric. The separate multi-tier run has a WMAPE of "
            f"{metrics['wmape_percent']:.2f}%; the available data show substantial divergence "
            f"but do not establish its cause."
        ),
        31: "The Frontend has the largest visit-weighted service demand in the canonical model: 18.88 ms per external request. The model's saturation estimate is theoretical and should not be represented as observed throughput.",
        32: "Bottleneck and sensitivity: At 10 req/s the model estimates Frontend utilization of 18.88%. Its demand is 13.43 times the next-largest centre demand, CartService at approximately 1.406 ms. These are model-derived priorities, not measured production guarantees.",
        33: f"The checked-in multi-tier run reports mean response times of 354.16, 996.78, 856.99 and 2,887.90 ms at target rates of 2, 5, 8 and 10 req/s. Its WMAPE is {metrics['wmape_percent']:.2f}%. The available measurements do not identify a causal explanation for the gap.",
        34: f"Illustrative Frontend scaling scenario: the USL analysis estimates 148.75 req/s saturation capacity at three replicas, with 93.6% USL efficiency. These estimates depend on illustrative coefficients and do not establish c=3 as an operational optimum.",
        41: "Queueing-network results provide fast analytical estimates under the stated assumptions. The checked-in multi-tier measurements are reported separately and show substantial divergence from the canonical model; all replica and HPA results in this report are model estimates.",
        62: f"At λ₀ = 10 req/s, the canonical 11-centre MVA solver gives a visit-weighted system response of {baseline.system_response_time * 1000:.2f} ms. This metric is not a client wall-clock latency prediction for synchronous fan-out.",
        71: "The Frontend service-time input is 18.88 ms in the canonical parameter set. The available report artifacts do not provide verified gross-span and child-wait measurements for deriving an independent LQN calibration.",
        76: "The study models the Google Online Boutique benchmark using the canonical queueing-network parameters and separately records a four-tier Docker measurement run. Collection-date and historical container-image digest evidence are unavailable in the checked-in artifacts. Redis is assigned a configured 2.0 ms baseline.",
        83: "The analytical model uses the canonical service-time and routing inputs in scripts/model/queueing_network_parameters.json. Their provenance is described separately from the multi-tier response-time measurements.",
        90: "In the canonical routing matrix, Frontend outgoing probabilities sum to 1.0. CartService routes 0.95 to Redis; RecommendationService routes 1.0 to ProductCatalogService; CheckoutService outgoing probabilities sum to 1.0. Rows below one allow a request to exit after service.",
        91: "At λ₀ = 10 req/s, the canonical traffic solution gives λ_Frontend = 10.0 req/s and λ_ProductCatalog = 6.369 req/s; the corresponding ProductCatalog visit ratio is 0.6369.",
        97: "ProductCatalogService: λ_i = 6.369 req/s and λ₀ = 10.0 req/s, so V_i = 0.6369 visits per external request.",
        102: "At λ₀ = 10 req/s: Frontend demand is 18.88 ms; CartService demand is approximately 1.406 ms; ProductCatalog demand is approximately 0.207 ms.",
        104: "The Frontend has the highest visit-weighted demand in the canonical model (18.88 ms), followed by CartService (approximately 1.406 ms). These inputs identify the model bottleneck but do not validate the measured Docker run.",
        106: "Percentiles are descriptive summaries of the recorded trace data. The canonical queueing model uses the mean service-time inputs; Redis uses the configured 2 ms baseline.",
        107: "Ten microservice service-time inputs are trace-derived in the checked-in model data. Redis is assigned a configured 2.0 ms baseline rather than a trace-measured service time. Collection-date metadata is unavailable.",
        116: "Maximum demand D_max: 18.88 ms per request at the Frontend in the canonical single-replica model.",
        117: "Second-largest canonical demand: approximately 1.406 ms at CartService.",
        118: "Demand ratio: 18.88 / 1.406 ≈ 13.43.",
        119: "At 10 req/s, modeled Frontend utilization is 18.88%; modeled CartService utilization is approximately 1.41%.",
        120: "The Frontend is the largest-demand centre in the current canonical model. The observed multi-tier run has substantial prediction error, so these results are analytical capacity estimates rather than a validated deployment forecast.",
        124: f"Across target rates of 2, 5, 8 and 10 req/s, the canonical model predicts {predicted[0]:.2f}, {predicted[1]:.2f}, {predicted[2]:.2f} and {predicted[3]:.2f} ms. The observed means are 354.16, 996.78, 856.99 and 2,887.90 ms. Aggregate WMAPE is {metrics['wmape_percent']:.2f}%, MAPE is {metrics['mape_percent']:.2f}%, and R² is {metrics['r2']:.4f}.",
        125: "The measurements show substantial disagreement with the analytical model and achieved throughput below every configured target. The checked-in evidence does not establish whether the difference is caused by host contention, instrumentation, workload shape, or other factors.",
        126: f"Four target-rate observations are available. Recomputed metrics are WMAPE {metrics['wmape_percent']:.2f}%, MAPE {metrics['mape_percent']:.2f}%, MAE {metrics['mae_ms']:.3f} ms, RMSE {metrics['rmse_ms']:.3f} ms, and R² {metrics['r2']:.4f}.",
        128: "The observed mean at 8 req/s is lower than the observed mean at 5 req/s, while reported success rates also vary. No causal explanation for this non-monotonic observation is established by the available data.",
        139: "For c = 3 and offered load a = 0.1888 Erlangs, the Erlang-C model estimates a queueing probability of approximately 0.10%.",
        140: "At λ₀ = 10 req/s with c = 3 Frontend replicas, the M/M/c Frontend-centre response estimate is approximately 18.89 ms. This is a centre-level model result, not a measured end-to-end latency.",
        141: "For N = 3 replicas, the USL with illustrative coefficients σ = 0.0248 and κ = 0.0031 estimates X(3) = 148.75 req/s, a 2.81× expansion over the single-replica estimate. These coefficients are not empirically fitted to the checked-in multi-tier run.",
        142: "At N = 3, modeled USL efficiency is 93.6%; at N = 6 it is 82.2%. These are scenario calculations, not a Kubernetes scaling experiment.",
        156: f"Limitations: the four-tier run has WMAPE {metrics['wmape_percent']:.2f}% and R² {metrics['r2']:.4f}; achieved throughput is below configured load at every tier; Redis uses a configured 2 ms baseline; USL coefficients are illustrative rather than fitted; and collection-date and historical image-digest evidence are unavailable. These limitations preclude attributing the prediction gap to a single cause or claiming production-level validation.",
        158: f"The canonical model identifies the Frontend as the largest-demand centre and estimates single-replica saturation at 52.97 req/s. The separate measured run diverges substantially (WMAPE {metrics['wmape_percent']:.2f}%). Replica scaling, USL, and HPA results should therefore be interpreted as analytical scenarios pending a controlled validation run.",
        159: "Use the model sensitivity results to prioritize Frontend and high-visit services for further measurement; verify any latency benefit with a controlled workload and the same workload definition.",
        160: "Treat c = 3 as an illustrative USL scenario, not an operational recommendation. Its modeled saturation capacity is 148.75 req/s at 93.6% USL efficiency under the stated coefficients.",
        161: "Model-derived HPA policy (not deployed or cold-start validated):",
        163: "Validate OpenTelemetry context propagation and service-level coverage in a controlled run; this report does not claim complete trace coverage.",
        182: "This appendix summarizes the checked-in multi-tier measurements and the separately calculated HPA policy. The two analyses use distinct inputs and assumptions.",
        183: "C.1 Multi-Tier Measurement Run",
        184: "The checked-in dataset contains four configured target rates (2, 5, 8 and 10 req/s), with observed throughput, response times and success rates. Collection-date metadata is not recorded.",
        185: f"Table 8.1 compares measured means with canonical model predictions. Recomputed WMAPE is {metrics['wmape_percent']:.2f}%, MAPE is {metrics['mape_percent']:.2f}%, and R² is {metrics['r2']:.4f}. The measurements do not establish a specific cause for the divergence.",
        188: "Figure 8.1 summarizes the canonical model estimates and the four checked-in measurement points. The observed throughput is below target at every tier; the cause of the gap is not inferred.",
        191: "The HPA calculation uses a 250 ms operational target and a 500 ms hard limit for the Frontend-centre M/M/1 response approximation, with a 2% utilization margin. It does not model pod startup time or guarantee a cold-start safety margin.",
        195: "Figure 8.2 shows the modeled Frontend CPU trigger (90.6%), the 250 ms operational target and 500 ms hard limit. The c = 3 cost-capacity scenario is illustrative; it is not identified as Pareto-optimal.",
    }
    for index, text in replacements.items():
        set_paragraph(document, index, text)

    # Update data-derived tables from the same inputs used by the analytical scripts.
    visit_ratios = baseline.visit_ratios
    demands_ms = visit_ratios * model["service_times"] * 1000
    sorted_indices = sorted(range(len(model["service_names"])), key=lambda i: demands_ms[i], reverse=True)
    demand_rows = [[
        "Microservice", "Visit Ratio V_i", "S_i (ms)", "Demand D_i (ms)",
        "CPU Load @ 10 req/s", "Mean Queue N_i", "Bottleneck Rank",
    ]]
    for rank, i in enumerate(sorted_indices, start=1):
        name = "Redis State Store" if model["service_names"][i] == "Redis" else model["service_names"][i]
        demand_rows.append([
            name, f"{visit_ratios[i]:.4f}", f"{model['service_times'][i] * 1000:.3f}",
            f"{demands_ms[i]:.3f}", f"{baseline.utilizations[i] * 100:.2f}%",
            f"{baseline.mean_queue_lengths[i]:.4f}", str(rank),
        ])
    replace_table(document.tables[4], demand_rows)
    document.tables[2].cell(1, 2).text = "Configured multi-tier targets: 2-10 req/s"

    provenance = [
        "Jaeger traces (2,386 samples; date unavailable)",
        "Jaeger traces (1,574 samples; date unavailable)",
        "Jaeger traces (564 samples; date unavailable)",
        "Jaeger traces (221 samples; date unavailable)",
        "Jaeger traces (404 samples; date unavailable)",
        "Jaeger traces (79 samples; date unavailable)",
        "Jaeger traces (992 samples; date unavailable)",
        "Jaeger traces (131 samples; date unavailable)",
        "Jaeger traces (96 samples; date unavailable)",
        "Jaeger traces (95 samples; date unavailable)",
        "Configured 2 ms baseline; not trace-measured",
    ]
    for row_index, source in enumerate(provenance, start=1):
        document.tables[5].cell(row_index, 6).text = source

    validation_rows = [[
        "Target (req/s)", "Observed mean (ms)", "Model predicted (ms)",
        "Absolute percentage error", "Measured throughput (req/s)", "Success rate",
    ]]
    for row, observed_rt, predicted_rt in zip(measurements, observed, predicted):
        validation_rows.append([
            f"{float(row['target_rps']):.1f}", f"{observed_rt:.2f}", f"{predicted_rt:.2f}",
            f"{abs(predicted_rt - observed_rt) / observed_rt * 100:.2f}%",
            f"{float(row['empirical_throughput']):.3f}", f"{float(row['success_rate']) * 100:.1f}%",
        ])
    validation_rows.append([
        "Summary", "—", "—", f"WMAPE {metrics['wmape_percent']:.2f}%",
        f"MAE {metrics['mae_ms']:.3f} ms", f"R² {metrics['r2']:.4f}",
    ])
    replace_table(document.tables[6], validation_rows)

    scaling_rows = [[
        "Replicas", "USL saturation capacity", "Weighted QN RT @ 10 req/s",
        "RT reduction vs c=1", "Capacity gain", "USL efficiency", "Basis", "Interpretation",
    ]]
    base_latency = float(usl["scaling_sweep"][0]["system_response_time_ms"])
    for item in usl["scaling_sweep"][:6]:
        reduction = (1 - item["system_response_time_ms"] / base_latency) * 100
        scaling_rows.append([
            str(item["replicas"]), f"{item['saturation_capacity_rps']:.2f} req/s",
            f"{item['system_response_time_ms']:.1f} ms", f"{reduction:.1f}%",
            f"{item['relative_capacity']:.2f}x", f"{item['efficiency_percent']:.1f}%",
            "Illustrative USL coefficients", "Model scenario; not measured",
        ])
    replace_table(document.tables[7], scaling_rows)

    formula_metrics = metrics
    set_formula_matrix(document.tables[10], formula_metrics)

    summary_rows = [
        ["System Parameter / Metric", "Model / Measurement Value", "Scope and Interpretation"],
        ["Total Modelled Service Centres", "11", "Open QN parameter set."],
        ["Frontend Service Time", "18.880 ms", "Canonical model input; not a measured wall-clock response."],
        ["Second-Largest Centre Demand", "1.406 ms (CartService)", "Visit-weighted model demand at the configured load."],
        ["Single-Replica Saturation", "52.97 req/s", "Theoretical canonical model estimate; not measured throughput."],
        ["Nominal Arrival Rate", "10 req/s", "Model evaluation point."],
        ["Frontend HPA Targets", "250 ms operational; 500 ms hard", "Analytical centre-level response approximation."],
        ["Multi-Tier Validation", f"WMAPE {metrics['wmape_percent']:.2f}%; R² {metrics['r2']:.4f}", "Four paired observations; substantial divergence."],
        ["Three-Replica USL Scenario", "148.75 req/s; 93.6% efficiency", "Illustrative USL coefficients, not a fitted model."],
        ["Historical Docker Image Digests", "Unavailable", "No running containers during audit; history cannot be reconstructed."],
        ["10 req/s Measured Run", "4.823 req/s; 72.3% success", "Observed values from the checked-in multi-tier CSV."],
    ]
    replace_table(document.tables[11], summary_rows)

    appendix_rows = [[
        "Target (req/s)", "Observed throughput (req/s)", "Success rate",
        "Observed mean RT (ms)", "Observed P95 RT (ms)", "Model RT (ms)", "Model - observed (ms)",
    ]]
    for row, observed_rt, predicted_rt in zip(measurements, observed, predicted):
        appendix_rows.append([
            f"{float(row['target_rps']):.1f}", f"{float(row['empirical_throughput']):.3f}",
            f"{float(row['success_rate']) * 100:.1f}%", f"{observed_rt:.2f}",
            f"{float(row['empirical_p95_rt_ms']):.2f}", f"{predicted_rt:.2f}",
            f"{predicted_rt - observed_rt:.2f}",
        ])
    replace_table(document.tables[12], appendix_rows)

    policy = json.loads((PROJECT_ROOT / "data" / "processed" / "hpa_scaling_policy.json").read_text(encoding="utf-8"))
    hpa = policy["hpa_policy"]
    three_replicas = policy["replica_capacity_tradeoffs"][2]
    hpa_rows = [
        ["Recommended Frontend CPU Target", f"{hpa['recommended_hpa_cpu_percent']:.1f}% (2% margin below modeled operational limit)"],
        ["Per-Pod Scale-Up Trigger", f"{hpa['scale_up_trigger_rps_per_pod']:.2f} req/s"],
        ["Per-Pod 500 ms Model Boundary", f"{hpa['saturation_cliff_rps_per_pod']:.2f} req/s"],
        ["Illustrative c=3 Scenario", f"{three_replicas['sla_capacity_500ms_rps']:.2f} req/s at ${three_replicas['monthly_cost_usd']:.2f}/month"],
    ]
    replace_table(document.tables[13], hpa_rows)

    figure_replacements = {
        78: "figure1_reconstructed_call_graph.png",
        80: "figure2_lqn_three_tier_architecture.png",
        121: "figure3_utilisation_spectrum.png",
        129: "figure4_predictions_vs_measurements.png",
        131: "figure5_hockey_stick_knee_curve.png",
        144: "figure6_multi_replica_scaling.png",
        152: "figure7_sensitivity_tornado.png",
        187: "multitier_empirical_validation.png",
        194: "hpa_cost_optimization.png",
    }
    figure_dir = PROJECT_ROOT / "results" / "figures"
    expected_image_blobs = {}
    for paragraph_index, figure_name in figure_replacements.items():
        blips = document.paragraphs[paragraph_index]._p.xpath(".//a:blip")
        if len(blips) != 1:
            raise ValueError(f"Expected one embedded image in paragraph {paragraph_index}")
        relationship_id = blips[0].get(
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
        )
        image_part = document.part.related_parts[relationship_id]
        image_path = figure_dir / figure_name
        image_blob = image_path.read_bytes()
        image_part._blob = image_blob
        expected_image_blobs[relationship_id] = image_blob

    document.save(REPORT_PATH)
    saved = Document(REPORT_PATH)
    omml_after = len(saved.element.body.xpath(".//m:oMath")) + len(
        saved.element.body.xpath(".//m:oMathPara")
    )
    if omml_after != omml_before:
        raise ValueError(f"Native OMML object count changed: {omml_before} -> {omml_after}")
    for relationship_id, image_blob in expected_image_blobs.items():
        if saved.part.related_parts[relationship_id].blob != image_blob:
            raise ValueError(f"Failed to replace embedded image {relationship_id}")
    print(
        f"Updated {REPORT_PATH}; preserved {omml_after} native OMML objects and "
        f"refreshed {len(expected_image_blobs)} embedded figures."
    )


if __name__ == "__main__":
    main()
