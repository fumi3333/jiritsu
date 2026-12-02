"""data/tokyo の最新月から、画面用の JSON を作る。

出力: site/data.json
  {"as_of": "YYYY-MM-DD", "kinds": {...}, "munis": [...], "rows": [[kind, muni_idx, name, address, phone, designated_on, code], ...]}
区市町村ごとに分けず1ファイルにしているのは、選んだ区がサーバーに伝わらないようにするため。

「最新月」は、本体3種（薬局・病院・訪問看護）の CSV が全部そろっている
一番新しい月とする。取得に失敗して中身の無い月フォルダがあっても、
その月では作らず、そろっている直近の月で作る（2026-12-02 追加）。
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KINDS = {"yakkyoku": "薬局", "byouin": "病院・診療所", "houkan": "訪問看護"}


def latest_complete_month():
    months = sorted((p for p in (ROOT / "data/tokyo").iterdir() if p.is_dir()),
                    reverse=True)
    for month in months:
        if all((month / f"{kind}.csv").exists() for kind in KINDS):
            return month
    sys.exit("本体3種のCSVがそろっている月が data/tokyo にありません")


def main():
    latest = latest_complete_month()
    rows, munis, as_of = [], [], ""
    for kind in KINDS:
        with open(latest / f"{kind}.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                as_of = r["as_of"]
                if r["municipality"] not in munis:
                    munis.append(r["municipality"])
                rows.append([kind, munis.index(r["municipality"]), r["name"], r["address"],
                             r["phone"], r["designated_on"], r["code"]])
    out = {"as_of": as_of, "kinds": KINDS, "munis": munis, "rows": rows}
    dest = ROOT / "site/data.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{as_of} {len(rows)}件 {len(munis)}区市町村 {dest.stat().st_size // 1024}KB")
    update_sitemap(as_of)


def update_sitemap(as_of):
    """site/sitemap.xml の全URLの lastmod をデータの時点に合わせる。

    データが月次で変わるのに lastmod が古いままだと、検索エンジンの
    再クロール間隔が伸びるため、data.json の生成に連動させる
    （2026-12-02 追加）。
    """
    import re
    path = ROOT / "site/sitemap.xml"
    if not path.exists():
        return
    xml = path.read_text(encoding="utf-8")
    if "<lastmod>" in xml:
        xml = re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{as_of}</lastmod>", xml)
    xml = re.sub(r"(</loc>)(?!<lastmod>)", rf"\1<lastmod>{as_of}</lastmod>", xml)
    path.write_text(xml, encoding="utf-8")
    print(f"sitemap lastmod -> {as_of}")


if __name__ == "__main__":
    main()
