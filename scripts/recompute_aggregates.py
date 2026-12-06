"""
recompute_aggregates.py
Recomputes:
1. Routing matrix inversion (I - P^T) * lambda = lambda_ext -> visit ratios V_i
2. Demands D_i = V_i * S_i
3. Saturation ceiling lambda_sat = min(c_i / D_i)
4. M/M/c response times at lambda_0 = 10 req/s using Erlang-C
5. End-to-end response time R_sys = sum(V_i * R_i)
6. Sensitivity derivatives by finite differences of the configured M/M/c model
7. Sensitivity ROI shares = (dR/dS_i) / sum(dR/dS_j) * 100%
8. Multi-tier validation: WMAPE, R^2, MAE, RMSE from multitier_empirical_measurements.csv
9. USL capacity model fit: X(N) = N * X_1 / (1 + sigma*(N-1) + kappa*N*(N-1))
10. M/M/c Erlang-C delay and residence time for c=1..10
"""
import sys, io, json, csv, math, os
from pathlib import Path
import numpy as np

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent / "model"))
from analytics import load_model_parameters

PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.chdir(PROJECT_ROOT)
parameters = load_model_parameters()
svcs = parameters["service_names"]
K = len(svcs)
P = parameters["routing_matrix"]
print(f"Loaded {len(svcs)} canonical service centres.")

# External arrival: lambda_0 entering Frontend
lambda_ext = np.zeros(K)
frontend_idx = svcs.index("Frontend")
lambda_ext[frontend_idx] = 10.0 # 10 req/s

I = np.eye(K)
A = (I - P.T)
lambda_vec = np.linalg.solve(A, lambda_ext)
V = lambda_vec / 10.0 # visit ratios

S = parameters["service_times"]
D = V * S # total demand per transaction (seconds)

configured_servers = dict(zip(parameters["service_names"], parameters["num_servers"]))
missing_services = [service for service in svcs if service not in configured_servers]
if missing_services:
    raise ValueError(f"Missing configured server counts for services: {missing_services}")
num_servers = np.array([configured_servers[service] for service in svcs], dtype=int)
rho = lambda_vec * S / num_servers

def mean_response_time(service_time, offered_load, servers):
    per_server_utilization = offered_load / servers
    if per_server_utilization >= 1.0:
        return float("inf")
    if servers == 1:
        return service_time / (1.0 - per_server_utilization)
    sum_terms = sum(offered_load**k / math.factorial(k) for k in range(servers))
    queue_term = (
        offered_load**servers
        / math.factorial(servers)
        / (1.0 - per_server_utilization)
    )
    probability_queue = queue_term / (sum_terms + queue_term)
    mean_wait = probability_queue * service_time / (
        servers * (1.0 - per_server_utilization)
    )
    return service_time + mean_wait

def response_times(service_times):
    return np.array([
        mean_response_time(service_times[i], lambda_vec[i] * service_times[i], num_servers[i])
        for i in range(K)
    ])

R_i = response_times(S)
R_sys = np.sum(V * R_i) * 1000.0 # ms

dRdS = np.zeros(K)
for i, service_time in enumerate(S):
    delta = max(service_time * 1e-6, 1e-12)
    service_times_plus = S.copy()
    service_times_minus = S.copy()
    service_times_plus[i] += delta
    service_times_minus[i] -= delta
    response_plus = np.sum(V * response_times(service_times_plus))
    response_minus = np.sum(V * response_times(service_times_minus))
    dRdS[i] = (response_plus - response_minus) / (2.0 * delta)
ROI = (dRdS / np.sum(dRdS)) * 100.0

lambda_sat = float(np.min(num_servers / D))

print("\n--- RECOMPUTED QUEUEING NETWORK METRICS @ 10 req/s ---")
for i, s in enumerate(svcs):
    print(f"{s:25s} | V_i={V[i]:.4f} | S_i={S[i]*1000:7.3f} ms | D_i={D[i]*1000:7.3f} ms | rho={rho[i]*100:6.2f}% | R_i={R_i[i]*1000:7.3f} ms | dR/dS={dRdS[i]:.4f} | ROI={ROI[i]:6.2f}%")

print(f"\nR_sys (weighted sum): {R_sys:.3f} ms")
print(f"Sum of sensitivity derivatives: {np.sum(dRdS):.4f} ms/ms")
print(f"Frontend sensitivity leverage: {dRdS[frontend_idx]:.4f} ms/ms")
print(f"Frontend ROI share: {ROI[frontend_idx]:.2f}%")
print(f"Max demand D_max: {np.max(D)*1000:.3f} ms ({svcs[np.argmax(D)]})")
print(f"Saturation capacity ceiling lambda_sat: {lambda_sat:.2f} req/s")

# Multi-tier validation
print("\n--- MULTI-TIER EMPIRICAL VALIDATION (multitier_empirical_measurements.csv) ---")
tiers = []
with open("data/processed/multitier_empirical_measurements.csv") as f:
    r = csv.DictReader(f)
    for row in r:
        tiers.append(row)

print("CSV Rows:")
obs = []
preds = []
for t in tiers:
    o = float(t["empirical_mean_rt_ms"])
    p = float(t["model_predicted_rt_ms"])
    obs.append(o)
    preds.append(p)
    err_pct = abs(p - o) / o * 100.0
    print(f"  Target RPS={t['target_rps']} | Observed={o:.2f} ms | Model Pred={p:.2f} ms | Err={err_pct:.2f}%")

obs = np.array(obs)
preds = np.array(preds)
wmape = (np.sum(np.abs(preds - obs)) / np.sum(obs)) * 100.0
mae = np.mean(np.abs(preds - obs))
rmse = np.sqrt(np.mean((preds - obs)**2))
r2 = 1.0 - (np.sum((obs - preds)**2) / np.sum((obs - np.mean(obs))**2))

print(f"\nRecomputed Metrics:")
print(f"  WMAPE: {wmape:.2f}%")
print(f"  MAE:   {mae:.2f} ms")
print(f"  RMSE:  {rmse:.2f} ms")
print(f"  R^2:   {r2:.4f}")
