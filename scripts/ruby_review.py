"""章本文から、ルビを検討する位置を TSV で出力する。"""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from manuscript import parse, plain, review_text

from ruby_corpus import HAN, SCORE_COLUMNS, TABLE, read_table, score, unregistered_table
from ruby_joyo import APPENDIX, JOYO, JOYO_VARIANTS, outside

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
    "許": "人のもとを指すか地名か",
    "殿": "軍の後衛か敬称か",
    "傍": "はた・そば・かたわらの別",
    "郷": "さとか行政区画のごうか",
    "直に": "じかに・すぐに・ほかの読みの別",
    "奉っ": "まつるか、たてまつるか",
    "奉ろ": "まつるか、たてまつるか",
    "奉る": "まつるか、たてまつるか",
    "詰っ": "なじるか、つまるか",
    "集っ": "たかるか、あつまるか",
    "射さ": "射すか、射るの使役か",
    "居ら": "おられるか、いられるか",
    "明日": "あしたか、付表のあす等か",
    "眼": "めか、まなこか",
    "灯": "あかりか、ひか",
    "お暇": "いとまか、ひまか",
    "除ける": "のける・よける・のぞけるの別",
    "如何": "いかがか、いか・いかんなどか",
    "解こ": "ほどこうか、とこうか",
    "片端": "物の端や「片端から」を指すか",
    "矢束": "矢の長さか、矢の束か",
}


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
        return "要文脈", "照合範囲が交差", ()
    if kind == "未登録":
        rare = "".join(dict.fromkeys(c for c in word if uncommon(c)))
        if rare:
            return "登録検討", f"第1水準外 {rare}", ()
        nonjoyo = "".join(dict.fromkeys(c for c in word
                                       if c not in JOYO and c not in JOYO_VARIANTS and c not in "々〇"))
        if nonjoyo:
            return "登録検討", f"常用漢字表外 {nonjoyo}", ()
        return "通常", "未登録の漢字列", ()
    if word not in entries:
        return "不要", "除外語", ()
    entry = entries[word]
    if entry["category"] in NO_RUBY_CATEGORIES and all(
        char in JOYO or char in JOYO_VARIANTS for char in word
    ):
        return "不要", f"常用漢字のみ（{entry['category']}）", ()
    if entry["status"] == "pending":
        return "読み待ち", entry["category"], ()
    parts = []
    offset = 0
    for segment in entry["segments"]:
        if "reading" in segment:
            parts.append((offset, segment["text"], segment["reading"]))
        offset += len(segment["text"])
    if not parts:
        return "不要", "単語帳で指定", ()
    if word == "字" and re.match(r"字(?:は[一-龥]{1,3}[。、]|を[一-龥]{1,3}という)", line[start:]):
        return "要文脈", "人物のあざなか文字か", [(0, "字", "あざな")]
    if word == "方" and start and line[start-1:end+1] == "年方に":
        return "要文脈", "年齢をいう「まさに」か", [(0, "方", "まさ")]
    if word == "止め" and start and line[start-1] == "に":
        return "要文脈", "とどめるか、とめるか", [(0, "止", "とど")]
    if word in CONTEXT:
        return "要文脈", CONTEXT[word], parts
    if HAN.fullmatch(line[start-1:start]) or HAN.fullmatch(line[end:end+1]):
        return "要文脈", "前後に漢字", parts
    if word == "履":
        if line.startswith(("いた", "いて", "かない", "かず", "き", "く", "けば", "こう"), end):
            return "不要", "動詞「履く」", ()
        if not line.startswith(("を", "が", "の", "は", "に", "だ", "ばかり"), end):
            return "要文脈", "履物を指す名詞か", parts
    return "初出", entry["category"], parts


def review(lines, entries, pattern, ruby=None):
    ruby = ruby or {}
    seen = set()
    counts = Counter()
    for number, line in enumerate(lines, 1):
        if line.startswith("#"):
            continue
        for start, end, kind in spans(line, pattern):
            word = line[start:end]
            decision, reason, parts = classify(line, start, end, kind, entries)
            key = word, decision
            counts[key] += 1
            occurrence = counts[key]
            if decision == "初出" and occurrence > 1:
                decision, reason = "再出", "章内再出"
            context = line[max(0, start-22):start] + f"【{word}】" + line[end:end+22]
            reading = " ".join(f"{base}《{rt}》" for _, base, rt in parts)
            marked = [(pos - start - 1, base, rt)
                      for pos, (base, rt) in ruby.get(number, {}).items()
                      if pos <= end and pos + len(base) > start + 1]
            actual = " ".join(f"{base}《{rt}》" for _, base, rt in marked)
            status = ""
            if parts and entries[word]["category"] == "word":
                status = check_readings(word, parts, marked, decision, seen)
            yield number, start+1, word, decision, reason, reading, occurrence, context, actual, status


def recommend(word, decision, category, points, basis, *, hyogai=False):
    """読みの確認状況と、ルビを振る目安を分ける。"""
    if decision == "不要" or word == "県丞":
        return "省略"
    if decision == "要文脈":
        return "保留"
    if word in ("掾", "掾史"):
        return "毎回付与"
    if decision == "再出":
        return "個別検討"
    if hyogai:
        return "原則付与"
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


def chapter_text(path, source):
    """照合用の本文と、同じ行・列で参照できる既存ルビを返す。"""
    ruby = defaultdict(dict)
    if path.suffix != ".xml":
        return review_text(path, source).splitlines(), ruby
    lines = [""]
    for number, block in enumerate(parse(source), 2):
        lines.append(plain(block) if block.tag == "p" else "")
        if block.tag != "p":
            continue
        col = len(block.text or "") + 1
        for child in block:
            if child.tag == "ruby":
                ruby[number][col] = (child.text, child[0].text)
            if child.tag in ("ruby", "em"):
                col += len(child.text)
            elif child.tag == "br":
                col += 1
            col += len(child.tail or "")
    return lines, ruby


def check_readings(word, parts, marked, decision, seen):
    """同じ親文字・読みを章内で一度だけ数え、複数の親文字は別々に調べる。"""
    if re.fullmatch("[〇一二三四五六七八九十百千]+年", word):
        return ""
    # 「父さん」などは親文字だけを照合すると付表の読みが漏れる。
    full = word
    for offset, base, rt in reversed(parts):
        full = full[:offset] + rt + full[offset + len(base):]
    if (word, full) in APPENDIX and all(part in parts for part in marked):
        return ""
    # 既存ルビが単語帳と異なる場合は本文を優先する。
    covered = {(base, rt) for _, base, rt in marked if outside(base, rt)}
    seen.update(covered)
    hits = set()
    for offset, base, rt in parts:
        if any(pos < offset + len(base) and pos + len(text) > offset for pos, text, _ in marked):
            continue
        if word == "賜わり" and rt == "たま":  # 「賜る」の送り仮名の違い
            continue
        if outside(base, rt, initial=offset == 0 and word != "沿い"):
            hits.add((base, rt))
    if hits - seen:
        # 「雨が降った」で「敵に降った」の初出を消さない。
        if decision == "要文脈":
            return "要文脈"
        seen.update(hits)
        return "初出"
    return "付与済み" if covered else "再出" if hits else ""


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
    parser.add_argument("--hyogai", action="store_true", help="ルビのない表外読みの章内初出を抽出（--all で付与済み・再出も表示）")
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
        if args.all or args.hyogai or args.corpus is not None or args.group is not None:
            parser.error("--variants は --all、--hyogai、--corpus、--group と併用できません")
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
            lines, ruby = chapter_text(path, path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            parser.error(f"{label} {exc}")
        rows = []
        for row in review(lines, entries, pattern, ruby):
            status = row[-1]
            if args.word and args.word not in row[2]:
                continue
            if args.hyogai and not (status in ("初出", "要文脈") or args.all and status):
                continue
            rows.append(row)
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
                     *SCORE_COLUMNS, "本文ルビ", "表外読み", "推奨判定"])
    for label, rows in results:
        for number, col, word, decision, reason, reading, count, context, actual, status in rows:
            evidence = scores.get(word, missing)
            suggestion = recommend(word, decision, reason, *evidence[:2],
                                   hyogai=status in ("初出", "付与済み"))
            if status == "再出" and decision != "要文脈":
                suggestion = "個別検討"
            if not (args.all or args.word or args.hyogai) and decision != "要文脈":
                if decision in ("不要", "再出") or count > 1:
                    continue
                if decision == "通常" and suggestion != "原則付与":
                    continue
            writer.writerow([f"{label}:{number}:{col}",
                             word, decision, reason, reading, count, context,
                             *evidence, actual, status, suggestion])


if __name__ == "__main__":
    main()
