<div align="center">

# PrivateFlow

**Self-custody multi-chain route planner for DeFi privacy hygiene.**
Simulate paths, estimate fees, detect deposits and assist hop execution with keys that stay on your machine.

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com/)

[Quick start](#quick-start) · [First test](#first-test-testnet) · [Safety model](#safety-model) · [API](#api) · [Layout](#project-layout) · [License](#license)

</div>

---

> **Not a mixer.** No pooled funds. No custodial intake. No server of ours.
> Educational tooling for legitimate privacy hygiene. You are responsible for compliance in your jurisdiction.

## What it does

- **Plan** a route across chains: choose source, destination, mode (`economy`, `balanced`, `max`) and privacy rail (`auto`, `railgun`, `hops`)
- **Simulate** the plan first: hop count and estimated fees per chain
- **Detect deposits** on the entry address and walk the steps one at a time
- **Assist execution** of each hop with the plan's own keys: automatic native transfers on EVM chains, optional EVM bridge assist. Solana, Tron and Bitcoin steps are sent from your own wallet
- **Testnet first**: Sepolia and the Base, Arbitrum and Optimism Sepolia networks are built in

## Quick start

```bash
git clone https://github.com/xilya0x/privateflow.git
cd privateflow
sudo apt install -y python3-venv python3-full   # Ubuntu / Debian, once
python3 start.py
```

`start.py` creates a `.venv`, installs the dependencies there and starts the server.
Open **http://127.0.0.1:8787**.

On Windows run `run.bat`. On Linux and macOS you can also use `./run.sh`.

## First test (testnet)

1. Network → **Testnet**
2. Source = Destination = `sepolia`
3. Mode → **Economy**, Privacy → **Hops only**
4. Final address → your Sepolia wallet → **Create plan**
5. Fund the **entry** address (a faucet link is shown in the UI)
6. Advanced → **Broadcast On** → **Start full auto**

## Safety model

| Rule | Detail |
|------|--------|
| **Broadcast is off by default** | Nothing is sent to a chain until you switch it on |
| **Local only** | The server binds to `127.0.0.1` and accepts browser calls only from the local UI |
| **Keys stay local** | Plan keys are generated on your machine and held in the server's memory. A restart or **Reset** clears them, so save the recovery key file before you deposit |
| **Settings stay private** | `backend/config/settings.json` is git-ignored. Copy from `settings.example.json` |
| **Testnet first** | The default network is `testnet` |

Plan keys are shown to the local UI so you can fund and recover the entry address. Treat the screen and the running process like a wallet. Never expose port 8787 beyond your own machine.

## Tests

```bash
pip install -r backend/requirements.txt pytest
python -m pytest -q
```

## Configuration

Copy `backend/config/settings.example.json` to `backend/config/settings.json` to change RPC endpoints, fallbacks, the default network or `broadcast_enabled`. The defaults use public RPC nodes.

## API

The UI is a thin client over a local JSON API.

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/health` | Backend status |
| GET / POST | `/api/config` | Read or update settings |
| GET | `/api/chains` | Supported chains and profiles |
| POST | `/api/preflight` | Check a request before planning |
| POST | `/api/simulate` | Estimate a plan without creating it |
| POST | `/api/plan` | Create a plan |
| GET | `/api/plan/{id}` | Read a plan |
| GET | `/api/plan/{id}/next` | Next pending step |
| GET | `/api/plan/{id}/balance` | Balance of the current step address |
| POST | `/api/plan/{id}/execute-next` | Run the next step |
| POST | `/api/plan/{id}/step/{step}/broadcast` | Broadcast one step |
| POST | `/api/plan/{id}/step/{step}/done` | Mark a step done |
| GET | `/api/faucets` | Testnet faucet links |
| POST | `/api/reset` | Clear plans from memory |

## Project layout

```
start.py                  venv bootstrap and server launcher
run.sh  run.bat           shortcuts for start.py
setup-ubuntu.sh           installs system packages, then starts
frontend/index.html       minimal single-page UI
backend/main.py           FastAPI app, planner and step engine
backend/live_quotes.py    deBridge / THORChain quote helpers
backend/bridge_auto.py    optional EVM bridge assist
backend/railgun.py        Railgun step metadata
backend/adapters/         per-chain wallet, prepare and broadcast code
backend/config/           settings.example.json
```

## Troubleshooting

**UI stuck on "Checking backend…"**
Keep `python3 start.py` running and open exactly `http://127.0.0.1:8787`.

**`externally-managed-environment` (PEP 668)**
```bash
sudo apt install -y python3-venv python3-full
python3 start.py
```

## License

Copyright © 2026 Ilya.

Licensed under the **GNU General Public License v3.0 or later** (`GPL-3.0-or-later`). See [LICENSE](LICENSE).

Earlier commits were published under MIT. The copyright holder relicensed the project to GPL-3.0-or-later from the commit that introduced this notice. Copies already obtained under MIT stay under MIT.
