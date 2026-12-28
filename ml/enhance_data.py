"""
Enhance the Numrati training Excel.
  - keeps every original column and row value
  - adds new pattern features (from plate_rules.py)
  - adds source / price_type
  - sets aside clear errors and isolated suspicious prices in their own sheet (never deleted)

Usage: python3 enhance_data.py <input.xlsx> <output.xlsx>
"""
import sys
import pandas as pd
from plate_rules import plate_features, plate_tier


def lead_run(s):
    return len(s) - len(s.lstrip(s[0]))


def trail_run(s):
    return len(s) - len(s.rstrip(s[-1]))


def tail_block(s):
    """last 4 digits are a repeated 2-digit block, e.g. 99191 -> 9191."""
    t = s[-4:]
    return int(len(s) >= 5 and t[:2] == t[2:] and t[0] != t[1])


NEW_COLS = {
    "sequence_up":       "1 if digits go up by 1 (e.g. 1234)",
    "sequence_down":     "1 if digits go down by 1 (e.g. 4321)",
    "one_different":     "1 if all digits are the same except one (e.g. 77707, 1112)",
    "n_zeros":           "How many zeros in the number (e.g. 10203 -> 2)",
    "first_digit":       "First digit of the number",
    "last_digit":        "Last digit of the number",
    "leading_run":       "How many same digits at the start (e.g. 77712 -> 3)",
    "trailing_run":      "How many same digits at the end (e.g. 12777 -> 3)",
    "tail_block":        "1 if the last 4 digits are a repeated pair (e.g. 99191 -> 9191)",
    "code_equals_number": "1 if the number is the code itself (e.g. 10-10)",
    "number_starts_with_code": "1 if the number starts with the code (e.g. 14-1452)",
    "pattern_count":     "How many special patterns the plate has",
    "tier":              "Simple level A (most special) to D (normal), from plate_rules.py",
    "source":            "Where the price came from",
    "price_type":        "asked = price set by the seller (not a confirmed sale)",
}


def enhance(df):
    df = df.copy()
    num = df.plate_number.astype(str)
    feats = df.plate.map(plate_features)
    for c in ("sequence_up", "sequence_down", "one_different", "n_zeros",
              "code_equals_number"):
        df[c] = feats.map(lambda f: f[c])
    df["first_digit"] = num.str[0].astype(int)
    df["last_digit"] = num.str[-1].astype(int)
    df["leading_run"] = num.map(lead_run)
    df["trailing_run"] = num.map(trail_run)
    df["tail_block"] = num.map(tail_block)
    df["number_starts_with_code"] = [int(n.startswith(str(c)) and n != str(c))
                                     for c, n in zip(df.plate_code, num)]
    df["pattern_count"] = df[["all_same", "repeated_block", "pairs_pattern", "is_palindrome",
                              "is_sequence", "round_number", "is_birth_year", "one_different",
                              "tail_block", "code_equals_number"]].sum(axis=1)
    df["tier"] = df.plate.map(plate_tier)
    df["source"] = "seller price list"
    df["price_type"] = "asked"
    return df


def set_aside(df):
    """Return (clean, aside). Rules:
       1. 1-digit plate cheaper than the cheapest 2-digit plate -> error
       2. price <= 300 JOD while similar plates (same digit count and same number of
          different digits) have a median of 800+ and almost nobody else has that price
          -> isolated suspicious low price
    """
    reason = pd.Series("", index=df.index)
    min_two = df.loc[df.digit_count == 2, "price_jod"].min()
    reason[(df.digit_count == 1) & (df.price_jod < min_two)] = \
        f"1-digit plate priced below every 2-digit plate (min {min_two:,} JOD): likely typo"
    grp = df.groupby(["digit_count", "unique_digits"]).price_jod
    med = grp.transform("median")
    same_price = df.groupby(["digit_count", "price_jod"]).price_jod.transform("size")
    # a cheap price that is also live on OpenSooq at the same price is a real asking price, not an error
    confirmed = df.get("opensooq_price_jod", pd.Series(index=df.index, dtype=float)) == df.price_jod
    low = (reason == "") & (df.price_jod <= 300) & (med >= 800) & (same_price <= 5) & ~confirmed
    reason[low] = ("suspicious low: " + df.price_jod.astype(str) + " JOD vs usual "
                   + med.astype(int).astype(str) + " JOD for similar plates - check with seller")
    aside = df[reason != ""].assign(reason=reason[reason != ""])
    return df[reason == ""], aside


def main(src, dst):
    raw = pd.read_excel(src, sheet_name="Training data")
    guide = pd.read_excel(src, sheet_name="Column guide")
    df = enhance(raw)
    clean, aside = set_aside(df)
    guide = pd.concat([guide, pd.DataFrame({"Column": list(NEW_COLS), "Meaning": list(NEW_COLS.values())}),
                       pd.DataFrame({"Column": ["reason"], "Meaning": ["(Set aside sheet) why the row was set aside"]})])
    notes = pd.DataFrame({"Note": [
        f"Original rows: {len(raw)}. Training rows: {len(clean)}. Set aside: {len(aside)} (see 'Set aside' sheet, not deleted).",
        "Prices are ONE seller's asking prices, not confirmed sales. The model learns this seller's pricing.",
        "Most prices are fixed bands (e.g. 96% of 3-digit plates = 10,000 JOD), so plates inside a band look the same to the model.",
        "Code 1 prices vary much more than other codes; they may come from a different seller.",
        "repeated_block also counts all-same numbers (e.g. 55, 11111). Kept as in the original.",
        "To improve: add columns source, price_type (asked/sold), date; add more normal plates and more rows for codes 23-30.",
    ]})
    with pd.ExcelWriter(dst) as w:
        clean.to_excel(w, sheet_name="Training data", index=False)
        aside.to_excel(w, sheet_name="Set aside", index=False)
        guide.to_excel(w, sheet_name="Column guide", index=False)
        notes.to_excel(w, sheet_name="Data notes", index=False)
    print(f"rows {len(raw)} -> training {len(clean)}, set aside {len(aside)}, columns {raw.shape[1]} -> {df.shape[1]}")
    print(aside[["plate", "price_jod", "reason"]].to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
