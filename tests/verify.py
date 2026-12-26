import csv
import hashlib
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

scaled = {"peak", "price", "ask", "bid", "prev_close", "close", "max_high", "max_price"}
text = {
    "week",
    "company",
    "first_day",
    "last_day",
    "symbol",
    "markets",
    "time",
    "part",
    "first",
    "last",
}


def load(path, legacy=False):
    with path.open(encoding="utf-8-sig", newline="") as f:
        header, *rows = csv.reader(f)

    def value(key, v):
        if key in text or v == "":
            return v
        return Decimal(v) / (1000 if legacy and key in scaled else 1)

    return header, Counter(
        tuple(value(k, v) for k, v in zip(header, row, strict=True)) for row in rows
    )


def digest(path, legacy=False):
    header, rows = load(path, legacy)
    normalized = sorted(
        [str(v.normalize()) if isinstance(v, Decimal) else v for v in row]
        for row in rows.elements()
    )
    return hashlib.sha256(json.dumps([header, normalized]).encode()).hexdigest()


if __name__ == "__main__":
    expected = json.loads(Path(__file__).with_name("expected.json").read_text())
    directory = Path(sys.argv[1])
    legacy = "--legacy" in sys.argv
    actual = {p.name: digest(p, legacy) for p in directory.glob("*.csv")}
    bad = [
        key
        for key in sorted(expected.keys() | actual.keys())
        if expected.get(key) != actual.get(key)
    ]
    if bad or len(expected) != 22:
        raise SystemExit(f"CSV mismatch: {bad}")
    print(directory, "22 exports match")
