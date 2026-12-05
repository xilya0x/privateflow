#!/usr/bin/env bash
set -euo pipefail
sudo apt update
sudo apt install -y python3-venv python3-full python3-pip
cd "$(dirname "$0")"
python3 start.py
