#!/usr/bin/env python3
"""Exploratory voice review; run from the repository root. Never edits prose."""

import argparse
from collections import Counter, defaultdict
import hashlib
import heapq
from importlib.metadata import version
import json
import math
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "voice-review/v1"
END = "。！？!?"
OPEN = {"「": "」", "『": "』"}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def relative_source(path, root):
    path = path.resolve()
    try:
        return path, path.relative_to(root.resolve()).as_posix()
    except ValueError:
        raise ValueError("本文はリポジトリ内の相対パスで指定してください") from None


def split_units(text):
    """Keep source spans exact. Outer quotes select kind; inner quotes stay in it."""
    units = []
    stack = []
    kind = "narration"
    scene = 1
    start = None
    line = 1
    buffer = []

    def flush():
        nonlocal start, buffer
        raw = "".join(buffer)
        clean = raw.strip()
        if clean:
            offset = len(raw) - len(raw.lstrip())
            end = len(raw.rstrip())
            a, b = start + offset, start + end
            units.append({"id": f"s{len(units) + 1:05}", "start": a, "end": b,
                          "line": text.count("\n", 0, a) + 1,
                          "end_line": text.count("\n", 0, b - 1) + 1,
                          "scene": f"scene-{scene}", "kind": kind, "text": clean})
        start, buffer = None, []

    cursor = 0
    for row in text.splitlines(keepends=True):
        # Headings and scene separators are metadata, never sentence features.
        if not stack and (row.lstrip().startswith("#") or
                          re.fullmatch(r"\s*[＊*]+\s*", row)):
            flush()
            if not row.lstrip().startswith("#"):
                scene += 1
            cursor += len(row)
            line += 1
            continue
        for j, char in enumerate(row):
            pos = cursor + j
            if char in OPEN:
                if not stack:
                    flush()
                    kind = "dialogue" if char == "「" else "quotation"
                else:
                    if start is None:
                        start = pos
                    buffer.append(char)
                stack.append(OPEN[char])
            elif char in "」』":
                if not stack or stack[-1] != char:
                    raise ValueError(f"閉じ括弧の対応が不正です（{line}行）")
                stack.pop()
                if not stack:
                    flush()
                    kind = "narration"
                else:
                    if start is None:
                        start = pos
                    buffer.append(char)
            elif char == "\n" and not stack:
                flush()
            else:
                if start is None:
                    start = pos
                buffer.append(char)
                # Do not split nested quoted titles or citations at punctuation.
                if char in END and len(stack) <= 1:
                    flush()
        cursor += len(row)
        line += 1
    if stack:
        raise ValueError("引用括弧が閉じていません")
    flush()
    return units


def extract_source(path, narrator, root=ROOT):
    path, name = relative_source(Path(path), root)
    text = path.read_text(encoding="utf-8")
    units = split_units(text)
    for unit in units:
        unit.update(voice=narrator if unit["kind"] == "narration" else None,
                    include=unit["kind"] != "quotation")
    return {"schema": SCHEMA, "source": name, "sha256": digest(text), "units": units}


def load_manifest(path, root=ROOT):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("ラベルJSONの最上位はオブジェクトにしてください")
    if data.get("schema") != SCHEMA:
        raise ValueError("未対応のラベル形式です")
    source, name = relative_source(root / data["source"], root)
    text = source.read_text(encoding="utf-8")
    if digest(text) != data.get("sha256"):
        raise ValueError(f"{name}: 本文が変わっています。extractからやり直してください")
    expected = split_units(text)
    if len(expected) != len(data["units"]):
        raise ValueError(f"{name}: 文の削除・追加はできません。includeで除外してください")
    immutable = ("id", "start", "end", "line", "end_line", "kind", "text")
    for original, unit in zip(expected, data["units"]):
        if any(original[k] != unit.get(k) for k in immutable):
            raise ValueError(f"{name}: {original['id']}の本文・位置が一致しません")
        if not isinstance(unit.get("include"), bool):
            raise ValueError("includeはtrue/falseで指定してください")
        if unit.get("voice") is not None and (
                not isinstance(unit["voice"], str) or not unit["voice"].strip()):
            raise ValueError("voiceは空でない文字列、またはnullにしてください")
        if not isinstance(unit.get("scene"), str) or not unit["scene"].strip():
            raise ValueError("sceneは空でない文字列にしてください")
        unit["source"] = name
    return data


def tokenize(text, tokenizer, masks):
    # Longest matches first; labels themselves never enter feature extraction.
    masked_ranges = []
    if masks:
        pattern = "|".join(re.escape(s) for s in sorted(set(masks), key=len, reverse=True))
        shift = 0

        def replace(match):
            nonlocal shift
            begin = match.start() + shift
            masked_ranges.append((begin, begin + len("固有名")))
            shift += len("固有名") - len(match.group())
            return "固有名"

        text = re.sub(pattern, replace, text)
    result = []
    offset = 0
    for t in tokenizer.tokenize(text):
        begin, offset = offset, offset + len(t.surface)
        if not t.surface.strip() or t.surface in "「」『』":
            continue
        pos = t.part_of_speech.split(",")
        result.append({"surface": t.surface, "base": t.base_form if t.base_form != "*" else t.surface,
                       "pos": pos[0], "detail": ":".join(pos[:2]),
                       "proper": "固有名詞" in pos or "数" in pos or any(
                           begin < end and offset > start for start, end in masked_ranges),
                       "inflection": t.infl_type + ":" + t.infl_form})
    return result


def features(tokens, text):
    style, lexical = Counter(), Counter()
    grammatical = [t for t in tokens if t["pos"] != "記号"]
    for t in grammatical:
        style["pos|" + t["detail"]] += 1
        if t["inflection"] != "*:*":
            style["inflection|" + t["inflection"]] += 1
        if t["pos"] in {"助詞", "助動詞", "接続詞"}:
            style["function|" + t["surface"]] += 1
        if t["pos"] in {"名詞", "動詞", "形容詞", "副詞"} and not t["proper"]:
            lexical["word|" + t["base"]] += 1
    pos = [t["detail"] for t in grammatical]
    for n in (2, 3):
        for i in range(len(pos) - n + 1):
            style["posgram|" + "/".join(pos[i:i + n])] += 1
    if grammatical:
        tail = grammatical[-3:]
        ending = "/".join(t["surface"] if t["pos"] in {"助詞", "助動詞"}
                          else t["pos"] for t in tail)
        style["ending|" + ending] += 1
    size = len(grammatical)
    bucket = next((str(b) for b in (5, 10, 20, 40, 80) if size <= b), "81+")
    style["shape|tokens<=" + bucket] += 1
    style["shape|commas=" + str(min(4, text.count("、")))] += 1
    style["shape|question=" + str(any(c in text for c in "？?"))] += 1
    return {"style": style, "lexical": lexical}, size


def normalized(counter):
    norm = math.sqrt(sum(v * v for v in counter.values()))
    return {k: v / norm for k, v in counter.items()} if norm else {}


def vectorize(counters):
    """Smoothed TF-IDF; equal L2 weight per feature family, then overall L2."""
    df = Counter(k for c in counters for k in c)
    vectors = []
    for counter in counters:
        blocks = defaultdict(dict)
        for key, count in counter.items():
            blocks[key.split("|", 1)[0]][key] = (
                1 + math.log(count)) * (1 + math.log((1 + len(counters)) / (1 + df[key])))
        vector = {}
        for block in blocks.values():
            vector.update(normalized(block))
        vectors.append(normalized(vector))
    return vectors


def distance(a, b):
    if not a or not b:
        return 1.0
    if len(a) > len(b):
        a, b = b, a
    return max(0.0, min(1.0, 1 - sum(v * b.get(k, 0) for k, v in a.items())))


def profile(unit):
    return f"{unit['kind']}:{unit['voice']}"


def make_samples(units, window_tokens):
    buckets = defaultdict(list)
    for unit in units:
        buckets[(unit["source"], unit["scene"], profile(unit))].append(unit)
    samples, discarded = [], 0
    for bucket in buckets.values():
        pending, count = [], 0
        for unit in bucket:
            pending.append(unit)
            count += unit["tokens"]
            if count >= window_tokens:
                samples.append(aggregate(pending))
                pending, count = [], 0
        if count >= window_tokens / 2:
            samples.append(aggregate(pending))
        else:
            discarded += count
    return samples, discarded


def aggregate(units):
    item = {k: units[0][k] for k in ("source", "scene", "kind", "voice", "line")}
    item["end_line"] = units[-1]["end_line"]
    item["members"] = [u["id"] for u in units]
    item["tokens"] = sum(u["tokens"] for u in units)
    item["features"] = {channel: sum((u["features"][channel] for u in units), Counter())
                        for channel in ("style", "lexical")}
    return item


def silhouette(matrix, labels):
    groups = defaultdict(list)
    for i, label in enumerate(labels):
        groups[label].append(i)
    scores = []
    for i, label in enumerate(labels):
        own = [j for j in groups[label] if j != i]
        others = [[j for j in group] for key, group in groups.items() if key != label]
        if not own or not others:
            scores.append(None)
            continue
        a = sum(matrix[i][j] for j in own) / len(own)
        b = min(sum(matrix[i][j] for j in group) / len(group) for group in others)
        scores.append((b - a) / max(a, b) if max(a, b) else 0.0)
    return scores


def clustering(matrix, k):
    """Average linkage, without voice labels. Return the cut and merge history."""
    n = len(matrix)
    active = {i: [i] for i in range(n)}
    d = {(i, j): matrix[i][j] for i in range(n) for j in range(i + 1, n)}
    heap = [(value, i, j) for (i, j), value in d.items()]
    heapq.heapify(heap)
    merges = []
    cut = list(active.values()) if n <= k else None
    for new in range(n, 2 * n - 1):
        while heap:
            value, a, b = heapq.heappop(heap)
            if a in active and b in active:
                break
        else:
            break
        left, right = active.pop(a), active.pop(b)
        for other in active:
            da = d[tuple(sorted((a, other)))]
            db = d[tuple(sorted((b, other)))]
            value_new = (len(left) * da + len(right) * db) / (len(left) + len(right))
            d[(other, new)] = value_new
            heapq.heappush(heap, (value_new, other, new))
        active[new] = left + right
        merges.append({"left": a, "right": b, "distance": value, "size": len(left) + len(right)})
        if len(active) == k:
            cut = list(active.values())
    return cut or list(active.values()), merges


def mean_vector(vectors):
    result = Counter()
    for vector in vectors:
        result.update(vector)
    return {key: value / len(vectors) for key, value in result.items()}


def analyze(samples, channel, cluster_count):
    # Empty lexical representations cannot support a distance comparison.
    samples = [s for s in samples if s["features"][channel]]
    vectors = vectorize([s["features"][channel] for s in samples])
    matrix = [[0.0] * len(samples) for _ in samples]
    for i in range(len(samples)):
        for j in range(i + 1, len(samples)):
            matrix[i][j] = matrix[j][i] = distance(vectors[i], vectors[j])
    labels = [profile(s) for s in samples]
    scores = silhouette(matrix, labels)
    groups = defaultdict(list)
    for i, label in enumerate(labels):
        groups[label].append(i)
    stats, means = {}, {}
    for label, indices in sorted(groups.items()):
        valid = [scores[i] for i in indices if scores[i] is not None]
        means[label] = mean_vector([vectors[i] for i in indices])
        stats[label] = {"samples": len(indices),
                        "sources": len({samples[i]["source"] for i in indices}),
                        "scenes": len({(samples[i]["source"], samples[i]["scene"]) for i in indices}),
                        "silhouette": sum(valid) / len(valid) if valid else None}
    pairs = []
    keys = sorted(groups)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            differences = sorted(set(means[a]) | set(means[b]),
                                 key=lambda f: (-abs(means[a].get(f, 0) - means[b].get(f, 0)), f))
            pairs.append({"a": a, "b": b,
                          "mean_distance": sum(matrix[x][y] for x in groups[a] for y in groups[b]) /
                          (len(groups[a]) * len(groups[b])),
                          "features": [{"feature": f, "a": means[a].get(f, 0),
                                        "b": means[b].get(f, 0)} for f in differences[:6]]})
    valid_means = [s["silhouette"] for s in stats.values() if s["silhouette"] is not None]
    result = {"profiles": stats, "pairs": pairs,
              "macro_silhouette": sum(valid_means) / len(valid_means) if valid_means else None,
              "eligible_profiles": len(valid_means), "candidates": []}
    # Each candidate has peers from the same profile; no forced verdict on singletons.
    for i in sorted(range(len(samples)), key=lambda i: scores[i] if scores[i] is not None else 2):
        if scores[i] is None or scores[i] >= 0:
            continue
        alternatives = [j for j in range(len(samples)) if labels[j] != labels[i]]
        nearest = min(alternatives, key=lambda j: matrix[i][j])
        unit = samples[i]
        result["candidates"].append({k: unit[k] for k in (
            "source", "line", "end_line", "kind", "voice", "scene")})
        result["candidates"][-1].update(
            silhouette=scores[i], text=unit.get("text", ""),
            nearest_profile=labels[nearest], nearest_source=samples[nearest]["source"],
            nearest_line=samples[nearest]["line"])
        if len(result["candidates"]) == 10:
            break
    if cluster_count and len(samples) >= 2:
        cut, merges = clustering(matrix, min(cluster_count, len(samples)))
        result["clusters"] = [{"members": [{"source": samples[i]["source"],
                                              "line": samples[i]["line"], "profile": labels[i],
                                              "sample_index": i, "scene": samples[i]["scene"],
                                              "end_line": samples[i]["end_line"],
                                              "unit_ids": samples[i].get("members", [samples[i].get("id")])}
                                             for i in indices]} for indices in cut]
        result["merges"] = merges
    return result


def review(manifests, window_tokens=80, min_tokens=8, masks=(), clusters=3, max_samples=400):
    try:
        from janome.tokenizer import Tokenizer
    except ImportError:
        raise ValueError("Janomeが必要です。scripts/voice-review-requirements.txtをインストールしてください") from None
    tokenizer = Tokenizer()
    units, coverage, seen = [], Counter(total=0, labelled=0, unlabelled=0, excluded=0, empty=0), set()
    for manifest in manifests:
        if manifest["source"] in seen:
            raise ValueError("同じ本文を二重に集計できません")
        seen.add(manifest["source"])
        for original in manifest["units"]:
            unit = dict(original)
            coverage["total"] += 1
            if not unit["include"] or unit["kind"] == "quotation":
                coverage["excluded"] += 1
                continue
            if unit["voice"] is None:
                coverage["unlabelled"] += 1
                continue
            tokens = tokenize(unit["text"], tokenizer, masks)
            unit["features"], unit["tokens"] = features(tokens, unit["text"])
            if not unit["tokens"]:
                coverage["empty"] += 1
                continue
            coverage["labelled"] += 1
            units.append(unit)
    sentences = [u for u in units if u["tokens"] >= min_tokens]
    windows, discarded = make_samples(units, window_tokens)
    inventory = {}
    for label in sorted({profile(u) for u in units}):
        group = [u for u in units if profile(u) == label]
        inventory[label] = {"units": len(group), "tokens": sum(u["tokens"] for u in group),
                            "sentences": sum(profile(u) == label for u in sentences),
                            "windows": sum(profile(u) == label for u in windows)}
    if max(len(sentences), len(windows)) > max_samples:
        raise ValueError(f"比較対象が{max_samples}件を超えています。章・場面を絞るか--max-samplesを指定してください")
    analyses = {}
    for level, samples in (("windows", windows), ("sentences", sentences)):
        analyses[level] = {}
        for cohort in ("dialogue", "narration", "all"):
            subset = [s for s in samples if cohort == "all" or s["kind"] == cohort]
            analyses[level][cohort] = {channel: analyze(subset, channel,
                                                      clusters if level == "windows" else 0)
                                        for channel in ("style", "lexical")}
    warnings = ["分離度は文学的な良さ・人物らしさの合否ではありません。点数を上げるための改稿はしません。",
                "allは地の文と会話の差を含みます。dialogueとnarrationを先に確認してください。",
                "一章・一場面だけの声は、題材や相手との関係と区別できません。",
                "語彙、特徴量の重み、文長、引用のラベルを確認して候補文を文脈で読み直してください。",
                "異なる実行の値は、対象本文・ラベル・設定を揃えて比較してください。TF-IDFは実行ごとに算出します。"]
    if coverage["unlabelled"]:
        warnings.append("未ラベルの文があります。対応範囲に限った部分評価です。")
    return {"schema": SCHEMA, "analyzer": {"name": "Janome", "version": version("Janome"),
            "dictionary": "bundled IPADIC", "features": "tfidf-family-l2/v1"},
            "settings": {"window_tokens": window_tokens, "min_tokens": min_tokens,
                         "masks": list(masks), "clusters": clusters},
            "sources": [{"source": m["source"], "sha256": m["sha256"]} for m in manifests],
            "coverage": dict(coverage), "sentence_samples": len(sentences),
            "inventory": inventory,
            "window_samples": len(windows), "discarded_tail_tokens": discarded,
            "warnings": warnings, "analyses": analyses}


def markdown(report):
    def number(value):
        return "算出不可" if value is None else f"{value:.3f}"

    lines = ["# 声のレビュー（試作）", "", "本文は変更していません。数値は見直す場所を探すための参考です。", "",
             "## 集計範囲", "", f"- 形態素解析: Janome {report['analyzer']['version']}",
             f"- 文: {report['sentence_samples']}件 / 集約標本: {report['window_samples']}件",
             f"- ラベル集計: {json.dumps(report['coverage'], ensure_ascii=False)}",
             f"- 集約時に不足して除いた末尾: {report['discarded_tail_tokens']}形態素",
             f"- 設定: {json.dumps(report['settings'], ensure_ascii=False)}", ""]
    lines += [f"- {w}" for w in report["warnings"]]
    lines.extend(["", "| 声 | ラベル済み単位 | 形態素 | 文評価の標本 | 集約標本 |",
                  "|---|---:|---:|---:|---:|"])
    for label, item in report["inventory"].items():
        lines.append(f"| {label} | {item['units']} | {item['tokens']} | {item['sentences']} | {item['windows']} |")
    for cohort in ("dialogue", "narration", "all"):
        channels = report["analyses"]["windows"][cohort]
        lines.extend(["", f"## 集約評価: {cohort}", "",
                      "| 声 | 標本 | 章 | 場面 | 語形・構文の分離度 | 語彙の分離度 |",
                      "|---|---:|---:|---:|---:|---:|"])
        for label, stat in channels["style"]["profiles"].items():
            lexical = channels["lexical"]["profiles"].get(label, {})
            lines.append(f"| {label} | {stat['samples']} | {stat['sources']} | {stat['scenes']} | "
                         f"{number(stat['silhouette'])} | {number(lexical.get('silhouette'))} |")
        lines.extend(["", "2標本未満の声は分離度を算出しません。標本不足の声を含む比較は暫定です。", ""])
        for pair in channels["style"]["pairs"]:
            lines.append(f"- {pair['a']} ↔ {pair['b']}: 平均コサイン距離 {number(pair['mean_distance'])}")
            for feature in pair["features"][:3]:
                lines.append(f"  - `{feature['feature']}`: {feature['a']:.3f} / {feature['b']:.3f}（平均特徴重み）")
        if channels["style"].get("clusters"):
            lines.extend(["", "### 探索用クラスタ（語形・構文）", "",
                          "指定したクラスタ数で平均連結法を切った結果です。声の一致を保証しません。", ""])
            for i, cluster in enumerate(channels["style"]["clusters"], 1):
                counts = Counter(m["profile"] for m in cluster["members"])
                lines.append(f"- {i}: " + ", ".join(f"{label} × {count}" for label, count in sorted(counts.items())))
        lines.extend(["", "### 文単位の見直し候補", "",
                      "同じ声の他の文より、別の声のまとまりに近かった文です。誤りの判定ではありません。", ""])
        candidates = report["analyses"]["sentences"][cohort]["style"]["candidates"]
        if not candidates:
            lines.append("候補なし（分離が十分という意味ではありません。標本数も確認してください）。")
        for candidate in candidates:
            text = candidate["text"].replace("\n", " ")
            lines.append(f"- {candidate['source']}:{candidate['line']} [{candidate['voice']}] "
                         f"s={candidate['silhouette']:.3f}; 近傍={candidate['nearest_profile']} "
                         f"({candidate['nearest_source']}:{candidate['nearest_line']})\n  > {text}")
    return "\n".join(lines) + "\n"


def write_output(path, text, protected=()):
    target = Path(path).resolve()
    if target.is_relative_to(ROOT / "manuscript") or target in {Path(p).resolve() for p in protected}:
        raise ValueError("本文・入力ファイルへ結果を上書きできません")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("extract", help="本文から編集用の外部ラベルを作る")
    extract.add_argument("source")
    extract.add_argument("--narrator", required=True, help="地の文の声（孔明／歴史家など）")
    extract.add_argument("-o", "--output", required=True)
    report = commands.add_parser("report", help="確認済みの外部ラベルから評価する")
    report.add_argument("manifests", nargs="+")
    report.add_argument("-o", "--output", help="Markdown出力先。省略時は標準出力")
    report.add_argument("--json", dest="json_output", help="数値・クラスタ・出典のJSON出力先")
    report.add_argument("--window-tokens", type=int, default=80)
    report.add_argument("--min-tokens", type=int, default=8)
    report.add_argument("--clusters", type=int, default=3)
    report.add_argument("--max-samples", type=int, default=400)
    report.add_argument("--mask", action="append", default=[], help="呼称・名前などをマスク。繰り返し可")
    args = parser.parse_args()
    try:
        if args.command == "extract":
            if not args.narrator.strip():
                raise ValueError("地の文の声を指定してください")
            data = extract_source(args.source, args.narrator)
            write_output(args.output, json.dumps(data, ensure_ascii=False, indent=2) + "\n", [args.source])
            print(f"{len(data['units'])}単位を抽出しました。voice・include・sceneを確認してください。")
        else:
            if min(args.window_tokens, args.min_tokens, args.max_samples) < 1 or args.clusters < 0:
                raise ValueError("標本長・上限は正の整数、クラスタ数は0以上にしてください")
            if any(not mask.strip() for mask in args.mask):
                raise ValueError("空のマスクは指定できません")
            if args.output and args.json_output and Path(args.output).resolve() == Path(args.json_output).resolve():
                raise ValueError("MarkdownとJSONは別の出力先にしてください")
            result = review([load_manifest(p) for p in args.manifests], args.window_tokens,
                            args.min_tokens, args.mask, args.clusters, args.max_samples)
            protected = args.manifests + [ROOT / s["source"] for s in result["sources"]]
            if args.output:
                write_output(args.output, markdown(result), protected)
            else:
                print(markdown(result), end="")
            if args.json_output:
                write_output(args.json_output, json.dumps(result, ensure_ascii=False, indent=2) + "\n", protected)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(2, f"voice-review: {error}\n")


if __name__ == "__main__":
    main()
