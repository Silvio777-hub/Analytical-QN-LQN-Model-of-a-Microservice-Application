# SPE Continuous Integration Performance Quality Gate Summary

**Overall Status:** `PASSED`

| Gate ID | Quality Gate | Measured Value | Threshold / SLA | Status |
| :--- | :--- | :--- | :--- | :---: |
| **GATE-01** | Frontend Service Demand Bound | `18.88 ms` | `<= 85.00 ms` | **PASS** |
| **GATE-02** | Minimum Saturation Throughput | `52.97 req/s` | `>= 11.50 req/s` | **PASS** |
| **GATE-03** | Nominal Response Time Guardrail (5 req/s) | `23.48 ms` | `<= 250.00 ms` | **PASS** |
| **GATE-04** | Downstream Bottleneck Invariance | `Max downstream demand 1.41 ms (ratio: 7.45%)` | `< 18.88 ms (ratio < 100%)` | **PASS** |
| **GATE-05** | Frontend Response Guardrail (10 req/s) | `18.89 ms (U = 6.3%)` | `<= 600.00 ms` | **PASS** |

### Architectural Interpretation
- **Shift-Left Performance Validation**: Any PR introducing a service demand inflation > 5.0 ms on Frontend is blocked before deployment.
- **Capacity Check**: Verifies the canonical model's theoretical single-replica saturation estimate is at least 11.5 req/s; it is not measured throughput.
