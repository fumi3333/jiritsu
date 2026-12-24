"""月ごとの一覧を前の月と比べ、増えた所・外れた所・変わった所を data/tokyo/changes.csv に書く。

コードが同じなら同じ所とみなす。運営者の変更などでコードが変わると「外れた」と「増えた」の
両方に出るので、「外れた」は閉院・閉店を意味しない。
"""
import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "data/tokyo"
KINDS = ("byouin", "yakkyoku", "houkan")
COLUMNS = ["as_of", "kind", "change", "code", "name", "municipality", "address", "before"]


def load(month, kind):
    with open(month / f"{kind}.csv", encoding="utf-8", newline="") as f:
        return {r["code"]: r for r in csv.DictReader(f)}


def squash(s):
    return "".join(s.split())


def compare(prev, cur, as_of, kind):
    out = []

    def add(change, r, before=""):
        out.append(dict(as_of=as_of, kind=kind, change=change, code=r["code"], name=r["name"],
                        municipality=r["municipality"], address=r["address"], before=before))

    for code in sorted(cur.keys() - prev.keys()):
        add("増えた", cur[code])
    for code in sorted(prev.keys() - cur.keys()):
        add("外れた", prev[code])
    for code in sorted(cur.keys() & prev.keys()):
        for col, label in (("name", "名称が変わった"), ("address", "所在地が変わった")):
            if squash(cur[code][col]) != squash(prev[code][col]):
                add(label, cur[code], prev[code][col])
    return out


def main():
    months = sorted(m for m in ROOT.iterdir()
                    if m.is_dir() and all((m / f"{k}.csv").exists() for k in KINDS))
    rows = []
    for a, b in zip(months, months[1:]):
        for kind in KINDS:
            cur = load(b, kind)
            rows += compare(load(a, kind), cur, next(iter(cur.values()))["as_of"], kind)
    with open(ROOT / "changes.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(len(rows), dict(Counter(r["change"] for r in rows)))


if __name__ == "__main__":
    main()
