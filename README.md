# PrivateFlow

Minimal **self-custody** multi-chain route planner for DeFi privacy hygiene.

Simulate native-coin paths, estimate fees, detect deposits, and optionally assist hop execution from **your** plan keys. Not a mixer. No pooled funds. No custodial intake.

![Python](https://img.shields.io/badge/python-3.10+-blue)
![License](https://img.shields.io/badge/license-MIT-green)

## Features

- **Testnet & mainnet** rails (Sepolia family + major L1/L2)
- **Modes:** Economy · Balanced · Max
- **Privacy rails:** hop/bridge planner · optional **Railgun** steps on supported EVM chains
- **Live fee hints** when deBridge / THORChain respond
- **Preflight** min-amount checks
- **Deposit detection** via RPC
- **One-command** local UI at `http://127.0.0.1:8787`

## Quick start (Ubuntu / Debian)

```bash
sudo apt install -y python3-venv python3-full python3-pip
git clone https://github.com/xilya0x/privateflow.git
cd privateflow
python3 start.py
```

Open [http://127.0.0.1:8787](http://127.0.0.1:8787)

Windows: `py -3 start.py`

## First test (recommended)

1. Network → **Testnet**
2. Source = Destination = `sepolia`
3. Mode → **Economy** · Privacy → **Hops only**
4. Paste your Sepolia address → **Create plan**
5. Fund the **entry** address (faucet link in UI)
6. Advanced → **Broadcast On** → **Start full auto**

## Architecture

```
frontend/          minimal English UI
backend/
  main.py          FastAPI planner + auto step engine
  live_quotes.py   deBridge / THOR quote helpers
  bridge_auto.py   optional EVM bridge tx assist
  railgun.py       Railgun step metadata (self-custody app links)
  adapters/        chain wallet / prepare / broadcast helpers
start.py           venv + dependency bootstrap (PEP 668 safe)
```

## Troubleshooting

**UI stuck on "Checking backend…"**
- Keep the terminal running `python3 start.py`
- Open exactly `http://127.0.0.1:8787` (not a random other port)
- Hard refresh the page

**PEP 668 / externally-managed-environment**
```bash
sudo apt install -y python3-venv python3-full
python3 start.py
```

## Disclaimer

Educational / research tooling for **legitimate privacy hygiene** (less address reuse, clearer route planning).  
You are responsible for compliance in your jurisdiction. Broadcast stays **off** by default.

## License

MIT
