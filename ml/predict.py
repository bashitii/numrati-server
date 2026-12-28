"""
Numrati price estimate for one plate.

  python3 predict.py 10-77777 1-123 22-48261
  from predict import estimate; estimate("10-77777")

fair price = model guess blended with the median of REAL similar plates (more similar plates -> more weight).
"""
import sys
from functools import lru_cache
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from clean_opensooq import original_features
from enhance_data import enhance
from plate_rules import check_plate, parse_plate
from train_model import SIGNATURE, prepare

MODEL_PATH = Path(__file__).resolve().parent / "models/price_model.joblib"
REASONS = [("all_same", "all digits the same"), ("repeated_block", "repeated block"),
           ("pairs_pattern", "made of pairs"), ("is_palindrome", "reads the same both ways"),
           ("is_sequence", "sequence"), ("round_number", "round number"),
           ("is_birth_year", "looks like a birth year"), ("one_different", "only one digit different"),
           ("tail_block", "ends with a repeated pair"), ("code_in_number", "code appears in the number")]


@lru_cache(maxsize=1)
def _model():
    return joblib.load(MODEL_PATH)


def round_price(x):
    step = 50 if x < 2000 else 100 if x < 10000 else 500
    return int(round(x / step) * step)


def _similar(comps, f, exclude=None):
    """Real plates with the same pattern; loosen the match until at least 3 are found."""
    if exclude is not None:
        comps = comps[comps.plate != exclude]
    for keys in (SIGNATURE, SIGNATURE[:3], SIGNATURE[:2]):
        m = comps
        for k in keys:
            m = m[m[k] == f[k]]
        if len(m) >= 3:
            break
    return m, keys is SIGNATURE


def _core(code, number, exclude=None):
    m = _model()
    row = enhance(pd.DataFrame([original_features(code, number)]))
    f = row.iloc[0]
    log_model = float(m["model"].predict(prepare(row))[0])
    sim, exact = _similar(m["comps"], f, exclude)
    # price = model only: blending with similar-plate medians was tested and cut accuracy 84% -> 34%
    log_fair = log_model
    b_lo, b_hi = m["band"][min(max(len(number), 2), 5)]
    lo, hi = np.exp(log_fair + b_lo), np.exp(log_fair + b_hi)
    # fewer digits with the same pattern is never cheaper (111 >= 1111 >= 11111)
    if len(number) < 5 and (f.all_same or f.round_number):
        longer = number + (number[-1] if f.all_same else "0")
        floor = 1.15 * _core(code, longer, exclude)["fair"]
        if np.exp(log_fair) < floor:
            k = floor / np.exp(log_fair)
            log_fair, lo, hi = np.log(floor), lo * k, hi * k
    return {"f": f, "fair": float(np.exp(log_fair)), "lo": lo, "hi": hi, "sim": sim, "exact": exact}


def estimate(plate, exclude=None):
    err = check_plate(plate)
    if err:
        return {"plate": plate, "error": err}
    code, number = parse_plate(plate)
    c, m = _core(code, number, exclude), _model()
    f, sim, n = c["f"], c["sim"], len(c["sim"])
    hidden = {"repeated_block", "is_palindrome", "pairs_pattern"} if f.all_same else set()
    reasons = [f"{len(number)} digits", f"{f.unique_digits} different digits", f"tier {f.tier}"]
    reasons += [txt for col, txt in REASONS if f[col] and col not in hidden]
    # same reasons as stable codes, so the app can translate them (e.g. ar.ts: reason.all_same)
    codes = [f"digits_{len(number)}", f"unique_{f.unique_digits}", f"tier_{f.tier}"]
    codes += [col for col, _ in REASONS if f[col] and col not in hidden]
    shown = sim.assign(market=sim.source != "seller price list",
                       gap=(np.log(sim.price_jod) - np.log(c["fair"])).abs()).sort_values(
        ["market", "gap"], ascending=[False, True]).head(5)
    all_prices = m["comps"].price_jod
    return {
        "plate": f"{code}-{number}",
        "fair_price_jod": round_price(c["fair"]),
        "range_jod": [round_price(c["lo"]), round_price(c["hi"])],
        "reasons": reasons,
        "reason_codes": codes,
        "confidence": "high" if n >= 20 and c["exact"] else "medium" if n >= 5 else "low",
        "similar_plates_count": n,
        "similar_plates": [{"plate": p, "price_jod": int(v), "source": s}
                           for p, v, s in zip(shown.plate, shown.price_jod, shown.source)],
        # real scale for the app: % of all known plates cheaper than this one
        "price_level_pct": round(float((all_prices < c["fair"]).mean() * 100)),
    }


def is_suspicious(plate, asked_price):
    """For the admin: a listing far below the likely range may be a fake cheap ad."""
    e = estimate(plate)
    if "error" in e:
        return e
    return {**e, "asked_jod": asked_price, "suspicious_low": asked_price < e["range_jod"][0] * 0.5}


if __name__ == "__main__":
    for p in sys.argv[1:] or ["21-11111", "21-1111", "21-111", "77-77777", "1-123", "22-48261", "33-1995"]:
        e = estimate(p)
        if "error" in e:
            print(f"{p:>10}  {e['error']}")
            continue
        sims = ", ".join(f"{s['plate']} {s['price_jod']:,}" for s in e["similar_plates"][:3])
        print(f"{e['plate']:>10}  fair {e['fair_price_jod']:>7,}  range {e['range_jod'][0]:,}–{e['range_jod'][1]:,}"
              f"  conf {e['confidence']} ({e['similar_plates_count']})"
              f"  level {e['price_level_pct']}%  | like: {sims}")
