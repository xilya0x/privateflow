# PrivateFlow

Minimal **self-custody** multi-chain route planner for DeFi privacy hygiene.

Simulate native-coin paths, estimate fees, detect deposits, and assist hop execution with **your** plan keys.

**Not a mixer.** No pooled funds. No custodial intake.

![Python](https://img.shields.io/badge/python-3.10+-blue)
![License](https://img.shields.io/badge/license-MIT-green)

## Quick start

```bash
git clone https://github.com/xilya0x/privateflow.git
cd privateflow
sudo apt install -y python3-venv python3-full   # Ubuntu once
python3 start.py
```

Open **http://127.0.0.1:8787**

## First test (testnet)

1. Network → **Testnet**
2. Source = Destination = `sepolia`
3. Mode → **Economy** · Privacy → **Hops only**
4. Final address → your Sepolia wallet → **Create plan**
5. Fund the **entry** address (faucet link in UI)
6. Advanced → **Broadcast On** → **Start full auto**

## Stack

| Path | Role |
|------|------|
| `frontend/` | Minimal English UI |
| `backend/main.py` | FastAPI planner + step engine |
| `backend/live_quotes.py` | deBridge / THOR helpers |
| `backend/bridge_auto.py` | Optional EVM bridge assist |
| `backend/railgun.py` | Railgun step metadata (self-custody) |
| `backend/adapters/` | Chain wallets / prepare / broadcast |
| `start.py` | venv bootstrap + server |

## Troubleshooting

**UI stuck on "Checking backend…"**  
Keep `python3 start.py` running and open exactly `http://127.0.0.1:8787`.

**PEP 668 / externally-managed-environment**  
```bash
sudo apt install -y python3-venv python3-full
python3 start.py
```

## Disclaimer

Educational tooling for legitimate privacy hygiene. You are responsible for compliance in your jurisdiction. Broadcast is **off** by default.

## License

MIT
