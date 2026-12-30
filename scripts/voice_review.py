#!/usr/bin/env python3
"""Exploratory voice review; run from the repository root. Never edits prose."""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import heapq
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import statistics

from manuscript import SENTENCE_END as END, canonical_addressee, review_text


ROOT = Path(__file__).resolve().parent.parent
WORKDIR = ".voice-review"
USER_DICTIONARY = Path(__file__).resolve().with_name("voice-review-dictionary.csv")
SCHEMA = "voice-review/v1"
EXPECT_SCHEMA = "voice-review-expect/v1"
OPEN = {"「": "」", "『": "』"}
CHANNELS = ("style", "lexical", "role")
CHANNEL_NAMES = {"style": "語形・構文", "lexical": "語彙", "role": "役割語"}
POOL = "（少数の声）"
UNSET = object()

# Observation lexicons: they record which forms a line uses. Character targets are
# never defined here; they come from an expectations file written from docs/voices.
SELF = {"私", "わたし", "わたくし", "わし", "おれ", "俺", "ぼく", "僕", "拙者", "それがし", "臣",
        "朕", "孤", "余", "予", "われ", "われら", "われわれ", "私ども", "手前", "小生", "あたし", "おいら", "あっし"}
ADDRESS = {"君", "あなた", "あんた", "おまえ", "お前", "貴殿", "貴公", "そち", "そなた", "汝", "おぬし",
           "御辺", "ご辺", "先生", "丞相", "将軍", "陛下", "殿下", "わが君", "主公", "若様", "旦那様",
           "叔父上", "兄上", "父上", "家兄", "足下", "閣下", "殿"}
HONORIFIC = {"おっしゃる", "仰る", "仰せ", "申す", "申し上げる", "参る", "まいる", "いたす", "致す",
             "存ずる", "存じる", "下さる", "くださる", "なさる", "承る", "伺う", "賜る", "給う",
             "たまう", "召す", "おる", "いらっしゃる", "仰せる", "ござる", "願う"}
INTERJECTION = {"はあ", "ええ", "うむ", "おい", "なに", "いや", "はい", "さあ", "ほう", "おや", "なあ",
                "ねえ", "ああ", "うん", "さよう", "いいえ", "なるほど", "こら", "まあ", "いえ"}
POLITE = {"です", "ます", "ござる"}
# (surface, lemma) -> audible form. Keep this independent of politeness and
# speaker identity. A shared lemma can hide distinctions such as 下すっ/下さっ.
VARIANTS = {
    ("下すっ", "下さる"): "くだすっ", ("くだすっ", "くださる"): "くだすっ",
    ("なすっ", "なさる"): "なすっ", ("なせえ", "なさる"): "なせえ",
    ("おくんなさい", "くださる"): "おくんなさい",
    ("ねえ", "ない"): "ねえ（否定）", ("なけりゃ", "ない"): "なけりゃ",
    ("なきゃ", "ない"): "なきゃ", ("にゃ", "にゃ"): "にゃ",
    ("ここん", "ここの"): "ここん", ("そりゃ", "そりゃ"): "そりゃ",
    ("そりゃあ", "そりゃあ"): "そりゃ", ("こりゃ", "こりゃ"): "こりゃ",
    ("ありゃ", "ありゃ"): "ありゃ", ("ありゃ", "ある"): "ありゃ（ある）",
    ("てる", "てる"): "てる", ("てりゃ", "てる"): "てりゃ",
    ("ちゃ", "ちゃ"): "ちゃ", ("小っちゃい", "小さい"): "ちっちゃい",
    ("ちっちゃい", "ちっちゃい"): "ちっちゃい", ("やし", "やし"): "やし（否定）",
    ("まする", "ます"): "まする", ("なんだ", "ぬ"): "ませなんだ",
    ("なん", "ぬ"): "なんだろう（否定）",
}
VARIANT_NAMES = set(VARIANTS.values()) | {"ちまう", "ちゃう", "しゅう", "仮定の縮約"}
PUNCT = "、。，．！？!?…‥・「」『』（）()—―〜～ 　"
KUNDOKU = re.compile(r"たま[えいうわ]|べし|べからず|ゆえん|ごとし|もって|すなわち|則ち|ずして|んや|"
                     r"せしむ|いわく|曰く|なり(?=[。、]|$)|而|乃|矣|也|焉")
# A sentence that ends in an act of speaking introduces the next quoted line.
SPEECH_END = re.compile(r"(言[っうわ]|い[っうわ]|答え|こたえ|訊[いく]|たずね|尋ね|問[うい]|続け|呼[んびぶ]|叫[んぶ]|"
                        r"申[しす]|口を開[いく]|つぶや[いく]|呟[いく]|促[しす]|命じ|告げ|切り出し)"
                        r"[^。、]{0,6}[たるだ]。?$")
WRITTEN = re.compile(r"^と[、]?(書|記|あ[るっり]|読|したため|しる)")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def relative_source(path, root):
    path = path.resolve()
    try:
        return path, path.relative_to(root.resolve()).as_posix()
    except ValueError:
        raise ValueError("本文はリポジトリ内の相対パスで指定してください") from None


def split_units(text, labels=None):
    """Keep exact spans for outer quotes and explicitly marked unquoted speech."""
    units = []
    stack = []
    kind = "narration"
    scene = 1
    turn = 0
    label = None
    turn_start = None
    unquoted_end = None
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
            unit = {"id": f"s{len(units) + 1:05}", "start": a, "end": b,
                    "line": text.count("\n", 0, a) + 1,
                    "end_line": text.count("\n", 0, b - 1) + 1,
                    "scene": f"scene-{scene}", "kind": kind, "text": clean}
            if kind == "dialogue":
                unit["turn"] = f"t{turn:05}"
                if label:
                    unit["voice"] = label["data-speaker"]
                    if "data-addressee" in label:
                        unit["addressee"] = label["data-addressee"]
                    for left, right, name in label.get("ranges", ()):
                        if left <= a - turn_start < right:
                            unit["addressee"] = name
            units.append(unit)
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
            current = labels.get((line, j)) if labels else None
            unquoted = current and current.get("class") == "unquoted"
            if current and (stack or unquoted_end is not None or (not unquoted and char != "「")):
                raise ValueError(f"{line}行目 話者は外側の発話に指定してください")
            if unquoted:
                flush()
                kind = "dialogue"
                turn += 1
                turn_start = pos
                label = current
                unquoted_end = pos + current["length"]
            if char in OPEN:
                if not stack:
                    flush()
                    kind = "dialogue" if char == "「" else "quotation"
                    turn += char == "「"
                    turn_start = pos
                    label = current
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
                if pos + 1 == unquoted_end:
                    flush()
                    kind = "narration"
                    unquoted_end = None
                elif char in END and len(stack) <= 1:
                    flush()
        cursor += len(row)
        line += 1
    if stack:
        raise ValueError("引用括弧が閉じていません")
    flush()
    return units


def turn_key(unit):
    return unit.get("turn") or unit["id"]


def hint_for(unit, following):
    """Mark likely quoted, recited or written words. Only pure kanbun is excluded."""
    letters = [c for c in unit["text"] if c not in PUNCT and not c.isspace()]
    kana = sum("ぁ" <= c <= "ヿ" for c in letters)
    if len(letters) >= 4 and kana / len(letters) < 0.1:
        return "漢文"
    if len(KUNDOKU.findall(unit["text"])) >= 2:
        return "訓読調"
    if (unit["kind"] == "dialogue" and following and following["kind"] == "narration"
            and WRITTEN.match(following["text"])):
        return "書かれた言葉"
    return None


def parse_speakers(specs):
    """'孔明=丞相|亮,李厳' -> {'孔明': ['孔明', '丞相', '亮'], '李厳': ['李厳']}."""
    speakers = {}
    for spec in specs or ():
        for part in spec.split(","):
            name, _, aliases = part.strip().partition("=")
            name = name.strip()
            if not name:
                if part.strip():
                    raise ValueError("話者名が空です")
                continue
            names = speakers.setdefault(name, [name])
            names.extend(a.strip() for a in aliases.split("|") if a.strip() and a.strip() not in names)
    return speakers


def name_finder(speakers):
    alias_to = {alias: name for name, aliases in speakers.items() for alias in aliases}
    if not alias_to:
        return lambda text, subject=False: set()
    pattern = "|".join(re.escape(a) for a in sorted(alias_to, key=len, reverse=True))
    every = re.compile(pattern)
    topic = re.compile(f"({pattern})、?(?:は|が|も)")

    def find(text, subject=False):
        if subject:
            found = {alias_to[m.group(1)] for m in topic.finditer(text)}
            if found:
                return found
        return {alias_to[m.group()] for m in every.finditer(text)}
    return find


def guess_speakers(units, speakers):
    """Propose speakers from adjacent attribution. Proposals never fill voice by themselves.

    In prose that places "Xが言った。" between two quoted lines, proximity is ambiguous, so
    only a following "と、Xが…" is marked high; everything else is a low proposal."""
    find = name_finder(speakers)
    turns = []
    for i, unit in enumerate(units):
        if unit["kind"] != "dialogue":
            continue
        if turns and turns[-1][0] == unit["turn"]:
            turns[-1][1].append(i)
        else:
            turns.append((unit["turn"], [i]))
    guesses = []
    for _, indices in turns:
        first, last = indices[0], indices[-1]
        scene = units[first]["scene"]
        after = units[last + 1] if last + 1 < len(units) else None
        before = units[first - 1] if first else None
        options = []  # (priority, guess); lower priority wins
        if after and after["kind"] == "narration" and after["scene"] == scene:
            found = find(after["text"][:40], subject=True)
            if len(found) == 1 and after["text"].startswith("と"):
                options.append((0, (next(iter(found)), "後続の帰属", "high")))
            elif len(found) == 1 and SPEECH_END.search(after["text"]):
                # "「…」\n　Xが言った。\n「…」" usually names the speaker of the line before it.
                options.append((2, (next(iter(found)), "後続の地の文", "low")))
        sandwiched = first >= 2 and units[first - 2]["kind"] == "dialogue"
        if (before and before["kind"] == "narration" and before["scene"] == scene
                and not before["text"].startswith("と")):
            found = find(before["text"], subject=True)
            if len(found) == 1:
                speech = SPEECH_END.search(before["text"])
                if speech and not sandwiched:
                    options.append((1, (next(iter(found)), "前置きの帰属", "low")))
                elif not speech:
                    options.append((3, (next(iter(found)), "直前の地の文", "low")))
        guess = min(options)[1] if options else None
        guesses.append(guess)
    for k in range(2, len(turns)):
        if guesses[k] or not guesses[k - 1] or not guesses[k - 2]:
            continue
        # Only a reply with nothing between it and the previous turn alternates.
        if turns[k][1][0] == turns[k - 1][1][-1] + 1 and guesses[k - 2][0] != guesses[k - 1][0]:
            guesses[k] = (guesses[k - 2][0], "交互", "low")
    for (_, indices), guess in zip(turns, guesses):
        if not guess:
            continue
        for i in indices:
            if units[i].get("voice") is not None:
                continue
            units[i]["guess"] = {"voice": guess[0], "reason": guess[1], "confidence": guess[2]}


def source_units(path, text):
    labels = {}
    body = review_text(path, text, labels=labels)
    return split_units(body, labels)


def extract_source(path, narrator, root=ROOT, scene_at=(), speakers=None):
    path, name = relative_source(Path(path), root)
    text = path.read_text(encoding="utf-8")
    units = source_units(path, text)
    breaks = sorted(set(scene_at))
    scene, previous = 0, None
    for i, unit in enumerate(units):
        crossed = False
        while breaks and unit["line"] >= breaks[0]:
            breaks.pop(0)
            crossed = True
        if unit["scene"] != previous or (crossed and i):
            scene += 1
        previous = unit["scene"]
        unit["scene"] = f"scene-{scene}"
    for i, unit in enumerate(units):
        hint = hint_for(unit, units[i + 1] if i + 1 < len(units) else None)
        unit.setdefault("voice", narrator if unit["kind"] == "narration" else None)
        unit["include"] = unit["kind"] != "quotation" and hint != "漢文"
        if unit["kind"] == "dialogue":
            unit.setdefault("addressee", None)
        if hint:
            unit["hint"] = hint
    if speakers:
        guess_speakers(units, speakers)
    return {"schema": SCHEMA, "source": name, "sha256": digest(text), "units": units}


def load_manifest(path, root=ROOT):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise ValueError(f"{path}: ラベルJSONとして読めません。extractの出力を指定してください") from None
    return validate_manifest(data, root)


def validate_manifest(data, root=ROOT):
    if not isinstance(data, dict):
        raise ValueError("ラベルJSONの最上位はオブジェクトにしてください")
    if data.get("schema") != SCHEMA:
        raise ValueError("未対応のラベル形式です")
    source, name = relative_source(root / data["source"], root)
    text = source.read_text(encoding="utf-8")
    if digest(text) != data.get("sha256"):
        raise ValueError(f"{name}: 本文が変わっています。extractからやり直してください")
    expected = source_units(source, text)
    if len(expected) != len(data["units"]):
        raise ValueError(f"{name}: 文の削除・追加はできません。includeで除外してください")
    immutable = ("id", "start", "end", "line", "end_line", "kind", "text")
    for original, unit in zip(expected, data["units"]):
        if any(original[k] != unit.get(k) for k in immutable):
            raise ValueError(f"{name}: {original['id']}の本文・位置が一致しません")
        if not isinstance(unit.get("include"), bool):
            raise ValueError("includeはtrue/falseで指定してください")
        for key in ("voice", "addressee"):
            if unit.get(key) is not None and (not isinstance(unit[key], str) or not unit[key].strip()):
                raise ValueError(f"{key}は空でない文字列、またはnullにしてください")
            if key == "addressee" and key in unit:
                unit[key] = canonical_addressee(unit[key])
            if key in original and unit.get(key) != original[key]:
                raise ValueError(f"{name}:{original['line']} {key}が本文の指定と異なります")
        if not isinstance(unit.get("scene"), str) or not unit["scene"].strip():
            raise ValueError("sceneは空でない文字列にしてください")
        unit["source"] = name
        unit["turn"] = original.get("turn")
    return data


def parse_lines(spec):
    lines = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        a, _, b = part.partition("-")
        try:
            first, last = int(a), int(b or a)
        except ValueError:
            raise ValueError(f"行の指定が不正です: {part}") from None
        if first < 1 or last < first:
            raise ValueError(f"行の指定が不正です: {part}")
        lines.update(range(first, last + 1))
    return lines


def apply_label(data, lines=None, kind="all", voice=UNSET, include=None, scene=None,
                addressee=UNSET, accept=None):
    """Edit only voice/include/scene/addressee of units overlapping the given lines."""
    changed = 0
    for unit in data["units"]:
        if lines is not None and not lines.intersection(range(unit["line"], unit["end_line"] + 1)):
            continue
        if kind != "all" and unit["kind"] != kind:
            continue
        before = tuple(unit.get(k) for k in ("voice", "include", "scene", "addressee"))
        guess = unit.get("guess")
        if accept and guess and unit.get("voice") is None and (
                accept == "all" or guess.get("confidence") == accept):
            unit["voice"] = guess["voice"]
        if voice is not UNSET:
            unit["voice"] = voice
        if include is not None:
            unit["include"] = include
        if scene is not None:
            unit["scene"] = scene
        if addressee is not UNSET and unit["kind"] == "dialogue":
            unit["addressee"] = canonical_addressee(addressee)
        changed += before != tuple(unit.get(k) for k in ("voice", "include", "scene", "addressee"))
    return changed


def make_tokenizer():
    try:
        from janome.tokenizer import Tokenizer
    except ImportError:
        raise ValueError("Janomeが必要です。scripts/voice-review-requirements.txtをインストールしてください") from None
    return Tokenizer(str(USER_DICTIONARY), udic_type="ipadic")


# These spellings can also represent unrelated words. Match their local grammar
# before replacing the dictionary's reading.
CONTEXTUAL_FORMS = (
    (re.compile(r"(?<=ませ)なんだ"), "ぬ", "助動詞:*", "特殊・ヌ:過去"),
    (re.compile(r"(?<=おっしゃら)なん(?=だろ)"), "ぬ", "助動詞:*", "特殊・ヌ:連用形"),
    (re.compile(r"よう(?=ござ|芽が出)"), "よい", "形容詞:自立", "形容詞・アウオ段:連用ゴザイ接続"),
    (re.compile(r"(?:て|で|、)(おくれ)(?=[、。よ]|$)"), "くれる", "動詞:非自立", "一段:命令ｅ"),
    (re.compile(r"(?<=ました)や(?=な[。！？]?$)"), "や", "助詞:終助詞", "*:*"),
    (re.compile(r"(?<=[て来り])やし(?=ません|ない)"), "やし", "助詞:係助詞", "*:*"),
    (re.compile(r"(?<=おいで)よう(?=[。！？]?$)"), "よ", "助詞:終助詞", "*:*"),
    (re.compile(r"(?<=お)運び(?=下すっ)"), "運ぶ", "動詞:自立", "五段・バ行:連用形"),
    (re.compile(r"(?<=お)きき(?=下すっ)"), "きく", "動詞:自立", "五段・カ行イ音便:連用形"),
    (re.compile(r"(?<=恥を)おかかせ(?=申す)"), "かかせる", "動詞:自立", "一段:連用形"),
    (re.compile(r"(?:ここに|兵が|二人|つもりで|寝て)(おり)(?=ます)"),
     "おる", "動詞:自立", "五段・ラ行:連用形"),
)


def apply_contextual_forms(text, tokens, spans):
    matches = [(match, base, detail, inflection)
               for pattern, base, detail, inflection in CONTEXTUAL_FORMS
               for match in pattern.finditer(text)]
    if not matches:
        return tokens
    starts = {start: i for i, (start, _) in enumerate(spans)}
    ends = {end: i + 1 for i, (_, end) in enumerate(spans)}
    replacements = {}
    for match, base, detail, inflection in matches:
        start, end = match.span(match.re.groups)
        first, stop = starts.get(start), ends.get(end)
        if first is None or stop is None or any(t["masked"] for t in tokens[first:stop]):
            continue
        replacements[first] = (stop, {
            "surface": text[start:end], "base": base, "pos": detail.split(":")[0],
            "detail": detail, "proper": False, "masked": False, "inflection": inflection,
        })
    result = []
    i = 0
    while i < len(tokens):
        i, token = replacements.get(i, (i + 1, tokens[i]))
        result.append(token)
    return result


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
    spans = []
    offset = 0
    for t in tokenizer.tokenize(text):
        begin, offset = offset, offset + len(t.surface)
        if not t.surface.strip() or t.surface in "「」『』":
            continue
        pos = t.part_of_speech.split(",")
        masked = any(begin < end and offset > start for start, end in masked_ranges)
        spans.append((begin, offset))
        result.append({"surface": t.surface, "base": t.base_form if t.base_form != "*" else t.surface,
                       "pos": pos[0], "detail": ":".join(pos[:2]),
                       "proper": "固有名詞" in pos or "数" in pos or masked, "masked": masked,
                       "inflection": t.infl_type + ":" + t.infl_form})
    return apply_contextual_forms(text, result, spans)


def sentence_ending(grammatical):
    """Last one or two function words, or the part of speech of a content-word ending."""
    tail = []
    for t in reversed(grammatical):
        if t["pos"] in {"助詞", "助動詞"}:
            tail.append(t["surface"])
            if len(tail) == 2:
                break
        else:
            if not tail:
                tail.append(t["pos"])
            break
    return "/".join(reversed(tail))


def speech_variant(tokens, i):
    """Use token boundaries and grammar to disambiguate colloquial spellings."""
    t = tokens[i]
    surface, base = t["surface"], t["base"]
    if t["detail"] == "動詞:非自立" and base in {"ちまう", "ちゃう"}:
        return base
    if t["pos"] == "形容詞" and surface.endswith("しゅう") and base.endswith("しい"):
        return "しゅう"
    if surface == "ねえ" and t["pos"] != "助動詞":
        return None
    if surface == "にゃ" and (not i or tokens[i - 1]["pos"] not in {"名詞", "動詞", "助動詞"}):
        return None
    if surface == "ちゃ" and t["pos"] != "助詞":
        return None
    if surface == "てる" and t["detail"] != "動詞:非自立":
        return None
    if (surface, base) in VARIANTS:
        return VARIANTS[surface, base]
    if "仮定縮約" in t["inflection"] or t["inflection"].endswith(":口語仮定形"):
        return "仮定の縮約"
    return None


def role_features(tokens):
    role = Counter()
    grammatical = [t for t in tokens if t["pos"] != "記号"]
    for i, t in enumerate(tokens):
        if t["masked"] or t["pos"] == "記号":
            continue
        if t["surface"] in SELF:
            role["self|" + t["surface"]] += 1
        if t["surface"] in ADDRESS:
            role["address|" + t["surface"]] += 1
        if t["base"] in HONORIFIC:
            role["honorific|" + t["base"]] += 1
        variant = speech_variant(tokens, i)
        if variant:
            role["variant|" + variant] += 1
        # A listed word counts as an interjection only when it opens the line and stands alone.
        standalone = i == 0 and (len(tokens) == 1 or tokens[1]["pos"] == "記号")
        if t["pos"] == "感動詞" or (standalone and t["surface"] in INTERJECTION):
            role["interjection|" + t["surface"]] += 1
    for first, particle, verb in zip(grammatical, grammatical[1:], grammatical[2:]):
        if not any(t["masked"] for t in (first, particle, verb)) and (
                first["base"], particle["surface"], verb["base"]) == ("おいで", "に", "なる"):
            role["honorific|おいでになる"] += 1
    if grammatical:
        role["ending|" + sentence_ending(grammatical)] += 1
        polite = any(t["base"] in POLITE and t["pos"] in {"助動詞", "動詞"} for t in grammatical)
        role["register|" + ("polite" if polite else "plain")] += 1
    return role


def ending_class(tokens):
    g = [t for t in tokens if t["pos"] != "記号"]
    if not g:
        return None
    last = g[-1]
    if last["pos"] == "助動詞" and (last["base"] == "た" or last["inflection"].startswith("特殊・タ")):
        return "た"
    if last["pos"] == "助動詞" and last["base"] in {"ぬ", "ない", "ず", "ん"}:
        return "否定"
    if (last["pos"] == "助動詞" and last["base"] == "だ") or (
            last["base"] == "ある" and len(g) > 1 and g[-2]["base"] == "だ"):
        return "だ・である"
    if last["pos"] == "名詞":
        return "体言止め"
    if last["pos"] == "動詞" and last["inflection"].endswith(":基本形"):
        return "動詞終止"
    return "その他"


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
    return {"style": style, "lexical": lexical, "role": role_features(tokens)}, size


def normalized(counter):
    norm = math.sqrt(sum(v * v for v in counter.values()))
    return {k: v / norm for k, v in counter.items()} if norm else {}


def weighted(counter, df, n):
    blocks = defaultdict(dict)
    for key, count in counter.items():
        blocks[key.split("|", 1)[0]][key] = (
            1 + math.log(count)) * (1 + math.log((1 + n) / (1 + df.get(key, 0))))
    vector = {}
    for block in blocks.values():
        vector.update(normalized(block))
    return normalized(vector)


def vectorize(counters):
    """Smoothed TF-IDF; equal L2 weight per feature family, then overall L2."""
    df = Counter(k for c in counters for k in c)
    return [weighted(counter, df, len(counters)) for counter in counters]


def dot(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(k, 0.0) for k, v in a.items())


def distance(a, b):
    if not a or not b:
        return 1.0
    return max(0.0, min(1.0, 1 - dot(a, b)))


def summed(vectors):
    total = Counter()
    for vector in vectors:
        total.update(vector)
    return total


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
    item = {k: units[0].get(k) for k in ("source", "scene", "kind", "voice", "line",
                                         "original_voice", "addressee", "turn")}
    item["end_line"] = units[-1]["end_line"]
    item["members"] = [u["id"] for u in units]
    item["tokens"] = sum(u["tokens"] for u in units)
    item["text"] = "".join(u.get("text", "") for u in units)
    item["features"] = {}
    for channel in units[0]["features"]:
        total = Counter()
        for u in units:
            total.update(u["features"][channel])
        item["features"][channel] = total
    return item


def utterances(units, min_tokens):
    """One sample per quoted turn of dialogue and per narration sentence."""
    groups = {}
    for unit in units:
        key = ((unit["source"], turn_key(unit), unit["voice"]) if unit["kind"] == "dialogue"
               else (unit["source"], unit["id"], None))
        groups.setdefault(key, []).append(unit)
    return [item for item in map(aggregate, groups.values()) if item["tokens"] >= min_tokens]


def group_indices(labels):
    groups = defaultdict(list)
    for i, label in enumerate(labels):
        groups[label].append(i)
    return groups


def silhouette(vectors, labels, min_group=1):
    """Per-sample (b-a)/max(a,b) of mean cosine distances, computed from group sums.

    Groups smaller than min_group get no score and are not used as the nearest group."""
    groups = group_indices(labels)
    sums = {label: summed(vectors[i] for i in indices) for label, indices in groups.items()}
    eligible = {g for g, indices in groups.items() if len(indices) >= min_group}
    scores, nearest = [], []
    for i, label in enumerate(labels):
        own = len(groups[label]) - 1
        if not own or label not in eligible or len(eligible) < 2:
            scores.append(None)
            nearest.append(None)
            continue
        v = vectors[i]
        a = max(0.0, 1 - (dot(v, sums[label]) - dot(v, v)) / own)
        b, near = min((max(0.0, 1 - dot(v, sums[g]) / len(groups[g])), g)
                      for g in eligible if g != label)
        scores.append((b - a) / max(a, b) if max(a, b) else 0.0)
        nearest.append(near)
    return scores, nearest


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


def analyze(samples, channel, cluster_count=0, cluster_limit=1500, min_group=1, candidate_tokens=0):
    # Empty representations cannot support a distance comparison.
    samples = [s for s in samples if s["features"][channel]]
    vectors = vectorize([s["features"][channel] for s in samples])
    labels = [profile(s) for s in samples]
    scores, nearest_group = silhouette(vectors, labels, min_group)
    groups = group_indices(labels)
    sums = {label: summed(vectors[i] for i in indices) for label, indices in groups.items()}
    stats, means = {}, {}
    for label, indices in sorted(groups.items()):
        valid = [scores[i] for i in indices if scores[i] is not None]
        means[label] = {k: v / len(indices) for k, v in sums[label].items()}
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
                          "mean_distance": 1 - dot(sums[a], sums[b]) / (len(groups[a]) * len(groups[b])),
                          "features": [{"feature": f, "a": means[a].get(f, 0),
                                        "b": means[b].get(f, 0)} for f in differences[:6]]})
    valid_means = [s["silhouette"] for s in stats.values() if s["silhouette"] is not None]
    result = {"profiles": stats, "pairs": pairs,
              "macro_silhouette": sum(valid_means) / len(valid_means) if valid_means else None,
              "eligible_profiles": len(valid_means), "candidates": []}
    # Candidates need peers in their own profile; pooled minor voices are reviewed separately.
    for i in sorted(range(len(samples)), key=lambda i: scores[i] if scores[i] is not None else 2):
        if scores[i] is None or scores[i] >= 0:
            continue
        if samples[i]["voice"] == POOL or samples[i]["tokens"] < candidate_tokens:
            continue
        group = nearest_group[i]
        nearest = min(groups[group], key=lambda j: distance(vectors[i], vectors[j]))
        unit = samples[i]
        candidate = {k: unit.get(k) for k in ("source", "line", "end_line", "kind", "voice", "scene")}
        candidate.update(voice=unit.get("original_voice") or unit["voice"],
                         silhouette=scores[i], text=unit.get("text", ""),
                         nearest_profile=group, nearest_voice=samples[nearest].get("original_voice"),
                         nearest_source=samples[nearest]["source"],
                         nearest_line=samples[nearest]["line"], nearest_text=samples[nearest].get("text", ""))
        result["candidates"].append(candidate)
        if len(result["candidates"]) == 10:
            break
    if cluster_count and 2 <= len(samples) <= cluster_limit:
        matrix = [[0.0] * len(samples) for _ in samples]
        for i in range(len(samples)):
            for j in range(i + 1, len(samples)):
                matrix[i][j] = matrix[j][i] = distance(vectors[i], vectors[j])
        cut, merges = clustering(matrix, min(cluster_count, len(samples)))
        result["clusters"] = [{"members": [{"source": samples[i]["source"],
                                              "line": samples[i]["line"], "profile": labels[i],
                                              "sample_index": i, "scene": samples[i]["scene"],
                                              "end_line": samples[i]["end_line"],
                                              "unit_ids": samples[i].get("members", [samples[i].get("id")])}
                                             for i in indices]} for indices in cut]
        result["merges"] = merges
    elif cluster_count and len(samples) > cluster_limit:
        result["clusters_skipped"] = len(samples)
    return result


def identifiability(windows, channel, permutations=20, seed=0, min_centroid=3):
    """Nearest-centroid recognition of each dialogue window from other sources only.

    A voice recognised from other chapters is stable across them; a miss means the window
    sounds more like another voice's other chapters, or the voice itself changed."""
    items = [w for w in windows if w["kind"] == "dialogue" and w["voice"] != POOL and w["features"][channel]]
    vectors = vectorize([w["features"][channel] for w in items])
    sources = [w["source"] for w in items]
    source_list = sorted(set(sources))

    def evaluate(labels):
        part = defaultdict(Counter)
        count = Counter()
        for vector, label, source in zip(vectors, labels, sources):
            part[(label, source)].update(vector)
            count[(label, source)] += 1
        voices = sorted(set(labels))
        total = {v: summed(part[(v, s)] for s in source_list) for v in voices}
        totals = {v: sum(count[(v, s)] for s in source_list) for v in voices}
        centroids = {}
        for s in source_list:
            centroids[s] = {}
            for v in voices:
                if totals[v] - count[(v, s)] >= min_centroid:
                    c = Counter(total[v])
                    c.subtract(part[(v, s)])
                    centroids[s][v] = normalized({k: x for k, x in c.items() if x > 1e-12})
        predictions = []
        for vector, label, source in zip(vectors, labels, sources):
            options = centroids[source]
            if label not in options:
                predictions.append(None)
                continue
            predictions.append(min(options, key=lambda v: (distance(vector, options[v]), v)))
        return predictions

    def balanced(labels, predictions):
        per = defaultdict(lambda: [0, 0])
        for label, predicted in zip(labels, predictions):
            if predicted is not None:
                per[label][0] += predicted == label
                per[label][1] += 1
        return sum(h / n for h, n in per.values()) / len(per) if per else None

    labels = [w["voice"] for w in items]
    predictions = evaluate(labels)
    voices = {}
    for w, predicted in zip(items, predictions):
        entry = voices.setdefault(w["voice"], {"windows": 0, "evaluated": 0, "hits": 0,
                                               "sources": set(), "by_source": {}, "confused_with": Counter()})
        entry["windows"] += 1
        entry["sources"].add(w["source"])
        if predicted is None:
            continue
        entry["evaluated"] += 1
        entry["hits"] += predicted == w["voice"]
        hits = entry["by_source"].setdefault(w["source"], [0, 0])
        hits[0] += predicted == w["voice"]
        hits[1] += 1
        if predicted != w["voice"]:
            entry["confused_with"][predicted] += 1
    for entry in voices.values():
        entry["sources"] = len(entry["sources"])
        entry["accuracy"] = entry["hits"] / entry["evaluated"] if entry["evaluated"] else None
        entry["confused_with"] = entry["confused_with"].most_common(3)
    evaluated = [(lab, p) for lab, p in zip(labels, predictions) if p is not None]
    rng = random.Random(seed)
    null = []
    for _ in range(permutations):
        shuffled = labels[:]
        rng.shuffle(shuffled)
        score = balanced(shuffled, evaluate(shuffled))
        if score is not None:
            null.append(score)
    null.sort()
    return {"voices": voices, "evaluated": len(evaluated),
            "accuracy": sum(lab == p for lab, p in evaluated) / len(evaluated) if evaluated else None,
            "balanced_accuracy": balanced(labels, predictions),
            "null": {"permutations": len(null), "mean": statistics.fmean(null) if null else None,
                     "p95": null[min(len(null) - 1, math.ceil(0.95 * len(null)) - 1)] if null else None},
            "unevaluable": sorted(v for v, e in voices.items() if not e["evaluated"])}


def matched_distances(units, focus, size=150, repeats=30, seed=0):
    """Distances between equal-sized random draws, with each voice's split-half spread as reference."""
    rng = random.Random(seed)
    sources = list(dict.fromkeys(u["source"] for u in units))
    channels = {}
    for channel in ("style", "role"):
        # Role markers are sparse in narration; compare narration only by form and syntax.
        pool = [u for u in units if u["features"][channel] and (channel == "style" or u["kind"] == "dialogue")]
        df = Counter(k for u in pool for k in u["features"][channel])
        groups = defaultdict(list)
        for u in pool:
            groups[(profile(u), u["source"])].append(u)
        tokens = {k: sum(u["tokens"] for u in v) for k, v in groups.items()}

        def draw(items, count):
            order = items[:]
            rng.shuffle(order)
            out, acc, total = [], Counter(), 0
            for u in order:
                acc.update(u["features"][channel])
                total += u["tokens"]
                if total >= size:
                    out.append(weighted(acc, df, len(pool)))
                    acc, total = Counter(), 0
                    if len(out) == count:
                        return out
            return None

        def between(a, b):
            values = []
            for _ in range(repeats):
                x, y = draw(a, 1), draw(b, 1)
                if not x or not y:
                    return None
                values.append(distance(x[0], y[0]))
            return statistics.fmean(values)

        def within(items):
            values = []
            for _ in range(repeats):
                halves = draw(items, 2)
                if not halves:
                    return None
                values.append(distance(*halves))
            return statistics.fmean(values)

        rows = []
        for source in sources:
            here = {p: items for (p, s), items in groups.items() if s == source}
            enough = {p for p in here if tokens[(p, source)] >= size}
            narrators = [p for p in enough if p.startswith("narration:")]
            narrator = max(narrators, key=lambda p: tokens[(p, source)]) if narrators else None
            for p in sorted(enough):
                elsewhere = [u for (q, s), items in groups.items() if q == p and s != source for u in items]
                rows.append({"source": source, "profile": p, "tokens": tokens[(p, source)],
                             "within": within(here[p]),
                             "focus": between(here[p], here[focus])
                             if focus and p != focus and focus in enough else None,
                             "narration": between(here[p], here[narrator])
                             if narrator and p != narrator else None,
                             "other_sources": between(here[p], elsewhere)
                             if sum(u["tokens"] for u in elsewhere) >= size else None})
        spreads = [r["within"] for r in rows if r["within"] is not None]
        baseline = statistics.median(spreads) if spreads else None
        for row in rows:
            reference = row["within"] if row["within"] is not None else baseline
            row["reference"] = reference
            row["ratios"] = {k: row[k] / reference for k in ("focus", "narration", "other_sources")
                             if row[k] is not None and reference}
        drift = [r["ratios"]["other_sources"] for r in rows if "other_sources" in r["ratios"]]
        typical = statistics.median(drift) if drift else None
        for row in rows:
            ratios = row["ratios"]
            row["flags"] = (["focus_close"] if ratios.get("focus", 9) < 1.05 else []) + (
                ["changed"] if typical and ratios.get("other_sources", 0) > typical * 1.15 else [])
        channels[channel] = {"baseline_within": baseline, "typical_change": typical, "rows": rows}
    return {"tokens": size, "repeats": repeats, "focus": focus, "channels": channels}


def markers(units):
    """Observed role-language markers per dialogue voice, source and addressee."""
    table = {}
    for u in units:
        if u["kind"] != "dialogue":
            continue
        key = (u.get("original_voice") or u["voice"], u["source"], canonical_addressee(u.get("addressee")))
        row = table.setdefault(key, {"turns": set(), "sentences": 0, "tokens": 0, "polite": 0, "plain": 0,
                                     "self": Counter(), "address": Counter(), "ending": Counter(),
                                     "interjection": Counter(), "honorific": Counter(), "variant": Counter()})
        row["turns"].add(turn_key(u))
        row["sentences"] += 1
        row["tokens"] += u["tokens"]
        for key_, count in u["features"]["role"].items():
            family, value = key_.split("|", 1)
            if family == "register":
                row[value] += count
            else:
                row[family][value] += count
    result = []
    for (voice, source, addressee), row in table.items():
        registered = row["polite"] + row["plain"]
        result.append({"voice": voice, "source": source, "addressee": addressee,
                       "utterances": len(row["turns"]), "sentences": row["sentences"], "tokens": row["tokens"],
                       "polite_rate": row["polite"] / registered if registered else None,
                       **{f: row[f].most_common() for f in ("self", "address", "ending", "interjection",
                                                            "honorific", "variant")}})
    return sorted(result, key=lambda r: (r["voice"], r["source"], r["addressee"] or ""))


def variant_examples(shaped):
    """Retain short, unlabelled and minor voices, without pooling them."""
    totals = Counter()
    hits = defaultdict(list)
    for u in shaped:
        group = (u["kind"], u["voice"], u["source"], canonical_addressee(u.get("addressee")))
        totals[group] += 1
        for key, count in u["features"]["role"].items():
            if key.startswith("variant|"):
                hits[(key.split("|", 1)[1], group)].append(
                    {"line": u["line"], "text": u["text"], "count": count})
    rows = []
    for (variant, group), examples in hits.items():
        kind, voice, source, addressee = group
        rows.append({"variant": variant, "kind": kind, "voice": voice, "source": source,
                     "addressee": addressee, "sentences": totals[group], "examples": examples})
    return sorted(rows, key=lambda r: (r["variant"], r["kind"] != "narration", r["voice"] or "",
                                       r["source"], r["addressee"] or ""))


def load_expectations(path, root=ROOT):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != EXPECT_SCHEMA:
        raise ValueError(f"期待値ファイルのschemaは{EXPECT_SCHEMA}にしてください")

    def words(value, name):
        if not isinstance(value, list) or not all(isinstance(w, str) and w.strip() for w in value):
            raise ValueError(f"{name}は空でない文字列の配列にしてください")

    def rule(value, name, nested):
        if not isinstance(value, dict):
            raise ValueError(f"{name}はオブジェクトにしてください")
        allowed = {"self", "address", "avoid", "avoid_variants", "polite_min", "polite_max"} | (
            set() if nested else {"source", "by_addressee"})
        unknown = set(value) - allowed
        if unknown:
            raise ValueError(f"{name}: 未対応の項目 {sorted(unknown)}")
        for key in ("self", "address", "avoid", "avoid_variants"):
            if key in value:
                words(value[key], f"{name}.{key}")
        unknown_variants = set(value.get("avoid_variants", [])) - VARIANT_NAMES
        if unknown_variants:
            raise ValueError(f"{name}.avoid_variants: 未対応の語形 {sorted(unknown_variants)}")
        for key in ("polite_min", "polite_max"):
            if key in value and (not isinstance(value[key], (int, float)) or not 0 <= value[key] <= 1):
                raise ValueError(f"{name}.{key}は0から1の数にしてください")
        if not nested:
            reference = value.get("source")
            if not isinstance(reference, str) or not (root / reference.split("#", 1)[0]).is_file():
                raise ValueError(f"{name}.sourceに根拠の口調資料（リポジトリ内のパス）を指定してください")
            if "by_addressee" in value:
                groups = {}
                if not isinstance(value["by_addressee"], dict):
                    raise ValueError(f"{name}.by_addresseeはオブジェクトにしてください")
                for addressee, sub in value["by_addressee"].items():
                    group = canonical_addressee(addressee)
                    if group in groups:
                        raise ValueError(f"{name}.by_addresseeで同じ相手が重複しています: {group}")
                    rule(sub, f"{name}.by_addressee.{addressee}", True)
                    groups[group] = sub
                value["by_addressee"] = groups

    voices = data.get("voices", {})
    if not isinstance(voices, dict):
        raise ValueError("voicesはオブジェクトにしてください")
    for voice, value in voices.items():
        rule(value, voice, False)
    if "avoid_all" in data:
        words(data["avoid_all"], "avoid_all")
        reference = data.get("avoid_all_source")
        if not isinstance(reference, str) or not (root / reference.split("#", 1)[0]).is_file():
            raise ValueError("avoid_allにはavoid_all_sourceで根拠の資料（リポジトリ内のパス）を示してください")
    return data


def rule_for(expect, voice, addressee):
    base = expect.get("voices", {}).get(voice)
    if base is None:
        return None
    rule = {k: v for k, v in base.items() if k != "by_addressee"}
    if addressee:
        rule.update(base.get("by_addressee", {}).get(addressee, {}))
    return rule


def check_expectations(units, shaped, expect):
    """Compare observed forms with targets transcribed from the voice documents."""
    found = []
    polite = defaultdict(lambda: [0, 0, None])
    for u in units:
        if u["kind"] != "dialogue":
            continue
        voice = u.get("original_voice") or u["voice"]
        addressee = canonical_addressee(u.get("addressee"))
        rule = rule_for(expect, voice, addressee)
        if not rule:
            continue
        place = {"voice": voice, "source": u["source"], "line": u["line"], "addressee": addressee}
        role = u["features"]["role"]
        for family, label in (("self", "自称"), ("address", "対称")):
            if family in rule:
                for key in role:
                    value = key.split("|", 1)[1]
                    if key.startswith(family + "|") and value not in rule[family]:
                        found.append({**place, "check": label, "value": value, "text": u["text"]})
        for word in rule.get("avoid", []):
            if word in u["text"]:
                found.append({**place, "check": "避ける語", "value": word, "text": u["text"]})
        for variant in rule.get("avoid_variants", []):
            if "variant|" + variant in role:
                found.append({**place, "check": "避ける語形", "value": variant, "text": u["text"]})
        if "polite_min" in rule or "polite_max" in rule:
            entry = polite[(voice, u["source"], addressee)]
            entry[0] += role.get("register|polite", 0)
            entry[1] += role.get("register|polite", 0) + role.get("register|plain", 0)
            entry[2] = entry[2] or rule
    for (voice, source, addressee), (count, total, rule) in polite.items():
        if total < 5:
            continue
        rate = count / total
        if rate < rule.get("polite_min", 0) or rate > rule.get("polite_max", 1):
            found.append({"voice": voice, "source": source, "line": None, "addressee": addressee,
                          "check": "丁寧体の割合", "value": f"{rate:.0%}（{total}文）", "text": ""})
    for u in shaped:
        for word in expect.get("avoid_all", []):
            if word in u["text"]:
                found.append({"voice": u.get("voice"), "source": u["source"], "line": u["line"],
                              "addressee": canonical_addressee(u.get("addressee")),
                              "check": "全体で避ける語", "value": word,
                              "text": u["text"]})
    return sorted(found, key=lambda f: (f["source"], f["line"] or 0, f["check"]))


def minor_register(units, minor):
    """Do the pooled minor voices all share one register?"""
    def summary(selected):
        endings, polite, total = Counter(), 0, 0
        users = defaultdict(set)
        for u in selected:
            role = u["features"]["role"]
            for key, count in role.items():
                if key.startswith("ending|"):
                    endings[key[7:]] += count
                    users[key[7:]].add(u.get("original_voice") or u["voice"])
            polite += role.get("register|polite", 0)
            total += role.get("register|polite", 0) + role.get("register|plain", 0)
        size = sum(endings.values())
        return {"sentences": len(selected), "voices": len({u.get("original_voice") or u["voice"] for u in selected}),
                "polite_rate": polite / total if total else None,
                "endings": [{"ending": e, "share": c / size, "voices": len(users[e])}
                            for e, c in endings.most_common(5)]}
    dialogue = [u for u in units if u["kind"] == "dialogue"]
    pooled = [u for u in dialogue if (u.get("original_voice") or u["voice"]) in minor]
    others = [u for u in dialogue if (u.get("original_voice") or u["voice"]) not in minor]
    tokens = Counter()
    for u in pooled:
        tokens[u.get("original_voice") or u["voice"]] += u["tokens"]
    return {"members": dict(sorted(tokens.items(), key=lambda x: -x[1])),
            "minor": summary(pooled) if pooled else None, "major": summary(others) if others else None}


def comma_distribution(units, width):
    """Count full non-overlapping blocks, retaining the tail in overall rates."""
    text = "".join("".join(u["text"].split()) for u in units)
    counts = Counter(text.count("、", i, i + width)
                     for i in range(0, len(text) - width + 1, width))
    commas = text.count("、")
    return {"chars": len(text), "commas": commas,
            "per_100": 100 * commas / len(text) if text else None,
            "histogram": dict(sorted(counts.items())), "tail_chars": len(text) % width}


def chapter_commas(manifest, width):
    units = [u for u in manifest["units"] if u["include"] and u["kind"] != "quotation"]
    narration = [u for u in units if u["kind"] == "narration"]
    dialogue = [u for u in units if u["kind"] == "dialogue"]
    voices = {}
    for u in dialogue:
        voices.setdefault(u["voice"], []).append(u)
    rows = []
    for kind, group in (("all", units), ("narration", narration), ("dialogue", dialogue)):
        rows.append({"kind": kind, **comma_distribution(group, width)})
    for voice, group in voices.items():
        rows.append({"kind": "voice", "voice": voice, **comma_distribution(group, width)})
    baseline = next(r["per_100"] for r in rows if r["kind"] == "narration")
    for row in rows:
        rate = row["per_100"]
        row["minus_narration"] = rate - baseline if rate is not None and baseline is not None else None
    return {"source": manifest["source"], "rows": rows}


def source_shapes(shaped, sources):
    """Narration and dialogue shape per source, flagged against the other sources."""
    rows = []
    for source in sources:
        narration = [u for u in shaped if u["source"] == source and u["kind"] == "narration"]
        dialogue = [u for u in shaped if u["source"] == source and u["kind"] == "dialogue"]
        ends = Counter(u["ending_class"] for u in narration)
        n_chars = sum(len(u["text"]) for u in narration)
        d_chars = sum(len(u["text"]) for u in dialogue)
        turns = Counter()
        for u in dialogue:
            turns[turn_key(u)] += len(u["text"])
        count = len(narration)
        rows.append({"source": source, "narration_sentences": count,
                     "metrics": {"narration_chars": n_chars / count if count else None,
                                 **{name: ends[cls] / count if count else None for name, cls in (
                                     ("past", "た"), ("verb_present", "動詞終止"), ("noun_end", "体言止め"),
                                     ("negative", "否定"), ("copula", "だ・である"))},
                                 "dialogue_share": d_chars / (d_chars + n_chars) if d_chars + n_chars else None,
                                 "turn_chars": statistics.fmean(turns.values()) if turns else None},
                     "flags": []})
    for row in rows:
        for metric, value in row["metrics"].items():
            others = [r["metrics"][metric] for r in rows
                      if r is not row and r["metrics"][metric] is not None and r["narration_sentences"] >= 20]
            if value is None or len(others) < 3:
                continue
            mean, sd = statistics.fmean(others), statistics.stdev(others)
            if sd and abs(value - mean) > 2 * sd:
                row["flags"].append({"metric": metric, "value": value, "others_mean": mean, "others_sd": sd})
    return rows


def repeated_lines(shaped, min_chars=10):
    """Identical dialogue turns or narration sentences at different places."""
    entries = {}
    for u in shaped:
        key = (u["source"], turn_key(u)) if u["kind"] == "dialogue" else (u["source"], u["id"])
        entry = entries.setdefault(key, {"source": u["source"], "line": u["line"], "kind": u["kind"],
                                         "voice": u.get("voice"), "text": ""})
        entry["text"] += u["text"]
    groups = defaultdict(list)
    for entry in entries.values():
        normal = "".join(c for c in entry["text"] if c not in PUNCT and not c.isspace())
        if len(normal) >= min_chars:
            groups[normal].append(entry)
    return [{"text": items[0]["text"], "occurrences": [{k: e[k] for k in ("source", "line", "kind", "voice")}
                                                        for e in items]}
            for items in groups.values() if len(items) > 1]


def ambiguous_runs(ordered, speakers=None, min_turns=4):
    """Runs of quoted turns where three or more voices speak and no narration names anyone."""
    speakers = speakers or {}
    found = []
    for source, units in ordered.items():
        voices = defaultdict(set)
        for u in units:
            if u["kind"] == "dialogue" and u.get("voice"):
                voices[u["scene"]].add(u["voice"])
        names = {scene: {n for v in vs for n in speakers.get(v, [v])} for scene, vs in voices.items()}
        run, scene = [], None

        def flush():
            known = {r["voice"] for r in run if r["voice"]}
            if len(run) >= min_turns and len(known) >= 3:
                found.append({"source": source, "scene": scene, "line": run[0]["line"],
                              "end_line": run[-1]["end_line"], "turns": len(run),
                              "voices": sorted(known), "unlabelled": sum(not r["voice"] for r in run)})
            run.clear()

        for u in units:
            if u["scene"] != scene:
                flush()
                scene = u["scene"]
            if u["kind"] != "dialogue":
                if any(n in u["text"] for n in names.get(scene, ())):
                    flush()
                continue
            if run and run[-1]["turn"] == turn_key(u):
                run[-1]["end_line"] = u["end_line"]
                continue
            run.append({"turn": turn_key(u), "voice": u.get("voice"), "line": u["line"], "end_line": u["end_line"]})
        flush()
    return found


def review(manifests, window_tokens=80, min_tokens=5, masks=(), clusters=3, max_samples=20000,
           min_voice_tokens=150, match_tokens=150, repeats=30, permutations=20, seed=0,
           focus=None, expect=None, speakers=None, repeat_chars=10, ambiguous_turns=4,
           cluster_limit=1500, min_group=10, candidate_tokens=8, comma_chars=100):
    tokenizer = make_tokenizer()
    units, shaped, ordered, seen = [], [], {}, set()
    coverage = Counter(total=0, labelled=0, unlabelled=0, excluded=0, empty=0, hinted=0, accepted_guesses=0)
    scenes = Counter()
    for manifest in manifests:
        if manifest["source"] in seen:
            raise ValueError("同じ本文を二重に集計できません")
        seen.add(manifest["source"])
        ordered[manifest["source"]] = manifest["units"]
        for original in manifest["units"]:
            unit = dict(original)
            unit.setdefault("source", manifest["source"])
            coverage["total"] += 1
            if not unit["include"] or unit["kind"] == "quotation":
                coverage["excluded"] += 1
                continue
            tokens = tokenize(unit["text"], tokenizer, masks)
            unit["features"], unit["tokens"] = features(tokens, unit["text"])
            unit["ending_class"] = ending_class(tokens)
            if not unit["tokens"]:
                coverage["empty"] += 1
                continue
            shaped.append(unit)
            coverage["hinted"] += bool(unit.get("hint"))
            if unit["voice"] is None:
                coverage["unlabelled"] += 1
                continue
            guess = unit.get("guess") or {}
            coverage["accepted_guesses"] += guess.get("voice") == unit["voice"]
            coverage["labelled"] += 1
            units.append(unit)
        scenes[manifest["source"]] = len({u["scene"] for u in manifest["units"]})
    voice_tokens = Counter()
    for u in units:
        if u["kind"] == "dialogue":
            voice_tokens[u["voice"]] += u["tokens"]
    minor = {v for v, n in voice_tokens.items() if n < min_voice_tokens}
    pooled = []
    for u in units:
        item = dict(u, original_voice=u["voice"])
        if u["kind"] == "dialogue" and u["voice"] in minor:
            item["voice"] = POOL
        pooled.append(item)
    narrators = {u["voice"] for u in units if u["kind"] == "narration"}
    if focus is None and len(narrators) == 1:
        focus = next(iter(narrators))
    focus_profile = f"dialogue:{focus}" if focus and focus in voice_tokens and focus not in minor else None
    spoken = utterances(pooled, min_tokens)
    windows, discarded = make_samples(pooled, window_tokens)
    if max(len(spoken), len(windows)) > max_samples:
        raise ValueError(f"比較対象が{max_samples}件を超えています。章・場面を絞るか--max-samplesを指定してください")
    spoken_count = Counter(profile(s) for s in spoken)
    window_count = Counter(profile(s) for s in windows)
    inventory = {}
    for label in sorted({profile(u) for u in units}):
        group = [u for u in units if profile(u) == label]
        inventory[label] = {"units": len(group), "tokens": sum(u["tokens"] for u in group),
                            "sources": len({u["source"] for u in group}),
                            "pooled": group[0]["kind"] == "dialogue" and group[0]["voice"] in minor,
                            "utterances": spoken_count[label], "windows": window_count[label]}
    analyses = {"windows": {}, "utterances": {}}
    for cohort in ("dialogue", "narration", "all"):
        subset = [s for s in windows if cohort == "all" or s["kind"] == cohort]
        analyses["windows"][cohort] = {c: analyze(subset, c, clusters, cluster_limit) for c in CHANNELS}
    for cohort in ("dialogue", "narration"):
        subset = [s for s in spoken if s["kind"] == cohort]
        analyses["utterances"][cohort] = {c: analyze(subset, c, min_group=min_group,
                                                     candidate_tokens=candidate_tokens) for c in CHANNELS}
    warnings = ["数値は見直す場所を探す手がかりです。人物らしさや文学的な良さの合否ではありません。点数を上げるための改稿はしません。",
                "一章・一場面だけの声は、題材や相手との関係と区別できません。",
                "異なる実行の値は、対象本文・ラベル・設定を揃えて比較してください。TF-IDFは実行ごとに算出します。"]
    if coverage["unlabelled"]:
        warnings.append("未ラベルの文があります。対応範囲に限った部分評価です。")
    if coverage["accepted_guesses"]:
        warnings.append(f"推定話者と同じラベルの文が{coverage['accepted_guesses']}件あります。採用前に本文で確認したか確かめてください。")
    if coverage["hinted"]:
        warnings.append(f"引用・朗読・書簡の可能性がある文が{coverage['hinted']}件評価に含まれています。hintを確認してください。")
    single = [s for s, n in scenes.items() if n == 1 and len(ordered[s]) > 150]
    if single:
        warnings.append("場面が1つしかない本文があります（" + ", ".join(single) +
                        "）。題材・相手の違いが声の差に混ざります。extract --scene-at または label --scene で分けてください。")
    return {"schema": SCHEMA, "analyzer": {"name": "Janome", "version": version("Janome"),
            "dictionary": f"bundled IPADIC + {USER_DICTIONARY.name}",
            "dictionary_sha256": hashlib.sha256(USER_DICTIONARY.read_bytes()).hexdigest(),
            "features": "tfidf-family-l2/v4"},
            "settings": {"window_tokens": window_tokens, "min_tokens": min_tokens, "masks": list(masks),
                         "clusters": clusters, "min_voice_tokens": min_voice_tokens,
                         "match_tokens": match_tokens, "repeats": repeats, "permutations": permutations,
                         "seed": seed, "focus": focus, "repeat_chars": repeat_chars,
                         "ambiguous_turns": ambiguous_turns, "min_group": min_group,
                         "candidate_tokens": candidate_tokens, "comma_chars": comma_chars},
            "sources": [{"source": m["source"], "sha256": m["sha256"], "scenes": scenes[m["source"]]}
                        for m in manifests],
            "coverage": dict(coverage), "utterance_samples": len(spoken),
            "inventory": inventory, "pooled_voices": sorted(minor),
            "window_samples": len(windows), "discarded_tail_tokens": discarded,
            "warnings": warnings,
            "identifiability": {c: identifiability(windows, c, permutations, seed) for c in CHANNELS},
            "matched": matched_distances(pooled, focus_profile, match_tokens, repeats, seed),
            "markers": markers(units),
            "variants": variant_examples(shaped),
            "expectations": check_expectations(units, shaped, expect) if expect else None,
            "minor_voices": minor_register(units, minor),
            "commas": [chapter_commas(m, comma_chars) for m in manifests],
            "shapes": source_shapes(shaped, [m["source"] for m in manifests]),
            "repeats": repeated_lines(shaped, repeat_chars),
            "attribution": ambiguous_runs(ordered, speakers, ambiguous_turns),
            "analyses": analyses}


SHAPE_NAMES = {"narration_chars": "地の文の平均字数", "past": "地の文「た」止め", "verb_present": "動詞終止",
               "noun_end": "体言止め", "negative": "否定止め", "copula": "だ・である止め",
               "dialogue_share": "会話の字数比", "turn_chars": "発話の平均字数"}


def markdown(report, limit=40):
    def number(value, digits=3):
        return "算出不可" if value is None else f"{value:.{digits}f}"

    def rate(value):
        return "-" if value is None else f"{value:.0%}"

    def short(source):
        return Path(source).stem

    def top(pairs, n):
        return " ".join(f"{k}{c}" for k, c in pairs[:n]) or "-"

    settings = report["settings"]
    lines = ["# 声のレビュー（試作）", "", "本文は変更していません。数値は見直す場所を探すための参考です。", "",
             "## 集計範囲", "", f"- 形態素解析: Janome {report['analyzer']['version']}（{report['analyzer']['dictionary']}）",
             f"- 発話・文: {report['utterance_samples']}件 / 集約標本: {report['window_samples']}件",
             f"- ラベル集計: {json.dumps(report['coverage'], ensure_ascii=False)}",
             f"- 集約時に不足して除いた末尾: {report['discarded_tail_tokens']}形態素",
             f"- 設定: {json.dumps(settings, ensure_ascii=False)}", ""]
    lines += [f"- {w}" for w in report["warnings"]]
    lines.extend(["", "| 声 | ラベル済み単位 | 形態素 | 章 | 発話・文の標本 | 集約標本 |",
                  "|---|---:|---:|---:|---:|---:|"])
    for label, item in report["inventory"].items():
        if not item["pooled"]:
            lines.append(f"| {label} | {item['units']} | {item['tokens']} | {item['sources']} | "
                         f"{item['utterances']} | {item['windows']} |")
    if report["pooled_voices"]:
        lines.extend(["", f"会話の形態素が{settings['min_voice_tokens']}未満の声は「{POOL}」にまとめました: "
                      + "、".join(report["pooled_voices"])])

    lines.extend(["", "## 1. 章をまたぐ一貫性", "",
                  "会話の集約標本を、同じ章を除いた各声の重心と比べ、最も近い声を答えにします。"
                  "当たらない声は、他の声に似ているか、章によって声が変わっています。", "",
                  "| 声 | 窓 | 章 | " + " | ".join(CHANNEL_NAMES[c] for c in CHANNELS) + " | 章ごと（役割語） | 取り違え先（役割語） |",
                  "|---|---:|---:|" + "---:|" * len(CHANNELS) + "---|---|"])
    ident = report["identifiability"]
    for voice, entry in sorted(ident["role"]["voices"].items(), key=lambda x: -x[1]["windows"]):
        if not any(ident[c]["voices"].get(voice, {}).get("evaluated") for c in CHANNELS):
            continue
        cells = []
        for c in CHANNELS:
            e = ident[c]["voices"].get(voice)
            cells.append(f"{e['hits']}/{e['evaluated']}" if e and e["evaluated"] else "評価不可")
        by_source = " ".join(f"{short(s)}:{h}/{n}" for s, (h, n) in sorted(entry["by_source"].items()))
        confused = " ".join(f"{v}{n}" for v, n in entry["confused_with"])
        lines.append(f"| {voice} | {entry['windows']} | {entry['sources']} | " + " | ".join(cells) +
                     f" | {by_source or '-'} | {confused or '-'} |")
    lines.append("")
    for c in CHANNELS:
        e = ident[c]
        lines.append(f"- {CHANNEL_NAMES[c]}: 声ごとの平均 {number(e['balanced_accuracy'], 2)}"
                     f"（ラベル置換{e['null']['permutations']}回の偶然水準 平均 {number(e['null']['mean'], 2)}、"
                     f"95% {number(e['null']['p95'], 2)}）")
    if ident["role"]["unevaluable"]:
        lines.append("- 評価不可（他の章に比べる標本がない）: " + "、".join(ident["role"]["unevaluable"]))
    lines.append("- 偶然水準を上回らない特徴は、この本文の声を区別する根拠になりません。")

    matched = report["matched"]
    lines.extend(["", f"## 2. 量を揃えた距離（各{matched['tokens']}形態素、{matched['repeats']}回抽出）", "",
                  f"焦点: {matched['focus'] or 'なし'}。値は平均コサイン距離、括弧内は同じ声の内部の揺れ（同じ章の発話を二分した標本の距離）に対する比です。"
                  "↔焦点の比が1.05未満なら内部の揺れと区別できないほど近いとみます。↔自分の他章の比は章が違えば題材や相手も変わるため1を超えやすく、"
                  "全行の中央値の1.15倍を超えたものだけ「他章から変化」とします。役割語は会話だけを比べます。", ""])
    for channel, data in matched["channels"].items():
        lines.extend([f"### {CHANNEL_NAMES[channel]}（内部の揺れの中央値 {number(data['baseline_within'])}、"
                      f"他章との比の中央値 {number(data['typical_change'], 2)}）", "",
                      "| 章 | 声 | 形態素 | ↔焦点 | ↔地の文 | ↔自分の他章 | 内部の揺れ | 注意 |",
                      "|---|---|---:|---:|---:|---:|---:|---|"])
        for row in data["rows"]:
            def cell(key):
                value = row[key]
                return "-" if value is None else f"{value:.3f} ({row['ratios'][key]:.2f})"
            notes = [{"focus_close": "焦点に近い", "changed": "他章から変化"}[f] for f in row["flags"]]
            lines.append(f"| {short(row['source'])} | {row['profile']} | {row['tokens']} | {cell('focus')} | "
                         f"{cell('narration')} | {cell('other_sources')} | {number(row['within'])} | {' '.join(notes)} |")
        lines.append("")

    lines.extend(["## 3. 会話の標識", "",
                  "観測した自称・対称・文末（末尾の助詞・助動詞）・丁寧体の割合です。人物の目標は口調資料で確認します。", "",
                  "| 声 | 章 | 相手 | 発話 | 丁寧体 | 自称 | 対称 | 文末 | 感動詞 |",
                  "|---|---|---|---:|---:|---|---|---|---|"])
    major = {label.split(":", 1)[1] for label, item in report["inventory"].items()
             if label.startswith("dialogue:") and not item["pooled"]}
    for row in report["markers"]:
        if row["voice"] in major:
            lines.append(f"| {row['voice']} | {short(row['source'])} | {row['addressee'] or '-'} | {row['utterances']} | "
                         f"{rate(row['polite_rate'])} | {top(row['self'], 3)} | {top(row['address'], 3)} | "
                         f"{top(row['ending'], 4)} | {top(row['interjection'], 2)} |")
    lines.extend(["", "### 訛り・縮約と敬語の言い回し", "",
                  "同じ語形を地の文と会話で見比べます。該当文数の分母はその章・声・相手の文数です。"
                  "身分や土地柄、相手との親しさ、引用や物真似の有無を本文で確かめます。", ""])
    by_variant = defaultdict(list)
    for row in report["variants"]:
        by_variant[row["variant"]].append(row)
    if not by_variant:
        lines.append("登録した語形の該当例なし。")
    for variant, rows in by_variant.items():
        counts = Counter()
        for row in rows:
            counts[row["kind"]] += len(row["examples"])
        lines.extend([f"#### {variant}（地の文{counts['narration']}文・会話{counts['dialogue']}文）", ""])
        for row in rows:
            voice = row["voice"] or "未ラベル"
            who = f"地の文・{voice}" if row["kind"] == "narration" else f"会話・{voice}→{row['addressee'] or '未指定'}"
            examples = row["examples"]
            lines.append(f"- [{who}] {short(row['source'])} （{len(examples)}/{row['sentences']}文）")
            for example in examples[:limit]:
                lines.append(f"  - {row['source']}:{example['line']} {example['text']}")
            if len(examples) > limit:
                lines.append(f"  - ほか{len(examples) - limit}文はJSONを参照")
        lines.append("")
    if report["expectations"] is not None:
        found = report["expectations"]
        lines.extend(["", f"### 口調の期待値との照合: {len(found)}件", "",
                      "期待値ファイルは口調資料からの転記です。外れた文は、相手・場面・意図を本文で確かめてから判断します。", ""])
        for f in found[:limit]:
            where = f"{f['source']}:{f['line']}" if f["line"] else f["source"]
            lines.append(f"- {where} [{f['voice']}{'→' + f['addressee'] if f['addressee'] else ''}] "
                         f"{f['check']}: {f['value']}" + (f"\n  > {f['text']}" if f["text"] else ""))
        if len(found) > limit:
            lines.append(f"- ほか{len(found) - limit}件はJSONを参照")

    minor = report["minor_voices"]
    lines.extend(["", "## 4. 少数の声", ""])
    if minor["minor"]:
        m = minor["minor"]
        lines.append(f"- {m['voices']}人・{m['sentences']}文。丁寧体 {rate(m['polite_rate'])}。文末: " +
                     "、".join(f"{e['ending']} {e['share']:.0%}（{e['voices']}人）" for e in m["endings"]))
        if minor["major"]:
            j = minor["major"]
            lines.append(f"- 比較: 主要な声 {j['voices']}人・丁寧体 {rate(j['polite_rate'])}。文末: " +
                         "、".join(f"{e['ending']} {e['share']:.0%}" for e in j["endings"]))
        lines.append("- 多くの人が同じ文末を使っているなら、名のない人物の口調が一色になっていないか本文で確かめます。")
    else:
        lines.append("まとめた声はありません。")

    lines.extend(["", "## 5. 章ごとの形", "",
                  "| 章 | 地の文の文 | " + " | ".join(SHAPE_NAMES.values()) + " |",
                  "|---|---:|" + "---:|" * len(SHAPE_NAMES)])
    for row in report["shapes"]:
        cells = []
        for key, value in row["metrics"].items():
            cells.append("-" if value is None else (f"{value:.1f}" if key.endswith("chars") else f"{value:.0%}"))
        lines.append(f"| {short(row['source'])} | {row['narration_sentences']} | " + " | ".join(cells) + " |")
    flagged = [(row, f) for row in report["shapes"] for f in row["flags"]]
    lines.append("")
    for row, f in flagged:
        lines.append(f"- {row['source']}: {SHAPE_NAMES[f['metric']]} {f['value']:.3g}"
                     f"（他章 {f['others_mean']:.3g}±{f['others_sd']:.2g}）。意図した変化か確かめます。")
    if not flagged:
        lines.append("他章の平均から標準偏差の2倍を超えて外れた値はありません（比較できる章が3つ未満なら判定しません）。")

    width = settings["comma_chars"]
    lines.extend(["", f"### 読点の密度と分布（{width}字区切り）", "",
                  "各区分の文を本文順につなぎます。分布は「読点数×区間数」。末尾の端数は密度にだけ含めます。"
                  "話者別は会話の内訳です。短い発話の密度は参考値です。", "",
                  "| 章 | 区分 | 字数 | 読点 | 100字あたり | 地の文との差 | 分布 | 端数字数 |",
                  "|---|---|---:|---:|---:|---:|---|---:|"])
    names = {"all": "全体", "narration": "地の文", "dialogue": "会話"}
    for chapter in report["commas"]:
        for row in chapter["rows"]:
            name = names.get(row["kind"]) or "会話・" + (row["voice"] or "未ラベル")
            hist = " ".join(f"{n}×{freq}" for n, freq in row["histogram"].items())
            lines.append(f"| {short(chapter['source'])} | {name} | {row['chars']} | {row['commas']} | "
                         f"{number(row['per_100'], 2)} | {number(row['minus_narration'], 2)} | {hist or '-'} | {row['tail_chars']} |")

    lines.extend(["", f"## 6. 繰り返された文（{settings['repeat_chars']}字以上）: {len(report['repeats'])}件", ""])
    for item in report["repeats"][:limit]:
        places = "、".join(f"{o['source']}:{o['line']}[{o['voice'] or '?'}]" for o in item["occurrences"])
        lines.append(f"- {places}\n  > {item['text']}")
    lines.append("意図した反復か、同じ台詞・描写の使い回しかを確かめます。")

    lines.extend(["", f"## 7. 発言者が読み取りにくい連続（{settings['ambiguous_turns']}発話以上・3人以上）: "
                  f"{len(report['attribution'])}件", "",
                  "間の地の文に話者の名前（--speakersの別名を含む）がない連続です。内容から明らかなら直す必要はありません。", ""])
    for item in report["attribution"][:limit]:
        lines.append(f"- {item['source']}:{item['line']}-{item['end_line']} {item['turns']}発話: "
                     + "、".join(item["voices"]) + (f"（未ラベル{item['unlabelled']}）" if item["unlabelled"] else ""))

    lines.extend(["", "## 8. 発話単位の見直し候補", "",
                  "同じ声の他の発話より、別の声のまとまりに近かった発話です。誤りの判定ではありません。少数の声は候補にしません。"])
    for cohort in ("dialogue", "narration"):
        lines.extend(["", f"### {cohort}", ""])
        for channel in ("style", "role"):
            candidates = report["analyses"]["utterances"][cohort][channel]["candidates"]
            lines.append(f"{CHANNEL_NAMES[channel]}:")
            if not candidates:
                lines.append("- 候補なし（分離が十分という意味ではありません。標本数も確認してください）。")
            for c in candidates:
                text = c["text"].replace("\n", " ")
                near = (c["nearest_text"] or "").replace("\n", " ")
                lines.append(f"- {c['source']}:{c['line']} [{c['voice']}] s={c['silhouette']:.3f}; 近いまとまり={c['nearest_profile']}"
                             f"\n  > {text}\n  - 例: {c['nearest_source']}:{c['nearest_line']}[{c['nearest_voice']}] {near}")

    lines.extend(["", "## 9. 補助: 分離度・焦点との特徴差・クラスタ", "",
                  "分離度は、正しく書き分けられていても題材や標本量で負になりやすく、単独では判断に使いません。", "",
                  "| 比較 | " + " | ".join(CHANNEL_NAMES[c] for c in CHANNELS) + " |", "|---|" + "---:|" * len(CHANNELS)])
    for cohort in ("dialogue", "narration", "all"):
        channels = report["analyses"]["windows"][cohort]
        lines.append(f"| {cohort} | " + " | ".join(
            f"{number(channels[c]['macro_silhouette'])}（{channels[c]['eligible_profiles']}声）" for c in CHANNELS) + " |")
    focus = f"dialogue:{matched['focus']}" if matched["focus"] else None
    major_profiles = {f"dialogue:{v}" for v in major} | {
        label for label in report["inventory"] if label.startswith("narration:")}
    pairs = [p for p in report["analyses"]["windows"]["all"]["style"]["pairs"]
             if focus in (p["a"], p["b"]) and {p["a"], p["b"]} <= major_profiles]
    if pairs:
        lines.extend(["", "焦点との組（語形・構文、主要な声のみ。全組はJSON）:", ""])
    for pair in pairs[:limit]:
        lines.append(f"- {pair['a']} ↔ {pair['b']}: {number(pair['mean_distance'])}; " + "; ".join(
            f"`{f['feature']}` {f['a']:.3f}/{f['b']:.3f}" for f in pair["features"][:3]))
    for cohort in ("all", "dialogue"):
        result = report["analyses"]["windows"][cohort]["style"]
        if result.get("clusters"):
            lines.extend(["", f"探索用クラスタ（{cohort}、語形・構文）:", ""])
            for i, cluster in enumerate(result["clusters"], 1):
                counts = Counter(m["profile"] for m in cluster["members"])
                lines.append(f"- {i}: " + ", ".join(f"{label} × {count}" for label, count in counts.most_common(8)))
        elif result.get("clusters_skipped"):
            lines.append(f"- クラスタは標本{result['clusters_skipped']}件のため省略しました。")
    return "\n".join(lines) + "\n"


def write_output(path, text, protected=()):
    target = Path(path).resolve()
    if target.is_relative_to(ROOT / "manuscript") or target in {Path(p).resolve() for p in protected}:
        raise ValueError("本文・入力ファイルへ結果を上書きできません")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def current_input(path, root=ROOT):
    """Labels of the present manuscript and expectations stay; anything else may quote old prose."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    if data.get("schema") == EXPECT_SCHEMA:
        return True
    if data.get("schema") != SCHEMA or not isinstance(data.get("source"), str):
        return False
    try:
        _, name = relative_source(root / data["source"], root)
        return name.startswith("manuscript/") and bool(load_manifest(path, root))
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return False


def clean_workdir(root=ROOT, apply=False, venv=False):
    """List (or delete) work files that may carry prose other than the current manuscript."""
    work = root / WORKDIR
    if work.is_symlink():
        raise ValueError(f"{WORKDIR}がリンクです。手で確認してください")
    if not work.is_dir():
        return [], []
    keep, remove = [], []
    for directory, subdirs, files in os.walk(work):
        here = Path(directory)
        if here == work and "venv" in subdirs:
            subdirs.remove("venv")
            (remove if venv else keep).append(here / "venv")
        links = [d for d in subdirs if (here / d).is_symlink()]
        for name in sorted(files + links):
            path = here / name
            current = not path.is_symlink() and path.suffix == ".json" and current_input(path, root)
            (keep if current else remove).append(path)
    if apply:
        for path in remove:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
        for directory, _, _ in os.walk(work, topdown=False):
            here = Path(directory)
            if here != work and not any(here.iterdir()):
                here.rmdir()
    return keep, remove


def boolean(value):
    if value not in ("true", "false"):
        raise argparse.ArgumentTypeError("trueかfalseを指定してください")
    return value == "true"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("extract", help="本文から編集用の外部ラベルを作る")
    extract.add_argument("source")
    extract.add_argument("--narrator", required=True, help="地の文の声（孔明／歴史家など）")
    extract.add_argument("-o", "--output", required=True)
    extract.add_argument("--scene-at", type=int, action="append", default=[],
                         help="この行から新しい場面にする。繰り返し可")
    extract.add_argument("--speakers", action="append", default=[],
                         help="話者の推定に使う名前。'孔明=丞相|亮,李厳' の形。繰り返し可")
    label = commands.add_parser("label", help="ラベルJSONのvoice・include・scene・addresseeを行範囲で書き換える")
    label.add_argument("manifest")
    label.add_argument("--lines", help="'12,15-20' の形。省略は--accept-guessesのときだけ")
    label.add_argument("--kind", choices=("dialogue", "narration", "quotation", "all"))
    who = label.add_mutually_exclusive_group()
    who.add_argument("--voice")
    who.add_argument("--clear-voice", action="store_true")
    label.add_argument("--include", type=boolean)
    label.add_argument("--scene")
    to = label.add_mutually_exclusive_group()
    to.add_argument("--addressee")
    to.add_argument("--clear-addressee", action="store_true")
    label.add_argument("--accept-guesses", choices=("high", "low", "all"),
                       help="voiceがnullの単位に推定話者を入れる")
    report = commands.add_parser("report", help="本文XMLまたは外部ラベルから評価する")
    report.add_argument("manifests", nargs="+")
    report.add_argument("-o", "--output", help="Markdown出力先。省略時は標準出力")
    report.add_argument("--json", dest="json_output", help="数値・クラスタ・出典のJSON出力先")
    report.add_argument("--comma-chars", type=int, default=100, help="読点分布の区間字数")
    report.add_argument("--window-tokens", type=int, default=80)
    report.add_argument("--min-tokens", type=int, default=5)
    report.add_argument("--clusters", type=int, default=3)
    report.add_argument("--max-samples", type=int, default=20000)
    report.add_argument("--min-voice-tokens", type=int, default=150,
                        help="会話の形態素がこれ未満の声を少数の声にまとめる")
    report.add_argument("--min-group", type=int, default=10, help="発話単位の比較に使う声の最小発話数")
    report.add_argument("--candidate-tokens", type=int, default=8, help="見直し候補にする発話の最小形態素数")
    report.add_argument("--match-tokens", type=int, default=150)
    report.add_argument("--repeats", type=int, default=30, help="量を揃えた距離の抽出回数")
    report.add_argument("--permutations", type=int, default=20)
    report.add_argument("--seed", type=int, default=0)
    report.add_argument("--focus", help="比較の焦点にする会話の声。省略時は地の文の声")
    report.add_argument("--expect", help="口調資料から転記した期待値JSON")
    report.add_argument("--speakers", action="append", default=[], help="話者の別名。extractと同じ形")
    report.add_argument("--repeat-chars", type=int, default=10)
    report.add_argument("--ambiguous-turns", type=int, default=4)
    report.add_argument("--mask", action="append", default=[], help="呼称・名前などをマスク。繰り返し可")
    clean = commands.add_parser("clean", help=f"{WORKDIR}/から現在の本文と一致しない作業データを一覧・削除する")
    clean.add_argument("--apply", action="store_true", help="一覧だけでなく実際に削除する")
    clean.add_argument("--venv", action="store_true", help="仮想環境も削除する")
    args = parser.parse_args()
    try:
        if args.command == "extract":
            if not args.narrator.strip():
                raise ValueError("地の文の声を指定してください")
            if any(line < 1 for line in args.scene_at):
                raise ValueError("--scene-atは1以上の行番号にしてください")
            data = extract_source(args.source, args.narrator, scene_at=args.scene_at,
                                  speakers=parse_speakers(args.speakers))
            write_output(args.output, json.dumps(data, ensure_ascii=False, indent=2) + "\n", [args.source])
            units = data["units"]
            guessed = Counter(u["guess"]["confidence"] for u in units if u.get("guess"))
            print(f"{len(units)}単位を抽出しました（場面{len({u['scene'] for u in units})}、"
                  f"hint {sum(bool(u.get('hint')) for u in units)}、推定話者 high {guessed['high']}・low {guessed['low']}）。"
                  "voice・include・scene・addresseeを確認してください。")
        elif args.command == "label":
            if args.lines is None and not args.accept_guesses:
                raise ValueError("--linesを指定してください")
            load_manifest(args.manifest)
            path = Path(args.manifest)
            data = json.loads(path.read_text(encoding="utf-8"))
            names = {"voice": args.voice, "scene": args.scene, "addressee": args.addressee}
            if any(v is not None and not v.strip() for v in names.values()):
                raise ValueError("空の値は指定できません。nullにするときは--clear-voice等を使います")
            kind = args.kind or ("dialogue" if args.voice or args.clear_voice or args.addressee
                                 or args.clear_addressee or args.accept_guesses else "all")
            changed = apply_label(
                data, parse_lines(args.lines) if args.lines else None, kind,
                voice=None if args.clear_voice else (args.voice if args.voice is not None else UNSET),
                include=args.include, scene=args.scene,
                addressee=None if args.clear_addressee else (args.addressee if args.addressee is not None else UNSET),
                accept=args.accept_guesses)
            validate_manifest(deepcopy(data))
            write_output(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                         [ROOT / data["source"]])
            print(f"{changed}単位を更新しました。")
        elif args.command == "clean":
            keep, remove = clean_workdir(apply=args.apply, venv=args.venv)
            show = lambda path: path.relative_to(ROOT).as_posix() + ("/" if path.is_dir() else "")
            for title, paths in (("削除" if args.apply else "削除対象", remove), ("残す", keep)):
                print(f"{title} {len(paths)}件")
                for path in paths:
                    print(f"  {show(path)}")
            if remove and not args.apply:
                print("--applyを付けると削除します。")
        else:
            if min(args.comma_chars, args.window_tokens, args.min_tokens, args.max_samples, args.min_voice_tokens,
                   args.match_tokens, args.repeats, args.repeat_chars, args.ambiguous_turns,
                   args.min_group) < 1 or args.candidate_tokens < 0 or \
                    args.clusters < 0 or args.permutations < 0:
                raise ValueError("標本長・上限・回数は正の整数、クラスタ数・置換回数は0以上にしてください")
            if any(not mask.strip() for mask in args.mask):
                raise ValueError("空のマスクは指定できません")
            if args.output and args.json_output and Path(args.output).resolve() == Path(args.json_output).resolve():
                raise ValueError("MarkdownとJSONは別の出力先にしてください")
            manifests = [extract_source(p, "歴史家" if Path(p).name == "epilogue.xml" else "孔明")
                         if Path(p).suffix == ".xml" else load_manifest(p) for p in args.manifests]
            result = review(manifests, args.window_tokens,
                            args.min_tokens, args.mask, args.clusters, args.max_samples,
                            min_voice_tokens=args.min_voice_tokens, match_tokens=args.match_tokens,
                            repeats=args.repeats, permutations=args.permutations, seed=args.seed,
                            focus=args.focus, expect=load_expectations(args.expect) if args.expect else None,
                            speakers=parse_speakers(args.speakers), repeat_chars=args.repeat_chars,
                            ambiguous_turns=args.ambiguous_turns, min_group=args.min_group,
                            candidate_tokens=args.candidate_tokens, comma_chars=args.comma_chars)
            protected = args.manifests + [ROOT / s["source"] for s in result["sources"]]
            if args.expect:
                protected.append(args.expect)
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
