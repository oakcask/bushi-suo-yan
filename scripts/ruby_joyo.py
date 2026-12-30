"""単語帳の読みを常用漢字表の本表・付表と照合する。"""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
JOYO = frozenset("".join((HERE / "joyo-kanji.txt").read_text(encoding="utf-8").split()))
VARIANTS = str.maketrans("剥叱填頬", "剝𠮟塡頰")
JOYO_VARIANTS = frozenset(map(chr, VARIANTS))


def load_readings():
    table = {}
    appendix = set()
    lines = (HERE / "joyo-readings.tsv").read_text(encoding="utf-8").splitlines()
    for line in lines[1:]:
        word, readings = line.split("\t")
        if len(word) == 1:
            table[word] = readings.split()
        else:
            appendix.update((word, reading) for reading in readings.split())
    if table.keys() != JOYO:
        raise ValueError("常用漢字の字種と音訓表が一致しません")
    return table, appendix


TABLE, APPENDIX = load_readings()
COMPOUNDS = defaultdict(list)
for word, reading in APPENDIX:
    COMPOUNDS[word[0]].append((word, reading))

# 本表の例・備考、付表の送り仮名を除いた部分、音便など。
ACCEPTED = APPENDIX | {
    ("合点", "がてん"), ("全", "まっと"), ("手伝", "てつだ"),
    ("立退", "たちの"), ("真赤", "まっか"), ("来", "こ"), ("来", "き"),
    ("我", "わが"), ("文字", "もじ"), ("指図", "さしず"), ("勝手", "かって"),
    ("小雨", "こさめ"), ("融通", "ゆうずう"), ("真中", "まんなか"),
    ("真先", "まっさき"), ("有難", "ありがと"), ("素裸", "すっぱだか"),
}
# 先頭の仮名がたまたま本表の訓と重なるもの。例えば「御」の「おん」に
# 送り仮名はなく、「除く」の「のぞ」を「の」まで縮めることもできない。
MIN_KUN = {"御": 2, "除": 2, "賜": 3, "陥": 2}
HIRAGANA = str.maketrans({c: c - 96 for c in range(ord("ァ"), ord("ヶ") + 1)})
VOICED = str.maketrans("かきくけこさしすせそたちつてとはひふへほ", "がぎぐげござじずぜぞだぢづでどばびぶべぼ")
HALF_VOICED = str.maketrans("はひふへほ", "ぱぴぷぺぽ")


@lru_cache(maxsize=None)
def forms(char, initial):
    """表内と解釈できる場合を広めに残し、送り仮名・連濁・促音の誤検出を抑える。"""
    result = set()
    for reading in TABLE[char]:
        kana = reading.translate(HIRAGANA)
        result.add(kana)
        if kana == reading:
            # 「読ん」「読み」の親文字は「よ」。複合語には連用形もある。
            result.update(kana[:i] for i in range(MIN_KUN.get(char, 1), len(kana)))
            if kana[-1] in "うくぐすつぬぶむる":
                result.add(kana[:-1] + "いきぎしちにびみり"["うくぐすつぬぶむる".index(kana[-1])])
        elif kana.endswith(("く", "き", "つ", "ち")):
            result.add(kana[:-1] + "っ")
    if not initial:
        for kana in tuple(result):
            for trans in (VOICED, HALF_VOICED):
                result.add(kana[0].translate(trans) + kana[1:])
    return result


@lru_cache(maxsize=None)
def outside(base, reading, initial=True):
    """表外字は別扱い。複合語は区切り方が一つでも表内なら候補から外す。"""
    base = base.translate(VARIANTS)
    if not reading or not base or base[0] == "々" or any(c not in JOYO and c != "々" for c in base):
        return False
    reading = reading.translate(HIRAGANA)
    if (base, reading) in ACCEPTED:
        return False
    # 送り仮名のある訓の断片を連結すると表内のように見える熟字。
    if (base, reading) in {("寄越", "よこ"), ("口説", "くど")}:
        return True
    # 付表の語は熟語の一部にもなる（例「魚河岸」の「河岸」）。
    positions = [set() for _ in range(len(base) + 1)]
    positions[0].add(0)
    current = base[0]
    for i, char in enumerate(base):
        if char != "々":
            current = char
        candidates = forms(current, initial and i == 0)
        for start in positions[i]:
            positions[i + 1].update(start + len(r) for r in candidates if reading.startswith(r, start))
            for word, rt in COMPOUNDS.get(char, ()):
                if not base.startswith(word, i):
                    continue
                if reading.startswith(rt, start) or (i and reading.startswith(rt[0].translate(VOICED) + rt[1:], start)):
                    positions[i + len(word)].add(start + len(rt))
    return len(reading) not in positions[-1]
