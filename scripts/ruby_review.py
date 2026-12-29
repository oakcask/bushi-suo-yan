"""章本文から、ルビを検討する位置を TSV で出力する。"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from manuscript import parse, review_text

from ruby_corpus import HAN, SCORE_COLUMNS, TABLE, read_table, score, unregistered_table

ROOT = Path(__file__).resolve().parents[1]
KEEP = ("兵甲", "甲兵", "甲斐", "足の甲", "爪の甲", "案内", "案外", "案じ", "実施案")
CONTEXT = {
    "甲": "防具か", "案": "机か", "戈": "武器か字の部分か",
    "秋": "時機を指すか",
    "一行": "文字の行か同行者か",
    "降っ": "降伏か降雨などか",
    "降り": "移動か降雨などか",
    "何日": "日付の「いつ」か日数の「なんにち」か",
    "布衣": "無官の人の「ふい」か衣服の「ほい」か",
}


# Unihan kJoyoKanji=2010 の本表と、同属性が本表の字を指す4字。
JOYO = frozenset("".join((ROOT / "scripts/joyo-kanji.txt").read_text(encoding="utf-8").split()))
JOYO_VARIANTS = frozenset("剥叱填頬")
NO_RUBY_CATEGORIES = {"person", "place", "office"}


def uncommon(char):
    # JIS X 0208 の第1水準は16〜47区。字の難易度を近似する目印。
    encoded = char.encode("euc_jp", errors="replace")
    return char not in "々〇" and not (len(encoded) == 2 and 0xb0 <= encoded[0] <= 0xcf)


def load_entries():
    data = json.loads((ROOT / "docs/reference/ruby-lexicon.json").read_text(encoding="utf-8"))
    if data["schema_version"] != 3:
        raise ValueError("単語帳のバージョンを確認してください")
    entries = {}
    for entry in data["entries"]:
        word = entry["surface"]
        if not word or word in entries or word != "".join(s["text"] for s in entry["segments"]):
            raise ValueError(f"単語帳の表記または分割を確認してください {word!r}")
        entries[word] = entry
    return entries


def matcher(entries):
    words = sorted(set(entries).union(KEEP), key=lambda w: (-len(w), w))
    return re.compile("(?=(" + "|".join(map(re.escape, words)) + "))")


def spans(line, pattern):
    """同じ位置では最長を採用。末尾を越えて交差する語はまとめて保留する。"""
    end = 0
    group = None
    for match in pattern.finditer(line):
        start, stop = match.span(1)
        if start < end:
            if stop > end:
                end = stop
                group = (group[0], end, "交差")
            continue
        if group:
            yield group
        for part in HAN.finditer(line, end, start):
            yield part.start(), part.end(), "未登録"
        group = (start, stop, "一致")
        end = stop
    if group:
        yield group
    for part in HAN.finditer(line, end):
        yield part.start(), part.end(), "未登録"


def classify(line, start, end, kind, entries):
    word = line[start:end]
    if kind == "交差":
        return "要文脈", "照合範囲が交差", ""
    if kind == "未登録":
        rare = "".join(dict.fromkeys(c for c in word if uncommon(c)))
        if rare:
            return "登録検討", f"第1水準外 {rare}", ""
        outside = "".join(dict.fromkeys(c for c in word
                                        if c not in JOYO and c not in JOYO_VARIANTS and c not in "々〇"))
        if outside:
            return "登録検討", f"常用漢字表外 {outside}", ""
        return "通常", "未登録の漢字列", ""
    if word not in entries:
        return "不要", "除外語", ""
    entry = entries[word]
    if entry["category"] in NO_RUBY_CATEGORIES and all(
        char in JOYO or char in JOYO_VARIANTS for char in word
    ):
        return "不要", f"常用漢字のみ（{entry['category']}）", ""
    if entry["status"] == "pending":
        return "読み待ち", entry["category"], ""
    parts = [s for s in entry["segments"] if "reading" in s]
    if not parts:
        return "不要", "単語帳で指定", ""
    reading = " ".join(f'{s["text"]}《{s["reading"]}》' for s in parts)
    if word in CONTEXT:
        return "要文脈", CONTEXT[word], reading
    if HAN.fullmatch(line[start-1:start]) or HAN.fullmatch(line[end:end+1]):
        return "要文脈", "前後に漢字", reading
    if word == "履":
        if line.startswith(("いた", "いて", "かない", "かず", "き", "く", "けば", "こう"), end):
            return "不要", "動詞「履く」", ""
        if not line.startswith(("を", "が", "の", "は", "に", "だ", "ばかり"), end):
            return "要文脈", "履物を指す名詞か", reading
    return "初出", entry["category"], reading


def review(lines, entries, pattern):
    counts = Counter()
    for number, line in enumerate(lines, 1):
        if line.startswith("#"):
            continue
        for start, end, kind in spans(line, pattern):
            word = line[start:end]
            decision, reason, reading = classify(line, start, end, kind, entries)
            key = word, decision
            counts[key] += 1
            occurrence = counts[key]
            if decision == "初出" and occurrence > 1:
                decision, reason = "再出", "章内再出"
            context = line[max(0, start-22):start] + f"【{word}】" + line[end:end+22]
            yield number, start+1, word, decision, reason, reading, occurrence, context


def recommend(word, decision, category, points, basis):
    """読みの確認状況と、ルビを振る目安を分ける。"""
    if decision == "不要" or word == "県丞":
        return "省略"
    if decision == "要文脈":
        return "保留"
    if word in ("掾", "掾史"):
        return "毎回付与"
    if decision == "再出":
        return "個別検討"
    if decision == "登録検討" and basis in ("未集計", "比較例なし"):
        return "付与を優先検討"
    if basis == "未集計":
        return "個別検討"
    if basis == "比較例なし":
        # 常用漢字だけの人名・地名・官職等は classify で「不要」になる。
        if category in NO_RUBY_CATEGORIES:
            return "原則付与"
        if category == "word" and any(HAN.fullmatch(c) and uncommon(c) for c in word):
            return "付与を優先検討"
        return "個別検討"
    if points < 60:
        return "原則省略"
    if points < 80:
        return "個別検討"
    return "原則付与"


def reading_variants(chapters, word_filter):
    occurrences = defaultdict(list)
    for path in chapters:
        label = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        try:
            blocks = parse(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise ValueError(f"{label} {exc}") from exc
        for number, block in enumerate(blocks, 2):
            if block.tag != "p":
                continue
            for ruby in block.findall("ruby"):
                word = ruby.text
                if word_filter is None or word_filter in word:
                    occurrences[word].append((ruby[0].text, f"{label}:{number}"))

    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["表記", "本文の読み", "位置"])
    for word, readings in sorted(occurrences.items()):
        if len({reading for reading, _ in readings}) > 1:
            for reading, location in readings:
                writer.writerow([word, reading, location])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chapters", nargs="*", type=Path, help="章ファイル（省略時は全章）")
    parser.add_argument("--all", action="store_true", help="通常・不要・再出も含める")
    parser.add_argument("--word", help="指定文字列を含む表記を全件表示")
    parser.add_argument("--variants", action="store_true", help="本文で同じ親文字に複数のルビが付く箇所を表示")
    parser.add_argument("--corpus", type=Path, help="指定の作品別集計表だけを使う")
    parser.add_argument("--group", help="比較する収録区分。中国歴史・伝奇、日本歴史・時代、一般小説")
    args = parser.parse_args()
    chapters = args.chapters or sorted((ROOT / "manuscript").glob("chapter-[0-9][0-9].xml"))
    epilogue = ROOT / "manuscript/epilogue.xml"
    if not args.chapters and epilogue.exists():
        chapters.append(epilogue)
    if not chapters:
        parser.error("章ファイルがありません")
    if args.variants:
        if args.all or args.corpus is not None or args.group is not None:
            parser.error("--variants は --all、--corpus、--group と併用できません")
        try:
            reading_variants(chapters, args.word)
        except ValueError as exc:
            parser.error(str(exc))
        return
    entries = load_entries()
    pattern = matcher(entries)
    try:
        table = read_table(args.corpus or TABLE, args.group)
    except ValueError as exc:
        parser.error(str(exc))
    except FileNotFoundError:
        parser.error("集計表がありません。python3 scripts/ruby_corpus.py で再構築できます")
    results = []
    unknown = set()
    for path in chapters:
        label = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        try:
            lines = review_text(path, path.read_text(encoding="utf-8")).splitlines()
        except (ValueError, OSError) as exc:
            parser.error(f"{label} {exc}")
        rows = [row for row in review(lines, entries, pattern) if not args.word or args.word in row[2]]
        results.append((label, rows))
        unknown.update(row[2] for row in rows if row[3] in ("通常", "登録検討") and row[2] not in table)
    if args.corpus is None:
        try:
            table.update(unregistered_table(unknown, args.group))
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    scores = {word: score(works, entries.get(word)) for word, works in table.items()}
    missing = score(None, None)
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["位置", "表記", "区分", "理由・分類", "単語帳の読み", "章内出現順（区分別）", "前後",
                     *SCORE_COLUMNS, "推奨判定"])
    for label, rows in results:
        for number, col, word, decision, reason, reading, count, context in rows:
            evidence = scores.get(word, missing)
            suggestion = recommend(word, decision, reason, *evidence[:2])
            if not (args.all or args.word) and decision != "要文脈":
                if decision in ("不要", "再出") or count > 1:
                    continue
                if decision == "通常" and suggestion != "原則付与":
                    continue
            writer.writerow([f"{label}:{number}:{col}",
                             word, decision, reason, reading, count, context,
                             *evidence, suggestion])


if __name__ == "__main__":
    main()
