# PrivateFlow v5.12

Self-custody multi-chain route planner (educational). Not a mixer.

## Ubuntu / Debian (your case)

```bash
# only if start.py says venv failed:
sudo apt update
sudo apt install -y python3-venv python3-full python3-pip

cd privateflow
python3 start.py
```

Open **http://127.0.0.1:8787**

First run creates `.venv` and installs packages there (PEP 668 safe).

## Windows

```bat
py -3 start.py
```

## Manual (if needed)

```bash
cd privateflow
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cd backend
uvicorn main:app --host 127.0.0.1 --port 8787
```

## Testnet first

Testnet → sepolia/sepolia → Economy → Hops only → Create plan → faucet entry → Broadcast On → Start full auto
