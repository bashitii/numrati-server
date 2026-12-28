# Numrati: Smart Price Estimation model report

**Date:** 20 Nov 2026 · **Data:** `data/Numrati_training_data_enhanced.xlsx` (6,942 plates) · **Script:** `train_model.py`

## 1. What the model does
You give it a plate (e.g. `10-77777`) and it returns:
- a **fair price** in JOD
- a **likely range** (20%–80% band)
- the **reasons** (number of digits, patterns, tier)

For the admin, `is_suspicious()` flags a listing whose asking price is below half of the range's lower end, which could be a fake cheap ad.

## 2. Data
| Source | Plates |
|---|---|
| Seller price list (original Excel) | 6,444 |
| Seller price list, also seen on OpenSooq | 293 |
| OpenSooq only (collected 20 Nov 2026) | 205 |

All prices are **asking prices**, not confirmed sales.

## 3. How it was tested
- 80% of plates were used for training and **20% (1,389 plates) were held back** and used only once, at the end.
- Model choice used 5-fold cross-validation on the training part only.
- The model predicts log(price), because prices range from 300 to 120,000 JOD.

## 4. Results

**Model comparison (cross-validation, training part)**

| Method | Avg error (JOD) | Within ±20% | Within ±50% |
|---|---|---|---|
| Baseline: median by digit count | 2,358 | 54.5% | 74.1% |
| Baseline: median by tier | 2,292 | 55.9% | 74.2% |
| Baseline: median by digits + unique digits | 2,030 | 63.2% | 80.7% |
| Linear regression (Ridge) | 2,871 | 39.5% | 72.9% |
| Gradient boosting | 1,295 | 82.7% | 93.7% |
| **Random forest (chosen)** | **1,097** | **83.4%** | **93.8%** |

**Held-out test (plates the model never saw)**

| Group | Avg error (JOD) | Median error | Within ±20% |
|---|---|---|---|
| All test plates | 1,114 | 1.2% | 84.8% |
| 2-digit (n=187) | 5,950 | 6.3% | 93.0% |
| 3-digit (n=252) | 206 | 0.0% | 98.4% |
| 4-digit (n=496) | 376 | 0.3% | 82.1% |
| 5-digit (n=454) | 431 | 3.3% | 76.9% |
| **Real market plates (seen on OpenSooq, n=112)** | **1,821** | **24.1%** | **42.9%** |

The likely range contains the real price for **92%** of test plates.

## 5. What drives the price
1. **Tier** (digits plus special patterns): 88%
2. Number of zeros: 3%
3. Plate code: 3%
4. Longest run of the same digit, and how often the most common digit repeats: about 2%

See `feature_importance.png` and `predicted_vs_real.png`.

## 6. Honest limits (please include in the report)
- **The high overall scores are partly easy.** Most of the original list uses fixed price bands (for example, 96% of 3-digit plates are 10,000 JOD), and those are easy to predict.
- **On real market plates the model is about 24% off** (median). This is the realistic accuracy to expect today.
- Giving OpenSooq rows more weight in training did not help (tested weights 1, 3, 5 and 10).
- Asking prices are not sale prices. Sellers often ask more than they finally get.
- Ordinary 5-digit plates and small codes (23–30) have few examples.

## 7. How to improve
1. Collect OpenSooq listings again every month (`collect_opensooq.py` then `clean_opensooq.py`), so the market data grows.
2. When Numrati is live, record **final sale prices**. These are the best training data.
3. Retrain with `python3 train_model.py data/Numrati_training_data_enhanced.xlsx`.

## 8. Update: extra cleaning of the OpenSooq data (20 Nov 2026)
- 20 "urgent / burn price" ads (titles with حرق or مستعجل) were set aside, because they are priced below the normal market.
- 1 plate was recovered from an ad title (`24-414`). Multi-plate ads write their prices inside the photos, so they could not be recovered.
- Real market plates went from 498 to 483.

| Real market plates (5-fold) | Before | After |
|---|---|---|
| Median error | 29.4% | 31.2% |
| Within ±20% | 34.7% | 34.0% |

**Result: no real change.** The difference is within normal noise. The cleaning is kept because it is more correct (a "fair price" should not learn from fire-sale ads). This shows again that the limit is the **amount** of real market data, not its cleaning.
The model was retrained. Held-out test: all plates within ±20% = 84.2%; plates seen on OpenSooq (n=109) median error 34.0%. The previous Excel is kept as `data/Numrati_training_data_enhanced_v2_backup.xlsx`.

## 9. Update: where the fixed prices come from (20 Nov 2026)
Many prices in the original Excel equal the **official direct-sale price categories of the licensing department (DVLD)**, announced for 29 Sep 2026:
3-digit 10,000 / 12,500 / 15,000 JOD · 4-digit 6,000 JOD · 5-digit 800 to 5,000 JOD (800, 1,000, 1,500, 2,000, 2,500, 3,000, 4,000, 5,000).
Source: jodaily.com, 23 Sep 2026.

- 3,385 of 6,937 training rows have such a price. They are labelled `fixed_band_price = 1`.
- We **cannot prove** each row is a DVLD plate: that offer was for codes with two same digits (11, 22…), while the Excel's bands cover many codes. So the column is a label, not a source claim.
- The label is **not** a model input (it is derived from the price, so it would leak the answer).

Test on real market plates (5-fold):

| Training option | Median error | Within ±20% |
|---|---|---|
| All rows (kept) | 31.8% | 33.7% |
| Fixed-band rows with weight 0.2 | 30.3% | 34.5% |
| Without fixed-band rows | 31.4% | 32.6% |
| Market rows only | 34.4% | 30.0% |

**Result:** the fixed-band rows help the model (training on market rows only is clearly worse), so they stay. Lower weight gives a gain within noise, so training is unchanged.
Latest held-out test: all plates within ±20% = 84.4%; plates seen on OpenSooq (n=109) median error 25.8%, within ±20% = 35.5%.

**Data still to look for:** real auction results (sale prices of top plates, e.g. 1-7 sold for 1.575 million JOD and 77-7 for 522,000 JOD) and the full DVLD price list (via the Sanad app or the DVLD portal).
