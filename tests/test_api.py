import os
import sys

from fastapi.testclient import TestClient

# Add project root to the python path to import the API app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from scripts.api.app import app

client = TestClient(app)


def test_api_measurements():
    """Test the GET /measurements endpoint."""
    response = client.get("/measurements")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    if len(data) > 0:
        assert "service" in data[0]
        assert "mean_response_time_s" in data[0]


def test_api_solve_success():
    """Test successful POST /solve request with default configuration."""
    payload = {"arrival_rate": 10.0}
    response = client.post("/solve", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["arrival_rate"] == 10.0
    assert "service_predictions" in data
    assert "system_metrics" in data

    # Verify predictions format
    preds = data["service_predictions"]
    assert any(p["service"] == "Frontend" for p in preds)

    assert len(preds) == 11  # all 11 service centres
    frontend = [p for p in preds if p["service"] == "Frontend"][0]
    assert "predicted_response_time_ms" in frontend
    assert "utilization" in frontend


def test_api_solve_invalid_arrival_rate():
    """Test validation errors for invalid arrival rates."""
    # Negative arrival rate
    payload = {"arrival_rate": -1.0}
    response = client.post("/solve", json=payload)
    assert response.status_code == 422  # Unprocessable Entity (ValidationError)

    # Zero arrival rate
    payload = {"arrival_rate": 0.0}
    response = client.post("/solve", json=payload)
    assert response.status_code == 422


def test_api_solve_replicas_override():
    """Test replica overrides."""
    payload = {"arrival_rate": 8.0, "replicas": {"Frontend": 2}}
    response = client.post("/solve", json=payload)
    assert response.status_code == 200
    data = response.json()
    # Ensure system doesn't saturate because Frontend has 2 replicas now
    preds = data["service_predictions"]
    frontend = [p for p in preds if p["service"] == "Frontend"][0]
    # Offered load for Frontend at 8.0 req/s with V0=1.0 is 8.0 * 0.080 = 0.640
    # With 2 servers, utilization per server is 0.320 — well below saturation
    assert frontend["utilization"] < 1.0


def test_api_solve_invalid_replicas():
    """Test validation errors for invalid replicas count."""
    payload = {"arrival_rate": 10.0, "replicas": {"Frontend": 0}}
    response = client.post("/solve", json=payload)
    assert response.status_code == 422


def test_erlang_c_pq_single_server():
    """Erlang-C for c=1 equals offered load a = rho."""
    import pytest
    from scripts.api.app import erlang_c_pq

    assert erlang_c_pq(a=0.8, c=1) == pytest.approx(0.8)


def test_erlang_c_pq_multi_server_offered_load():
    """Erlang-C for c=3, a=2.4 (rho=0.8) is exact 0.647191 (not ~0.045 from rho/c bug)."""
    import pytest
    from scripts.api.app import erlang_c_pq

    assert erlang_c_pq(a=2.4, c=3) == pytest.approx(0.647191, abs=1e-4)


def test_erlang_c_pq_low_load_multi_server():
    """Erlang-C for c=3, a=0.8 is < 0.1."""
    from scripts.api.app import erlang_c_pq

    assert erlang_c_pq(a=0.8, c=3) < 0.1


def test_erlang_c_pq_zero_load():
    """Erlang-C for zero offered load is 0.0."""
    from scripts.api.app import erlang_c_pq

    assert erlang_c_pq(a=0.0, c=3) == 0.0


def test_erlang_c_pq_large_c_no_overflow():
    """Erlang-C for large c (c=20, a=19.0) is finite and strictly between 0 and 1."""
    import math
    from scripts.api.app import erlang_c_pq

    val = erlang_c_pq(a=19.0, c=20)
    assert math.isfinite(val) and 0.0 < val < 1.0


def test_api_scale_prediction_erlang_c_and_validation():
    """Verify /api/v1/scale-prediction returns correct P_Q and rejects c=0 / saturated load."""
    # At lambda=127.1165 req/s with Frontend S=0.01888023s, a ~= 2.4, c=3 -> rho=0.8, P_Q ~= 0.6472
    resp = client.post("/api/v1/scale-prediction", json={"lambda": 127.1165, "replicas": {"Frontend": 3}})
    assert resp.status_code == 200
    fe = [p for p in resp.json()["service_predictions"] if p["service"] == "Frontend"][0]
    assert 0.64 < fe["P_Q"] < 0.66

    # c=0 must return 400 (not 500)
    bad_c = client.post("/api/v1/scale-prediction", json={"lambda": 10.0, "replicas": {"Frontend": 0}})
    assert bad_c.status_code == 400

    # Saturated rho >= 1 must return 400
    sat = client.post("/api/v1/scale-prediction", json={"lambda": 100.0})
    assert sat.status_code == 400
