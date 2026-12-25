"""都の申請書の様式（Excel）が差し替わったら、失敗で知らせる。

画面の印刷用の下地は、都の様式から作った画像。都が様式を替えたのに気づかないと、
古い様式を印刷させてしまう。data/forms_tokyo.json は、下地と見比べて同じだと確かめた版の記録。

  python scripts/check_forms.py            都のページの今の版と、記録を比べる（違えば終了コード1）
  python scripts/check_forms.py accept     見比べたあとで、今の版を記録し直す

違っていたら：新しい様式の4枚を画面の下地（form/ と form/nd/）と見比べ、変わっていれば
form_gen で作り直してから accept する。見比べずに accept しない。
"""
import datetime
import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urljoin

PAGE = "https://www.fukushi.metro.tokyo.lg.jp/shougai/nichijo/tsuuin/seishintsuuin"
RECORD = Path(__file__).resolve().parent.parent / "data/forms_tokyo.json"
UA = {"User-Agent": "Mozilla/5.0 (shinsei archive; https://github.com/fumi3333)"}


def ask(url, method="GET"):
    for n in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA, method=method), timeout=60) as r:
                return r.read(), r.headers
        except OSError as e:
            if n == 2:
                sys.exit(f"都のページにつながらず、様式を確かめられなかった: {url} {e}")
            time.sleep(10)


def current():
    html = ask(PAGE)[0].decode("utf-8", "replace")
    links = sorted({urljoin(PAGE, h) for h in re.findall(r'href="([^"]*shinsei[^"]*xlsx[^"]*)"', html)})
    out = {}
    for url in links:
        head = ask(url, "HEAD")[1]
        out[url.rsplit("/", 1)[-1]] = {"modified": head.get("Last-Modified", ""), "size": head.get("Content-Length", "")}
    return out


def main():
    now = current()
    if len(now) < 2:
        sys.exit(f"都のページに様式のExcelが2つ見つからない（{list(now)}）。ページの作りが変わったか、様式が外れた: {PAGE}")
    if sys.argv[1:] == ["accept"]:
        RECORD.write_text(json.dumps({"page": PAGE, "compared_on": datetime.date.today().isoformat(), "files": now},
                                     ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("記録した", list(now))
        return
    old = json.loads(RECORD.read_text(encoding="utf-8"))["files"]
    diff = [f"{k}: {old.get(k)} → {now.get(k)}" for k in sorted(old.keys() | now.keys()) if old.get(k) != now.get(k)]
    if diff:
        sys.exit("都の申請書の様式が差し替わった。画面の下地と見比べること\n" + "\n".join(diff))
    print("様式は記録と同じ", list(now))


if __name__ == "__main__":
    main()
