"""
Train the Numrati Smart Price Estimation model.

  python3 train_model.py data/Numrati_training_data_enhanced.xlsx

Steps: load -> features -> hold out 20% test set -> baselines + 3 models (5-fold CV on the
training part) -> pick best -> test once on the held-out plates -> price range from errors
-> save models/price_model.joblib and results/.
The model predicts log(price), because prices go from a few hundred to 120,000 JOD.
"""
import json, sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore", category=RuntimeWarning)  # harmless numpy matmul warnings on macOS
import joblib
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import KFold, cross_val_predict, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 42
# what makes two plates "similar" (used by predict.py to show real comparable listings)
SIGNATURE = ["digit_count", "unique_digits", "longest_same_run", "all_same", "is_sequence",
             "is_palindrome", "round_number", "repeated_block", "is_birth_year", "one_different",
             "tail_block", "pairs_pattern"]
TIER = {"A": 3, "B": 2, "C": 1, "D": 0}
# everything about the plate itself; never the price, source, link or date
FEATURES = ["plate_code", "digit_count", "repeat_count", "unique_digits", "longest_same_run",
            "all_same", "repeated_block", "pairs_pattern", "is_palindrome", "is_sequence",
            "trailing_zeros", "is_birth_year", "round_number", "code_in_number",
            "sequence_up", "sequence_down", "one_different", "n_zeros", "first_digit", "last_digit",
            "leading_run", "trailing_run", "tail_block", "code_equals_number",
            "number_starts_with_code", "pattern_count", "tier_level"]


def prepare(df):
    df = df.copy()
    df["tier_level"] = df.tier.map(TIER)
    return df[FEATURES]


def scores(y_true, y_pred):
    """y in JOD. Simple, easy-to-explain scores."""
    err = np.abs(y_pred - y_true) / y_true
    return {"MAE_JOD": round(float(np.mean(np.abs(y_pred - y_true)))),
            "median_error_pct": round(float(np.median(err) * 100), 1),
            "within_20pct": round(float(np.mean(err <= 0.20) * 100), 1),
            "within_50pct": round(float(np.mean(err <= 0.50) * 100), 1)}


def main(xlsx):
    out_m, out_r = Path("models"), Path("results")
    out_m.mkdir(exist_ok=True); out_r.mkdir(exist_ok=True)
    df = pd.read_excel(xlsx, sheet_name="Training data")
    X, y = prepare(df), np.log(df.price_jod.values)
    idx_tr, idx_te = train_test_split(np.arange(len(df)), test_size=0.2, random_state=SEED,
                                      stratify=df.digit_count.clip(2, 5))
    Xtr, Xte, ytr, yte = X.iloc[idx_tr], X.iloc[idx_te], y[idx_tr], y[idx_te]
    tr = df.iloc[idx_tr]

    # ---- baselines (simple rules the ML must beat)
    res = {}
    for name, keys in [("Baseline: median by digit count", ["digit_count"]),
                       ("Baseline: median by tier", ["tier"]),
                       ("Baseline: median by digits + unique digits", ["digit_count", "unique_digits"])]:
        kf, pred = KFold(5, shuffle=True, random_state=SEED), np.zeros(len(tr))
        for a, b in kf.split(tr):
            med = tr.iloc[a].groupby(keys).price_jod.median()
            fallback = tr.iloc[a].price_jod.median()
            pred[b] = tr.iloc[b].set_index(keys).index.map(med).fillna(fallback).values
        res[name] = scores(tr.price_jod.values, pred)

    # ---- ML models, 5-fold cross-validation on the training part
    models = {
        "Linear regression (Ridge)": make_pipeline(StandardScaler(), Ridge(alpha=1.0)),
        "Random forest": RandomForestRegressor(n_estimators=400, min_samples_leaf=2, n_jobs=-1, random_state=SEED),
        "Gradient boosting": HistGradientBoostingRegressor(max_iter=600, learning_rate=0.05,
                                                           categorical_features=[0], random_state=SEED),
    }
    cv_pred = {}
    for name, m in models.items():
        p = cross_val_predict(m, Xtr, ytr, cv=KFold(5, shuffle=True, random_state=SEED))
        cv_pred[name] = p
        res[name] = scores(np.exp(ytr), np.exp(p))
    best = min(models, key=lambda n: res[n]["median_error_pct"])

    # ---- price range: from the best model's CV errors, per digit count (log scale)
    # never narrower than the error on real market rows (seen on OpenSooq), so the range stays honest
    resid = ytr - cv_pred[best]
    market = (tr.source != "seller price list").values
    m_lo, m_hi = np.quantile(resid[market], [0.2, 0.8])
    band = {int(d): [float(min(np.quantile(resid[Xtr.digit_count.values == d], 0.2), m_lo)),
                     float(max(np.quantile(resid[Xtr.digit_count.values == d], 0.8), m_hi))]
            for d in sorted(Xtr.digit_count.unique())}

    # ---- final fit on training part, ONE test on held-out plates
    model = models[best].fit(Xtr, ytr)
    pte = np.exp(model.predict(Xte))
    te = df.iloc[idx_te].assign(pred=pte)
    test = {"all test plates": scores(te.price_jod.values, te.pred.values)}
    for d in sorted(te.digit_count.unique()):
        g = te[te.digit_count == d]
        test[f"{d}-digit plates (n={len(g)})"] = scores(g.price_jod.values, g.pred.values)
    os_ = te[te.source != "seller price list"]
    test[f"plates seen on OpenSooq (n={len(os_)})"] = scores(os_.price_jod.values, os_.pred.values)
    lo = np.exp(np.log(te.pred) + te.digit_count.map(lambda d: band[d][0]))
    hi = np.exp(np.log(te.pred) + te.digit_count.map(lambda d: band[d][1]))
    coverage = round(float(np.mean((te.price_jod >= lo) & (te.price_jod <= hi)) * 100), 1)

    # ---- refit on ALL rows for the app, save
    final = models[best].fit(X, y)
    comps = df[["plate", "price_jod", "source"] + SIGNATURE]
    joblib.dump({"model": final, "features": FEATURES, "band": band, "name": best, "comps": comps,
                 "trained_rows": len(df), "data_file": str(xlsx)}, out_m / "price_model.joblib")

    # importance (random forest gives a simple, explainable ranking)
    rf = models["Random forest"].fit(Xtr, ytr)
    imp = pd.Series(rf.feature_importances_, FEATURES).sort_values(ascending=False)

    # ---- charts
    fig, ax = plt.subplots(figsize=(6, 6))
    ax.scatter(te.price_jod, te.pred, s=8, alpha=0.4)
    lim = [te.price_jod.min() * 0.8, te.price_jod.max() * 1.2]
    ax.plot(lim, lim, color="black", lw=1)
    ax.set(xscale="log", yscale="log", xlim=lim, ylim=lim, xlabel="Real asking price (JOD)",
           ylabel="Predicted price (JOD)", title=f"Test plates: {best}")
    fig.tight_layout(); fig.savefig(out_r / "predicted_vs_real.png", dpi=130); plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 5))
    imp.head(12)[::-1].plot.barh(ax=ax)
    ax.set(title="What drives the price (top 12 features)", xlabel="importance")
    fig.tight_layout(); fig.savefig(out_r / "feature_importance.png", dpi=130); plt.close(fig)

    summary = {"best_model": best, "cv_training_part": res, "test_heldout": test,
               "range_20_80_coverage_pct": coverage, "range_log_band": band,
               "top_features": imp.head(10).round(3).to_dict(), "rows": len(df),
               "train_rows": len(idx_tr), "test_rows": len(idx_te)}
    (out_r / "model_results.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
