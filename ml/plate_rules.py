"""
Numrati - plate rules for the Smart Price Estimation model.

Three groups of rules:
  1. Format rules   - is this a valid Jordanian plate?           -> check_plate()
  2. Pattern rules  - what makes this number special? (features)  -> plate_features()
  3. Tier rule      - simple "how special" level (baseline)       -> plate_tier()
  4. Price rules    - is this listing's price suspicious?         -> flag_prices()

Rules describe the plate. They never set a price themselves:
the price for each pattern is learned from the Excel data.
"""
import re
from collections import Counter

# ---------------------------------------------------------------- 1. format
PLATE_RE = re.compile(r"^\s*(\d{1,2})\s*[-/ ]\s*(\d{1,5})\s*$")


def parse_plate(text):
    """'10-77777' -> (10, '77777'). Returns None if the format is wrong."""
    m = PLATE_RE.match(str(text))
    if not m:
        return None
    code, number = m.group(1), m.group(2)
    if number.startswith("0"):          # plate numbers do not start with 0
        return None
    return int(code), number


def check_plate(text):
    """Return '' if valid, else the reason it is not."""
    if parse_plate(text) is None:
        return "bad format (expected code-number, e.g. 10-12345)"
    return ""


# ---------------------------------------------------------------- 2. patterns
def _is_sequence(n, step):
    return len(n) >= 3 and all(int(n[i + 1]) - int(n[i]) == step for i in range(len(n) - 1))


def _repeated_block(n):
    """1212, 123123, 77 77 -> True (number is one block repeated)."""
    L = len(n)
    return any(L % k == 0 and L // k >= 2 and n[:k] * (L // k) == n
               for k in range(1, L // 2 + 1))


def _longest_run(n):
    best = run = 1
    for a, b in zip(n, n[1:]):
        run = run + 1 if a == b else 1
        best = max(best, run)
    return best


def plate_features(text):
    """All pattern rules for one plate, as a dict of numbers (0/1 for yes/no)."""
    code, n = parse_plate(text)
    counts = Counter(n)
    L = len(n)
    f = {
        "code": code,
        "n_digits": L,                                   # shorter = rarer
        "n_unique_digits": len(counts),                  # fewer = more special
        "most_common_digit_count": counts.most_common(1)[0][1],
        "longest_run": _longest_run(n),                  # 77 in 12777 -> 3
        "n_zeros": n.count("0"),
        "all_same": int(L >= 2 and len(counts) == 1),    # 7777
        "sequence_up": int(_is_sequence(n, 1)),          # 1234
        "sequence_down": int(_is_sequence(n, -1)),       # 4321
        "palindrome": int(L >= 3 and n == n[::-1] and len(counts) > 1),  # 12321
        "repeated_block": int(_repeated_block(n) and len(counts) > 1),   # 1212, 123123
        "round": int(L >= 2 and n[0] != "0" and set(n[1:]) == {"0"}),    # 5000
        "aabb": int(L == 4 and n[0] == n[1] and n[2] == n[3] and n[0] != n[2]),  # 1122
        "one_different": int(L >= 3 and len(counts) == 2
                             and min(counts.values()) == 1),             # 77707, 1112
        "code_in_number": int(str(code) in n),           # 10-10010
        "code_equals_number": int(str(code) == n),       # 10-10
    }
    # strong patterns (used by the tier rule)
    f["n_patterns"] = sum(f[k] for k in ("all_same", "sequence_up", "sequence_down",
                                         "palindrome", "repeated_block", "round",
                                         "aabb", "one_different", "code_equals_number"))
    return f


# ---------------------------------------------------------------- 3. tier
def plate_tier(text):
    """
    Simple level, A (most special) to D (normal). Used as the baseline the ML
    must beat, and to group plates when checking prices.
    Starting assumption - to be checked against the real prices.
    """
    f = plate_features(text)
    L, top = f["n_digits"], f["all_same"] or f["round"]
    if L <= 2 or (L <= 4 and top):
        return "A"                       # 7, 55, 777, 5000, 9999
    if L == 3 or (L == 4 and f["n_patterns"]) or (L == 5 and top):
        return "B"                       # 123, 1212, 77777, 50000
    if f["n_patterns"] or f["n_unique_digits"] <= 2:
        return "C"                       # 12321, 11122, 4-digit normal
    if L == 4:
        return "C"
    return "D"                           # 5 digits, no pattern


# ---------------------------------------------------------------- 4. price checks
def flag_prices(df, plate_col="plate", price_col="price"):
    """
    Add a 'flag' column (empty = OK). Flagged rows are SET ASIDE and listed,
    never silently deleted.
      - bad plate format
      - price missing or <= 0
      - duplicate plate (keeps the last row, flags the earlier ones)
      - price < 1/3 of the median of its tier  -> suspicious low (fake cheap ad?)
      - price > 5x the median of its tier      -> suspicious high
    The 1/3 and 5x limits are starting values; we tune them on your data.
    """
    import pandas as pd
    df = df.copy()
    df["flag"] = ""
    bad = df[plate_col].map(check_plate)
    df.loc[bad != "", "flag"] = bad
    price = pd.to_numeric(df[price_col], errors="coerce")
    df.loc[(df.flag == "") & ~(price > 0), "flag"] = "price missing or <= 0"
    dup = df[plate_col].astype(str).str.replace(r"\s", "", regex=True).duplicated(keep="last")
    df.loc[(df.flag == "") & dup, "flag"] = "duplicate plate"
    ok = df.flag == ""
    df.loc[ok, "tier"] = df.loc[ok, plate_col].map(plate_tier)
    med = price[ok].groupby(df.loc[ok, "tier"]).transform("median").reindex(df.index)
    df.loc[ok & (price < med / 3), "flag"] = "suspicious low price"
    df.loc[ok & (price > med * 5), "flag"] = "suspicious high price"
    return df


if __name__ == "__main__":
    examples = ["10-7", "10-55", "10-777", "10-5000", "10-9999", "10-123", "10-1212",
                "10-77777", "10-50000", "10-12321", "10-11122", "10-77707", "10-1122",
                "10-4321", "10-10", "20-123456", "10-48261", "10-3917", "10-0123", "abc"]
    for p in examples:
        err = check_plate(p)
        if err:
            print(f"{p:>10}  INVALID: {err}")
            continue
        f = plate_features(p)
        on = [k for k in ("all_same", "sequence_up", "sequence_down", "palindrome",
                          "repeated_block", "round", "aabb", "one_different",
                          "code_equals_number") if f[k]]
        print(f"{p:>10}  tier {plate_tier(p)}  digits={f['n_digits']} "
              f"unique={f['n_unique_digits']}  {', '.join(on) or '-'}")
