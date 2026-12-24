"""東京都の指定自立支援医療機関（精神通院）一覧を取得して保存する。

使い方:
  python scripts/fetch_tokyo.py            # 都のページに今載っている版を取る
  python scripts/fetch_tokyo.py 20260401   # ファイル名の日付を指定して取る（過去分の回収用）

保存先:
  data/raw/tokyo/YYYY-MM/   都が配っている元ファイル（そのまま）
  data/tokyo/YYYY-MM/       共通の形にそろえた CSV

取得方法（2026-12-02 変更）:
  都はファイル名の付け方を月によって変える（例: 2026-11 は
  "20251101_seishin_byouin-xlsx-xlsx"、2026-12 は "20261201_seishin_byouin-2-xlsx"）。
  そのためファイル名を組み立てて取りに行く方式はやめ、都のページに実際に
  貼られているダウンロードリンク（href）を拾って、その URL をそのまま使う。
  種別の判定はファイル名に含まれる語（seishin_byouin / seishin_yakkyoku /
  seishin_houkan / byouinshinki / yakkyokushinki / houkanshinki）だけで行い、
  末尾の付け方が変わっても追従できるようにする。
  ページからリンクが見つからない種別だけ、旧来の候補名でも試す（過去分回収用）。
  本体3種（病院・薬局・訪問看護）のどれか1つでも取れなかった場合は、
  中途半端な月のフォルダを残さず、エラーで終了する。
"""
import csv
import datetime
import io
import re
import sys
import urllib.request
from pathlib import Path

import openpyxl
import xlrd

PAGE = "https://www.fukushi.metro.tokyo.lg.jp/shougai/jigyo/shougaifukushi/iryoshiteijoho_s"
BASE = "https://www.fukushi.metro.tokyo.lg.jp/documents/d/fukushi/"
ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0 (shinsei archive; https://github.com/fumi3333)"}

# 種別判定用の語。ファイル名にこの語が含まれていればその種別とみなす。
# 新規分（〜shinki）を先に判定すること（byouinshinki に byouin が含まれるため、
# 判定はこの辞書の並び順どおりに行う）。
KIND_WORDS = {
    "shinki_byouin": "byouinshinki",
    "shinki_yakkyoku": "yakkyokushinki",
    "shinki_houkan": "houkanshinki",
    "byouin": "seishin_byouin",
    "yakkyoku": "seishin_yakkyoku",
    "houkan": "seishin_houkan",
}
# ページから見つからなかった場合の予備候補（過去に実在した末尾。過去分回収用）
LEGACY_SUFFIXES = {
    "byouin": ["seishin_byouin-xlsx-xlsx", "seishin_byouin-2-xlsx", "seishin_byouin-xlsx"],
    "yakkyoku": ["seishin_yakkyoku-xlsx-xlsx", "seishin_yakkyoku-xlsx"],
    "houkan": ["seishin_houkan-xlsx-xlsx", "seishin_houkan-xlsx-xlsx-1", "seishin_houkan-xlsx"],
    "shinki_byouin": ["byouinshinki-xls-xls", "byouinshinki-xls-1", "byouinshinki-xls", "byouinshinki-2-xls"],
    "shinki_yakkyoku": ["yakkyokushinki-xlsx-xlsx", "yakkyokushinki-xlsx-1"],
    "shinki_houkan": ["houkanshinki-xls-xls", "houkanshinki-xls-1"],
}
MAIN = ("byouin", "yakkyoku", "houkan")
COLUMNS = ["code", "name", "postal_code", "municipality", "address", "phone",
           "designated_on", "renewed_on", "kind", "as_of", "source_url"]

ZEN = str.maketrans("０１２３４５６７８９", "0123456789")
ERA = {"令和": 2018, "平成": 1988, "昭和": 1925}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def wareki_to_iso(s):
    """「令和７年１月１日」→「2025-01-01」。読めなければ空文字。"""
    if s is None:
        return ""
    if isinstance(s, datetime.datetime):
        return s.date().isoformat()
    m = re.match(r"(令和|平成|昭和)(元|\d+)年(\d+)月(\d+)日", str(s).translate(ZEN).replace(" ", ""))
    if not m:
        return ""
    year = 1 if m.group(2) == "元" else int(m.group(2))
    return datetime.date(ERA[m.group(1)] + year, int(m.group(3)), int(m.group(4))).isoformat()


def code7(v, kind):
    """医療機関コードは7桁。病院と薬局は都の Excel で数値になっていて先頭の0が落ちるので、7桁に戻す。

    訪問看護は7で始まるコードなので、桁が足りなくても補わない（都の表記のまま残す）。
    """
    s = str(int(v)) if isinstance(v, float) else str(v).strip()
    return s.zfill(7) if s.isdigit() and kind != "houkan" else s


def read_rows(blob):
    if blob[:2] == b"PK":
        ws = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True).worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    sh = xlrd.open_workbook(file_contents=blob).sheet_by_index(0)
    return [sh.row_values(i) for i in range(sh.nrows)]


def normalize(rows, kind, as_of, url):
    out = []
    for r in rows:
        if not r or not isinstance(r[0], (int, float)) or r[1] in (None, ""):
            continue
        muni = str(r[4] or "").strip()
        out.append({
            "code": code7(r[1], kind),
            "name": str(r[2] or "").replace("　", " ").strip(),
            "postal_code": str(r[3] or "").strip(),
            "municipality": re.sub(r"^\d+", "", muni),
            "address": str(r[5] or "").strip(),
            "phone": str(r[6] or "").strip(),
            "designated_on": wareki_to_iso(r[7]),
            "renewed_on": wareki_to_iso(r[8]) if len(r) > 8 else "",
            "kind": kind,
            "as_of": as_of,
            "source_url": url,
        })
    return out


def page_links():
    """都のページに貼られている一覧ファイルへのリンクを {stamp: {kind: url}} で返す。

    ファイル名の末尾（-xlsx-xlsx / -2-xlsx / -xlsx 等）は見ず、日付と種別の語
    だけで判定する。PDF は対象外（xls を含むものだけを Excel とみなす）。
    """
    html = get(PAGE).decode("utf-8", "ignore")
    found = {}
    for href in re.findall(r'href="([^"]*/documents/d/fukushi/[^"]+)"', html):
        name = href.rsplit("/", 1)[-1]
        m = re.match(r"(\d{8})_(.+)", name)
        if not m or "pdf" in name or "xls" not in name:
            continue
        stamp, rest = m.group(1), m.group(2)
        for kind, word in KIND_WORDS.items():
            if word in rest:
                url = href if href.startswith("http") else (
                    "https://www.fukushi.metro.tokyo.lg.jp" + href)
                found.setdefault(stamp, {}).setdefault(kind, url)
                break
    return found


def current_stamp(links):
    stamps = [s for s, kinds in links.items()
              if any(k in kinds for k in MAIN)]
    if not stamps:
        sys.exit("都のページから一覧ファイルのリンクを見つけられませんでした")
    return max(stamps)


def fetch(stamp, links=None):
    as_of = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}"
    month = as_of[:7]
    urls = dict((links or {}).get(stamp, {}))

    # まず全種別ぶんをダウンロードだけする（本体が揃うまで何も書き出さない）
    blobs = {}
    for kind in KIND_WORDS:
        candidates = []
        if kind in urls:
            candidates.append(urls[kind])
        candidates += [BASE + f"{stamp}_{s}" for s in LEGACY_SUFFIXES[kind]
                       if BASE + f"{stamp}_{s}" not in candidates]
        for url in candidates:
            try:
                blobs[kind] = (url, get(url))
                break
            except Exception:
                continue
        if kind not in blobs:
            print(f"{month} {kind}: 取得できませんでした")

    missing_main = [k for k in MAIN if k not in blobs]
    if missing_main:
        sys.exit(f"{month} 本体が取得できませんでした: {', '.join(missing_main)}。"
                 "月のフォルダは作らず終了します")

    raw_dir = ROOT / "data/raw/tokyo" / month
    out_dir = ROOT / "data/tokyo" / month
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    for kind, (url, blob) in blobs.items():
        ext = "xlsx" if blob[:2] == b"PK" else "xls"
        (raw_dir / f"{kind}.{ext}").write_bytes(blob)
        if kind in MAIN:
            rows = normalize(read_rows(blob), kind, as_of, url)
            with open(out_dir / f"{kind}.csv", "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=COLUMNS)
                w.writeheader()
                w.writerows(rows)
            print(f"{month} {kind}: {len(rows)}件")
        else:
            print(f"{month} {kind}: 元ファイルを保存")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        fetch(sys.argv[1])
    else:
        links = page_links()
        fetch(current_stamp(links), links)
