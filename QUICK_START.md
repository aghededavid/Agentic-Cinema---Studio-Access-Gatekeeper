# Quick Start

The canonical setup and run instructions live in [README.md](README.md).
There is one dashboard command:

```powershell
$env:GATEKEEPER_IAM_MODE = "development"
python dashboard_server.py
```

Open <http://127.0.0.1:8765>, then run the scenarios from a second terminal:

```bash
python run_all_agents_e2e.py all
```

See [README.md](README.md) for installation, simulation, dashboard, testing,
ClickHouse, and production instructions. This file is intentionally only a
redirect so the project has one runbook.
