"""data/tokyo の最新月から、画面用の JSON を作る。

出力: site/data.json
  {"as_of": "YYYY-MM-DD", "kinds": {...}, "munis": [...], "rows": [[kind, muni_idx, name, address, phone, designated_on, code], ...],
   "gone": [[kind, name, municipality, 載らなくなった月, 続きとみられる所の名前, その所在地は同じか], ...],
   "renamed": [[kind, code, 前の名前, 今の名前で載り始めた月], ...]}
区市町村ごとに分けず1ファイルにしているのは、選んだ区がサーバーに伝わらないようにするため。

「最新月」は、本体3種（薬局・病院・訪問看護）の CSV が全部そろっている
一番新しい月とする。取得に失敗して中身の無い月フォルダがあっても、
その月では作らず、そろっている直近の月で作る（2026-12-02 追加）。
"""
import csv
import json
import sys
import unicodedata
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


def squash(s):
    s = "".join(unicodedata.normalize("NFKC", s).split())
    return "".join("-" if c in "－−‐―" else c for c in s).lower()


def load_gone(rows, munis):
    """一覧から外れた病院・薬局。名前で探した人に、いつの一覧から無いかを伝えるために使う。

    外れた所の半分近くは、同じ名前のまま新しいコードで載り直している。
    今の一覧に同じ区市町村・同じ名前であるものは「載っていない」と言うと誤りなので除く。
    訪問看護は画面の検索の対象ではないので入れない。
    """
    with open(ROOT / "data/tokyo/changes.csv", encoding="utf-8", newline="") as f:
        changes = list(csv.DictReader(f))
    codes = {(r[0], r[6].zfill(7)) for r in rows}
    names = {(r[0], munis[r[1]], squash(r[2])) for r in rows}
    added = {(c["kind"], c["code"]) for c in changes if c["change"] == "増えた"}
    at = {}
    for r in rows:
        at.setdefault((r[0], squash(r[3])), []).append(r)
    gone = {}
    for c in changes:
        kind, name = c["kind"], squash(c["name"])
        if c["change"] != "外れた" or kind == "houkan":
            continue
        if (kind, c["code"]) in codes or (kind, c["municipality"], name) in names:
            continue
        here = at.get((kind, squash(c["address"])), [])
        if any(name in squash(r[2]) for r in here):
            continue  # 法人名が付いただけなら、今の検索で見つかる
        new = [r[2] for r in here if (kind, r[6].zfill(7)) in added]
        # 名前の頭の法人名が取れて載り直した所（所在地が変わったものもある）
        short = [r for r in rows if r[0] == kind and munis[r[1]] == c["municipality"]
                 and name.endswith(squash(r[2]))
                 and any(w in name[:-len(squash(r[2]))] for w in ("法人", "会社"))]
        if len(short) == 1:
            new = [short[0][2]]
        gone[kind, c["municipality"], name] = [kind, c["name"], c["municipality"], c["as_of"][:7],
                                               new[0] if len(new) == 1 else "",
                                               int(any(r[2] in new for r in here))]
    return list(gone.values())


def load_renamed(rows):
    """名前が変わった病院・薬局。前の名前で探した人にも、今の名前の所が出るようにする。

    前の名前が今の名前に含まれるもの（前に法人名が付いただけ等）は、今の検索で見つかるので入れない。
    """
    now = {(r[0], r[6].zfill(7)): squash(r[2]) for r in rows}
    out = {}
    with open(ROOT / "data/tokyo/changes.csv", encoding="utf-8", newline="") as f:
        for c in csv.DictReader(f):
            key = c["kind"], c["code"]
            if c["change"] != "名称が変わった" or c["kind"] == "houkan" or key not in now:
                continue
            if squash(c["before"]) not in now[key]:
                out[*key, squash(c["before"])] = [*key, c["before"], c["as_of"][:7]]
    return list(out.values())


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
    out = {"as_of": as_of, "kinds": KINDS, "munis": munis, "rows": rows,
           "gone": load_gone(rows, munis), "renamed": load_renamed(rows)}
    dest = ROOT / "site/data.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{as_of} {len(rows)}件 外れた所{len(out['gone'])}件 {len(munis)}区市町村 {dest.stat().st_size // 1024}KB")
    generate_muni_pages(munis, rows, as_of)
    update_sitemap(as_of, munis)


def generate_muni_pages(munis, rows, as_of):
    """区市町村ごとの静的ページを site/muni/<区市町村名>/index.html に作る。

    トップの検索は JS 描画で、検索エンジンには機関名が読めなかった。
    「自立支援医療 ○○区 薬局」のような地名検索の受け皿として、
    全機関を静的 HTML で出す（2026-12-02 追加）。
    """
    import html
    from urllib.parse import quote

    base = "https://fumiproject.dev/jiritsu"
    by_muni = {i: [] for i in range(len(munis))}
    for r in rows:
        by_muni[r[1]].append(r)
    nav = "　".join(
        f'<a href="../{quote(m)}/">{html.escape(m)}</a>' for m in munis)
    for idx, muni in enumerate(munis):
        mrows = by_muni[idx]
        counts = {k: sum(1 for r in mrows if r[0] == k) for k in KINDS}
        total = len(mrows)
        sections = []
        for kind, label in KINDS.items():
            items = [r for r in mrows if r[0] == kind]
            if not items:
                continue
            lis = []
            for r in items:
                tel = "".join(c for c in r[4] if c.isdigit())
                phone = (f'　<a href="tel:{tel}">{html.escape(r[4])}</a>'
                         if r[4] else "")
                lis.append(f"<li>{html.escape(r[2])}<br>"
                           f"{html.escape(r[3])}{phone}</li>")
            sections.append(f"<h2>{label}（{len(items)}件）</h2>\n<ul>\n"
                            + "\n".join(lis) + "\n</ul>")
        title = (f"{muni}の自立支援医療（精神通院）の指定薬局・病院・訪問看護"
                 f"｜全{total}件")
        desc = (f"東京都{muni}で自立支援医療（精神通院医療）が使える指定機関"
                f"の一覧です。薬局{counts['yakkyoku']}件・病院・診療所"
                f"{counts['byouin']}件・訪問看護{counts['houkan']}件"
                f"（{as_of}時点、東京都福祉局の公開データより）。")
        page = f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{base}/muni/{quote(muni)}/">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{base}/muni/{quote(muni)}/">
<style>
body {{ font: 16px/1.8 "Noto Sans JP", system-ui, sans-serif; margin: 0; color: #1a1a1c; }}
main {{ max-width: 760px; margin: 0 auto; padding: 24px 16px 64px; }}
h1 {{ font-size: 1.5rem; line-height: 1.4; }}
h2 {{ font-size: 1.15rem; margin: 36px 0 8px; }}
ul {{ padding-left: 1.2em; }}
li {{ margin-bottom: 10px; }}
a {{ color: #0b4fb3; }}
.meta, footer {{ color: #4d4f55; font-size: 0.92rem; }}
</style>
</head>
<body>
<main>
<p><a href="../../">← 自立支援医療の指定機関をさがす（トップ）</a></p>
<h1>{html.escape(muni)}の自立支援医療（精神通院）の指定機関</h1>
<p class="meta">{desc}</p>
<p>このページは静的な一覧です。条件を絞って探す場合は
<a href="../../">トップの検索</a>を使ってください。</p>
{chr(10).join(sections)}
<h2>他の区市町村</h2>
<p>{nav}</p>
<footer>
<p>データ: {as_of}時点 東京都福祉局「指定自立支援医療機関（精神通院医療）一覧」（CC BY 4.0）</p>
<p><a href="../../about/">このサイトについて</a>　作成: <a href="https://fumiproject.dev/">ZAX</a></p>
</footer>
</main>
</body>
</html>
"""
        dest = ROOT / "site/muni" / muni / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page, encoding="utf-8")
    print(f"muni pages: {len(munis)}件")


def update_sitemap(as_of, munis):
    """site/sitemap.xml を、固定5ページ＋区市町村ページで組み直す。

    lastmod はデータの時点（as_of）にそろえる。データが月次で変わるのに
    lastmod が古いままだと再クロール間隔が伸びるため、data.json の生成に
    連動させる（2026-12-02 追加・同日に区市町村ページ対応）。
    """
    from urllib.parse import quote

    base = "https://fumiproject.dev/jiritsu"
    fixed = [
        (f"{base}/", "weekly", "1.0"),
        (f"{base}/about/", "monthly", "0.6"),
        (f"{base}/osaka/", "monthly", "0.6"),
        (f"{base}/kyoto/", "monthly", "0.6"),
        (f"{base}/hamamatsu/", "monthly", "0.6"),
    ]
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, freq, pr in fixed:
        lines.append(f"  <url><loc>{loc}</loc><lastmod>{as_of}</lastmod>"
                     f"<changefreq>{freq}</changefreq><priority>{pr}</priority></url>")
    for m in munis:
        lines.append(f"  <url><loc>{base}/muni/{quote(m)}/</loc>"
                     f"<lastmod>{as_of}</lastmod><changefreq>monthly</changefreq>"
                     f"<priority>0.7</priority></url>")
    lines.append("</urlset>")
    path = ROOT / "site/sitemap.xml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"sitemap: {len(fixed) + len(munis)} URL, lastmod {as_of}")


if __name__ == "__main__":
    main()
