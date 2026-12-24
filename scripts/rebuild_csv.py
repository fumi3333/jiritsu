"""data/raw/tokyo に保存した元ファイルから、data/tokyo の CSV を全部の月で作り直す。

変換の仕方を直したとき（例: 2026-12-25 の先頭0の補完）に使う。都のサイトには取りに行かない。
"""
import csv

from fetch_tokyo import COLUMNS, MAIN, ROOT, normalize, read_rows

for month in sorted((ROOT / "data/tokyo").iterdir()):
    if not month.is_dir():
        continue
    for kind in MAIN:
        dest = month / f"{kind}.csv"
        with open(dest, encoding="utf-8", newline="") as f:
            old = list(csv.DictReader(f))
        raw = next((ROOT / "data/raw/tokyo" / month.name).glob(f"{kind}.xls*"))
        rows = normalize(read_rows(raw.read_bytes()), kind, old[0]["as_of"], old[0]["source_url"])
        if len(rows) != len(old):
            raise SystemExit(f"{month.name} {kind}: 件数が変わった {len(old)} → {len(rows)}")
        with open(dest, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)
        print(month.name, kind, len(rows))
