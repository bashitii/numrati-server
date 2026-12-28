"""
Clean the raw OpenSooq listings and add them to the enhanced training Excel.

Usage:
  python3 clean_opensooq.py data/opensooq_raw.csv <original.xlsx> data/Numrati_training_data_enhanced.xlsx
"""
import re, sys
from collections import Counter
import pandas as pd
from enhance_data import enhance, set_aside, NEW_COLS

# ------------------------------------------------- the 17 original columns
def _run(s):
    b = r = 1
    for a, c in zip(s, s[1:]):
        r = r + 1 if a == c else 1
        b = max(b, r)
    return b


def _block(s):
    L = len(s)
    return int(any(L % k == 0 and L // k >= 2 and s[:k] * (L // k) == s for k in range(1, L // 2 + 1)))


def _pairs(s):
    return int(len(s) >= 4 and len(s) % 2 == 0 and all(s[i] == s[i + 1] for i in range(0, len(s), 2))
               and len(set(s)) > 1)


def _seq(s):
    d = [int(b) - int(a) for a, b in zip(s, s[1:])]
    return int(len(s) >= 3 and (all(x == 1 for x in d) or all(x == -1 for x in d)))


def original_features(code, number):
    s = str(number)
    return {
        "plate": f"{code}-{s}", "plate_code": int(code), "plate_number": int(s), "digit_count": len(s),
        "repeat_count": Counter(s).most_common(1)[0][1], "unique_digits": len(set(s)),
        "longest_same_run": _run(s), "all_same": int(len(set(s)) == 1), "repeated_block": _block(s),
        "pairs_pattern": _pairs(s), "is_palindrome": int(len(s) >= 2 and s == s[::-1]),
        "is_sequence": _seq(s), "trailing_zeros": len(s) - len(s.rstrip("0")),
        "is_birth_year": int(len(s) == 4 and 1940 <= int(s) <= 2026),
        "round_number": int(len(s) >= 2 and set(s[1:]) == {"0"}),
        "code_in_number": int(str(code) in s),
    }


# ------------------------------------------------- cleaning rules
MULTI = re.compile(r"رقمين|رقميين|ارقام|أرقام|كبلز|كابلز|كوبلز|نمرتين|لوحتين|مجموعة|تشكيلة|لوحات")
NOT_PLATE = re.compile(r"مع السيارة|تويوتا|كيا|هايلكس|بي واي دي|باجيرو|أعفاء|اعفاء|شريك|استثمار")
PLATE_IN_TEXT = re.compile(r"\b\d{1,2}\s*[-/_:]\s*\d{1,5}\b|\b\d{1,5}\s*-\s*\d{1,2}\b")
FEES = re.compile(r"شامل.{0,10}(التنازل|الرسوم|رسوم)|شامل$")
URGENT = re.compile(r"حرق|مستعجل|عرض ليوم|اقل من سعر|بنفس سعر الشراء|السعر من الاخر")
CODE_NUM = re.compile(r"(?<!\d)(\d{1,2})\s*[-/_]\s*(\d{2,5})(?!\d)")
NUM_CODE = re.compile(r"(?<!\d)(\d{2,5})\s*[-/_]\s*(\d{1,2})(?!\d)")


def plate_from_title(title, valid_codes):
    """'17-76666 رقم مميز' or 'خماسي 80200-1' -> ('17', '76666'). Only if exactly one plate is written."""
    t = str(title)
    found = {(c, n) for c, n in CODE_NUM.findall(t)} | {(c, n) for n, c in NUM_CODE.findall(t)}
    found = {(c, n) for c, n in found if int(c) in valid_codes and not n.startswith("0")}
    return found.pop() if len(found) == 1 else None


def clean(raw, valid_codes):
    raw = raw.copy()
    raw["reason"] = ""
    # card is missing the code or number but the title writes the plate clearly: use the title
    miss = ~(raw.attr1.fillna("").str.isdigit() & raw.attr2.fillna("").str.isdigit())
    rec = raw.loc[miss, "title"].map(lambda t: plate_from_title(t, valid_codes)).dropna()
    raw.loc[rec.index, "attr1"] = rec.map(lambda p: p[0])
    raw.loc[rec.index, "attr2"] = rec.map(lambda p: p[1])
    raw["plate_from_title"] = raw.index.isin(rec.index).astype(int)

    def why(r):
        a1, a2 = str(r.attr1), str(r.attr2)
        t = str(r.title)
        if not (a1.isdigit() and a2.isdigit()):
            return "code or number missing on the card"
        if int(a1) not in valid_codes or len(a2) > 5 or a2.startswith("0"):
            return "not a valid code-number"
        if pd.isna(r.price_jod):
            return "no price shown"
        if r.price_jod < 200:
            return f"placeholder price ({int(r.price_jod)} JOD)"
        if NOT_PLATE.search(t):
            return "not a plate-only sale (car, exemption or other)"
        if MULTI.search(t) or len(PLATE_IN_TEXT.findall(t)) >= 2:
            return "several plates in one listing (one price for all)"
        if URGENT.search(t):
            return "urgent / 'burn price' sale (below normal market price)"
        return ""

    raw["reason"] = raw.apply(why, axis=1)
    ok = raw[raw.reason == ""].copy()
    ok["plate"] = ok.attr1.astype(int).astype(str) + "-" + ok.attr2.astype(int).astype(str)
    # same plate listed more than once: keep the newest listing
    ok = ok.sort_values("date")
    dup = ok.plate.duplicated(keep="last")
    raw.loc[ok.index[dup], "reason"] = "same plate listed again (kept the newest)"
    ok = ok[~dup]
    return ok, raw[raw.reason != ""]


def main(raw_csv, original_xlsx, out_xlsx):
    raw = pd.read_csv(raw_csv, dtype={"attr1": str, "attr2": str})
    raw["price_jod"] = pd.to_numeric(raw.price_jod, errors="coerce")
    base = pd.read_excel(original_xlsx, sheet_name="Training data")
    guide = pd.read_excel(original_xlsx, sheet_name="Column guide")

    # check our 17 columns match the original file's logic
    chk = pd.DataFrame([original_features(c, n) for c, n in zip(base.plate_code, base.plate_number)])
    bad = {c: int((chk[c] != base[c]).sum()) for c in chk.columns if (chk[c] != base[c]).any()}
    assert not bad, f"feature logic differs from the original file: {bad}"

    ok, os_aside = clean(raw, set(base.plate_code))
    os_rows = pd.DataFrame([original_features(*p.split("-")) for p in ok.plate])
    os_rows["price_jod"] = ok.price_jod.astype(int).values
    os_rows = os_rows[base.columns]

    # plates already in the Excel: keep the Excel row, store the live OpenSooq price next to it
    in_base = os_rows.plate.isin(base.plate)
    live = dict(zip(os_rows.plate, os_rows.price_jod))
    meta = ok.set_index("plate")

    base_e = enhance(base)
    base_e["opensooq_price_jod"] = base_e.plate.map(live)
    new_e = enhance(os_rows[~in_base])
    new_e["source"] = "OpenSooq"
    new_e["opensooq_price_jod"] = new_e.price_jod
    for df in (base_e, new_e):
        df["listing_date"] = df.plate.map(meta.date)
        df["link"] = df.plate.map(meta.link)
        df["includes_fees"] = df.plate.map(meta.title.fillna("").map(lambda t: int(bool(FEES.search(t))))) \
            .where(df.plate.isin(meta.index))
    base_e.loc[base_e.opensooq_price_jod.notna(), "source"] = "seller price list + seen on OpenSooq"

    full = pd.concat([base_e, new_e], ignore_index=True)
    # price equals one of the official DVLD direct-sale categories (Sep 2026) -> label only, never a model input
    DVLD = {3: {10000, 12500, 15000}, 4: {6000}, 5: {800, 1000, 1500, 2000, 2500, 3000, 4000, 5000}}
    full["fixed_band_price"] = [int(s != "OpenSooq" and p in DVLD.get(d, set()))
                                for s, p, d in zip(full.source, full.price_jod, full.digit_count)]
    clean_rows, aside = set_aside(full)
    os_aside = os_aside.assign(plate=os_aside.attr1.fillna("") + "-" + os_aside.attr2.fillna(""))[
        ["plate", "price_jod", "date", "link", "title", "reason"]]

    extra = {
        "opensooq_price_jod": "Price on OpenSooq when collected (Nov 2026), if the plate was listed there",
        "listing_date": "Date the OpenSooq listing was posted",
        "link": "Link to the OpenSooq listing",
        "includes_fees": "1 if the OpenSooq title says the price includes transfer fees (شامل التنازل)",
        "fixed_band_price": "1 if the price equals an official DVLD direct-sale price category (Sep 2026: 3-digit 10,000/12,500/15,000; 4-digit 6,000; 5-digit 800-5,000). Label only, not used by the model",
    }
    guide = pd.concat([guide, pd.DataFrame({"Column": list(NEW_COLS) + list(extra),
                                            "Meaning": list(NEW_COLS.values()) + list(extra.values())})])
    n_match = int(base_e.opensooq_price_jod.notna().sum())
    same = int((base_e.opensooq_price_jod == base_e.price_jod).sum())
    notes = pd.DataFrame({"Note": [
        f"Original rows: {len(base)}. Added from OpenSooq: {len(new_e)}. Training rows: {len(clean_rows)}. Set aside: {len(aside)}.",
        f"OpenSooq: {len(raw)} public listings collected on {date_str(raw)}; {len(ok)} usable, {len(os_aside)} set aside (see 'OpenSooq set aside').",
        f"{n_match} plates were already in the original file; {same} have exactly the same price on OpenSooq.",
        "Only plate, price, date, link and title were collected. No names or phone numbers.",
        "All prices are asking prices, not confirmed sales.",
        "Many original prices equal the official DVLD direct-sale price categories (column fixed_band_price). Tested: keeping these rows in training helps the model on market plates.",
        "Original rows are mostly fixed price bands (e.g. 3-digit = 10,000 JOD). OpenSooq rows are real, varied market prices.",
        "repeated_block also counts all-same numbers (e.g. 55, 11111). Kept as in the original.",
    ]})
    with pd.ExcelWriter(out_xlsx) as w:
        clean_rows.to_excel(w, sheet_name="Training data", index=False)
        aside.to_excel(w, sheet_name="Set aside", index=False)
        os_aside.to_excel(w, sheet_name="OpenSooq set aside", index=False)
        guide.to_excel(w, sheet_name="Column guide", index=False)
        notes.to_excel(w, sheet_name="Data notes", index=False)
    print(notes.Note.str.cat(sep="\n"))
    print("\nOpenSooq set-aside reasons:\n", os_aside.reason.str.replace(r"\(\d+ JOD\)", "", regex=True).value_counts().to_string())
    print("\nSet aside after merge:\n", aside[["plate", "price_jod", "source", "reason"]].to_string(index=False))


def date_str(raw):
    d = raw.date.dropna()
    return f"2026-11-20 (listings dated {d.min()} to {d.max()})"


if __name__ == "__main__":
    main(*sys.argv[1:4])
