#!/bin/bash
# Double-click this file to start the Numrati price model API (port 8000).
cd "$(dirname "$0")"
# Install the libraries the first time
python3 -c "import fastapi, uvicorn, sklearn, joblib, pandas, matplotlib" 2>/dev/null || pip3 install -r requirements-api.txt
echo ""
echo "Starting the price model... keep this window open. Press Ctrl+C to stop."
python3 -m uvicorn api:app --host 127.0.0.1 --port 8000
