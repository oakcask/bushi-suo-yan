"""青空文庫の XHTML から、表記別・作品別のルビ用例を集計する。"""
import argparse
import csv
import hashlib
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
CACHE = HERE.parent / ".ruby-corpus"
SOURCES = HERE / "ruby-sources.json"
TABLE = HERE / "ruby-corpus.tsv"
HAN = re.compile(r"[々〇㐀-䶿一-鿿豈-﫿\U00020000-\U000323af]+")
PLAIN = "ルビなし"
SKIP = "範囲外"


def source_bytes(source, offline):
    url = source["url"]
    if not re.fullmatch(r"https://www.aozora.gr.jp/cards/\d+/files/\d+_\d+.html", url):
        raise ValueError(f"本文URLを確認してください {url}")
    path = CACHE / url.rsplit("/", 1)[1]
    if path.exists():
        data = path.read_bytes()
    elif offline:
        raise FileNotFoundError(f"未取得の本文 {path.name}")
    else:
        time.sleep(1)
        with urllib.request.urlopen(url, timeout=45) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != source["sha256"]:
        raise ValueError(f"収録時の本文と異なります。底本と更新内容を確認してください {url}")
    if not path.exists():
        path.write_bytes(data)
    return data


def parse_xhtml(data):
    """本文と、本文中の各親文字位置からルビ範囲・読みへの対応を返す。"""
    root = ET.fromstring(data.decode("cp932").replace("&nbsp;", " "))
    main = root.find(".//*[@class='main_text']")
    if main is None:
        raise ValueError("青空文庫の本文がありません")
    parts, ruby = [], {}
    pos = 0

    def append(text):
        nonlocal pos
        parts.append(text)
        pos += len(text)

    def walk(node):
        tag = node.tag.split("}")[-1]
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "br", "img") or node.get("class") == "notes":
            append("\n")
            return
        if tag == "ruby":
            base = node.find("{*}rb")
            rt = node.find("{*}rt")
            if len(node.findall("{*}rb")) != 1 or len(node.findall("{*}rt")) != 1:
                raise ValueError("未対応のルビ構造です")
            if len(base) or len(rt):
                append("\n")  # 外字をまたいで親文字を連結しない
                return
            text = base.text or ""
            end = pos + len(text)
            for i in range(pos, end):
                ruby[i] = (pos, end, rt.text or "")
            append(text)
            return
        append(node.text or "")
        for child in node:
            walk(child)
            append(child.tail or "")
        if tag in ("div", "p"):
            append("\n")

    walk(main)
    return "".join(parts), ruby


def observed(text, ruby, start, end):
    """送り仮名を含む語全体の読みを復元。複合語の一部や部分ルビは保留。"""
    if ((HAN.fullmatch(text[start:start+1]) and HAN.fullmatch(text[start-1:start]))
            or (HAN.fullmatch(text[end-1:end]) and HAN.fullmatch(text[end:end+1]))):
        return SKIP
    covered = False
    bare = False
    reading = []
    i = start
    while i < end:
        if i in ruby:
            left, right, kana = ruby[i]
            if left != i or right > end or not kana:
                return SKIP
            reading.append(kana)
            covered = True
            i = right
        else:
            if HAN.fullmatch(text[i]):
                bare = True
            reading.append(text[i])
            i += 1
    if not covered:
        return PLAIN
    return SKIP if bare else "".join(reading)


@dataclass
class Evidence:
    first: str = ""
    counts: Counter = field(default_factory=Counter)
    skipped: int = 0

    def add(self, value):
        if value == SKIP:
            self.skipped += 1
        else:
            self.first = self.first or value
            self.counts[value] += 1


def collect(sources, words, offline, *, kanji_runs=False):
    # 長い登録語内にある短い語を二重に数えない。
    pattern = HAN
    if not kanji_runs:
        pattern = re.compile("|".join(map(re.escape, sorted(words, key=lambda w: (-len(w), w)))))
    result = defaultdict(Evidence)
    seen = set()
    for source in sources:
        if source["url"] in seen:
            raise ValueError(f"重複した本文 {source['url']}")
        seen.add(source["url"])
        text, ruby = parse_xhtml(source_bytes(source, offline))
        for match in pattern.finditer(text):
            if kanji_runs and match.group() not in words:
                continue
            key = match.group(), source["author"], source["work"]
            result[key].add(observed(text, ruby, *match.span()))
    return result


def unregistered_table(words, group=None):
    """保存済みの比較作品が揃う場合だけ、独立した漢字列を表記で比較する。"""
    if not words:
        return {}
    sources = [s for s in json.loads(SOURCES.read_text(encoding="utf-8"))
               if group is None or s["group"] == group]
    if not all((CACHE / s["url"].rsplit("/", 1)[1]).is_file() for s in sources):
        return {}
    table = {word: {} for word in words}
    for (word, author, work), ev in collect(sources, words, True, kanji_runs=True).items():
        table[word][author, work] = ev
    return table


def write_table(path, words, result):
    # 用例のない表記も残し、未集計と区別する。
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow(["表記", "作家", "作品", "初出", "範囲外", "読み別件数"])
        for word in sorted(words - {key[0] for key in result}):
            writer.writerow([word, "", "", "", 0, "{}"])
        for (word, author, work), ev in sorted(result.items()):
            writer.writerow([word, author, work, ev.first, ev.skipped,
                             json.dumps(ev.counts, ensure_ascii=False, sort_keys=True)])


def read_table(path, group=None):
    accepted = None
    if group:
        sources = json.loads(SOURCES.read_text(encoding="utf-8"))
        accepted = {(s["author"], s["work"]) for s in sources if s["group"] == group}
        if not accepted:
            raise ValueError("収録区分は " + "、".join(sorted({s["group"] for s in sources})))
    table = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as src:
        rows = csv.reader(src, delimiter="\t")
        next(rows)
        for word, author, work, first, skipped, counts in rows:
            works = table[word]
            if author and (accepted is None or (author, work) in accepted):
                works[author, work] = Evidence(first, Counter(json.loads(counts)), int(skipped))
    return dict(table)


def normalize(text):
    return "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in text)


SCORE_COLUMNS = ["ルビ参考点", "採点対象", "作家数", "作品数", "初出ルビ/初出比較数",
                 "ルビ/比較用例", "範囲外", "青空文庫の読み別件数"]


def score(works, entry):
    if works is None:
        return ("—", "未集計", 0, 0, "0/0", "0/0", 0, "")
    target = None
    if entry and entry["status"] == "documented" and any(s.get("reading") for s in entry["segments"]):
        target = normalize("".join(s.get("reading", s["text"]) for s in entry["segments"]))
    by_author = defaultdict(list)
    readings = Counter()
    marked = total = first_marked = first_total = skipped = 0
    for (author, work), ev in works.items():
        skipped += ev.skipped
        annotated = 0
        for reading, count in ev.counts.items():
            if reading != PLAIN:
                readings[reading] += count
                if target is None or normalize(reading) == target:
                    annotated += count
        n = annotated + ev.counts[PLAIN]
        if not n:
            continue
        marked += annotated
        total += n
        rate = annotated / n
        if ev.first == PLAIN or target is None or normalize(ev.first) == target:
            first_total += 1
            first_marked += int(ev.first != PLAIN)
            rate = (rate + int(ev.first != PLAIN)) / 2
        by_author[author].append(rate)
    points = round(100 * mean(mean(v) for v in by_author.values()), 1) if total else "—"
    basis = ("読み照合" if target else "表記のみ") if total else "比較例なし"
    return (points, basis, len(by_author), sum(map(len, by_author.values())),
            f"{first_marked}/{first_total}", f"{marked}/{total}", skipped,
            "、".join(f"{r}×{n}" for r, n in readings.most_common()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="保存済みの本文だけで再集計")
    parser.add_argument("--output", type=Path, default=TABLE, help="集計表の保存先")
    args = parser.parse_args()
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    entries = json.loads((HERE.parent / "docs/reference/ruby-lexicon.json").read_text(encoding="utf-8"))
    words = {e["surface"] for e in entries["entries"]}
    if not words or "" in words or len(words) != len(entries["entries"]):
        parser.error("単語帳の空の表記または重複を確認してください")
    CACHE.mkdir(exist_ok=True)
    result = collect(sources, words, args.offline)
    write_table(args.output, words, result)
    print(f"{len(sources)}ファイル、{len({s['author'] for s in sources})}作家、"
          f"{len({(s['author'], s['work']) for s in sources})}作品、{len(words)}表記")


if __name__ == "__main__":
    main()
