#!/usr/bin/env bash
set -euo pipefail

python -m pytest -v
python scripts/model/queueing_network.py --arrival-rate 10.0 --replicas '{"Frontend":3}' --save
python scripts/validate_report.py
python scripts/validation/compare.py
python scripts/ci_performance_gate.py
echo "All verification steps completed successfully."
