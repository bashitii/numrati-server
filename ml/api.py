"""
Numrati Price API.

Run:   python3 -m uvicorn api:app --host 0.0.0.0 --port 8000
Docs:  http://localhost:8000/docs   (try every endpoint in the browser)

Endpoints
  GET /health                          -> is the API up, which model is loaded
  GET /estimate?plate=10-77777         -> fair price, likely range, reasons
  GET /check?plate=10-77777&price=2000 -> same + suspicious_low flag (for the admin)

Optional security: set the environment variable NUMRATI_API_KEY. Then every request
(except /health) must send the header  X-API-Key: <that key>.
"""
import os
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from predict import _model, estimate, is_suspicious

API_KEY = os.environ.get("NUMRATI_API_KEY")
PLATE = Query(..., min_length=3, max_length=9, pattern=r"^\s*\d{1,2}\s*[-/ ]\s*\d{1,5}\s*$",
              description="code-number, e.g. 10-77777", examples=["10-77777"])

app = FastAPI(title="Numrati Price API", version="1.0",
              description="Smart price estimation for Jordanian car plates (asking-price model).")
# allow the web app to call the API; set NUMRATI_ALLOWED_ORIGINS to your web address in production
app.add_middleware(CORSMiddleware, allow_methods=["GET"], allow_headers=["*"],
                   allow_origins=os.environ.get("NUMRATI_ALLOWED_ORIGINS", "*").split(","))


def check_key(x_api_key: str = Header(default=None)):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="missing or wrong X-API-Key")


def _or_400(result):
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@app.get("/health")
def health():
    m = _model()
    return {"status": "ok", "model": m["name"], "trained_rows": m["trained_rows"]}


@app.get("/estimate", dependencies=[Depends(check_key)])
def get_estimate(plate: str = PLATE):
    """Fair price, likely range (JOD) and the reasons, for one plate."""
    return _or_400(estimate(plate))


@app.get("/check", dependencies=[Depends(check_key)])
def get_check(plate: str = PLATE,
              price: int = Query(..., gt=0, le=5_000_000, description="asking price in JOD")):
    """For the admin: flags a listing priced below half of the likely range (possible fake cheap ad)."""
    return _or_400(is_suspicious(plate, price))
