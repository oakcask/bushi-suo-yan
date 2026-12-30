"""Validate manuscript XML and optionally build a self-contained HTML preview."""
import argparse
from copy import deepcopy
from datetime import date
from html import escape
import json
from pathlib import Path
import re
from shutil import copyfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_URL = "https://github.com/oakcask/buzhi-suo-yan"
PREVIEW_URL = "https://oakcask.github.io/bushi-suo-yan/"
SENTENCE_END = "。！？!?"
OPEN = '<article lang="ja">'
BIBLIOGRAPHY = 'bibliography'
BACK_MATTER = {
    'afterword': 'あとがき',
    BIBLIOGRAPHY: '参考文献',
    'ai-use': '生成的人工知能の利用について',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def plain(node):
    """Keep ruby bases and emphasis, omit readings and note markers."""
    text = node.text or ""
    for child in node:
        if child.tag in ("ruby", "em"):
            text += child.text or ""
        elif child.tag == "br":
            text += " "
        text += child.tail or ""
    return text


def check_inline(node, refs):
    for child in node:
        tag = child.tag
        if tag == "span" and node.tag == "p":
            require(child.attrib == {"class": "footnote"}, '段落内の脚注は <span class="footnote">注の内容</span> の形')
            check_inline(child, refs)
            continue
        if tag == "a" and node.tag == "p":
            href = child.get("href", "")
            require(len(child.attrib) == 1 and re.fullmatch(r"#fn[1-9][0-9]*", href)
                    and not len(child) and (child.text or "").strip(), "脚注参照は <a href=\"#fn1\">注1</a> の形")
            refs.add(href[1:])
            continue
        require(not child.attrib, f"{tag} に属性は指定できません")
        if tag == "ruby":
            require((child.text or "").strip() and len(child) == 1 and child[0].tag == "rt"
                    and not child[0].attrib and not len(child[0]) and (child[0].text or "").strip()
                    and not child[0].tail, "ruby は親文字と読み一つを指定してください")
        elif tag == "em":
            require(not len(child) and (child.text or "").strip(), "em は文字だけを囲みます")
        else:
            require(tag == "br" and not len(child) and not child.text, f"使用できない要素または内容 <{tag}>")
    text = plain(node)
    require(text and text == text.strip(), "空段落、段落前後の空白・改行は禁止です")
    require(not re.fullmatch(r"[＊*\s]+", text), "場面転換には hr を使います")


def append_contents(node, span):
    """Unwrap a span while retaining mixed text, inline markup and tail."""
    def append_text(value):
        if len(node):
            node[-1].tail = (node[-1].tail or "") + (value or "")
        else:
            node.text = (node.text or "") + (value or "")

    append_text(span.text)
    node.extend(span)
    append_text(span.tail)


def canonical_addressee(value):
    """Represent simultaneous listeners as one unordered set."""
    if value is None:
        return None
    names = {name.strip() for name in value.split(",")}
    require("" not in names, "addressee に空の名前は指定できません")
    return ",".join(sorted(names))


def unwrap_addressees(span):
    ranges = []
    children = list(span)
    span[:] = []
    for child in children:
        if child.tag != "span" or "data-addressee" not in child.attrib:
            span.append(child)
            continue
        name = child.get("data-addressee")
        text = plain(child)
        require(len(child.attrib) == 1 and name and not re.search(r"\s", name)
                and text.strip(), "相手の指定には名前と発話の文が必要です")
        start = len(plain(span))
        ranges.append((start, start + len(text), canonical_addressee(name)))
        append_contents(span, child)
    return ranges


def unwrap_labels(node, number, labels):
    """Flatten editorial spans before ordinary inline validation and rendering."""
    children = list(node)
    node[:] = []
    for span in children:
        if span.tag == "span" and ("data-source" in span.attrib or "data-form" in span.attrib):
            require(span.attrib.keys() == {"data-source", "data-form"}
                    and span.get("data-source").strip() and span.get("data-form") in {"漢文", "書き下し"},
                    "引用には data-source に出典、data-form に漢文または書き下しを指定してください")
            require(plain(span).strip(), "引用ラベルには本文が必要です")
            append_contents(node, span)
            continue
        if span.tag != "span" or "data-speaker" not in span.attrib:
            node.append(span)
            continue
        unquoted = span.get("class") == "unquoted"
        require("class" not in span.attrib or unquoted, '話者ラベルの class は unquoted のみです')
        require(span.attrib.keys() <= {"data-speaker", "data-addressee", "class"}
                and all(v and not re.search(r"\s", v) for v in span.attrib.values()),
                "話者・相手には空白のない名前を指定してください")
        if "data-addressee" in span.attrib:
            span.set("data-addressee", canonical_addressee(span.get("data-addressee")))
        ranges = unwrap_addressees(span)
        speech = plain(span)
        if unquoted:
            require(speech.strip() and speech == speech.strip() and not re.search("[「」『』]", speech),
                    "地の文中の発話は鉤括弧を含めず、発話部分だけを囲んでください")
        else:
            require(speech.startswith("「") and speech.endswith("」") and speech[1:-1].strip(),
                    "話者は鉤括弧を含む一発話に指定してください")
        prefix = plain(node)
        stack = []
        margin = 0 if unquoted else 1
        boundaries = {margin, len(speech) - margin}
        combined = prefix + speech
        for i, char in enumerate(combined):
            if i == len(prefix):
                require(not stack, "話者は外側の鉤括弧に指定してください")
            if char in "「『":
                stack.append("」" if char == "「" else "』")
            elif char in "」』":
                require(stack and stack.pop() == char, "鉤括弧の対応が不正です")
            if i >= len(prefix) and len(stack) == margin and char in SENTENCE_END:
                boundaries.add(i - len(prefix) + 1)
            if not unquoted and i >= len(prefix) and i < len(combined) - 1:
                require(stack, "話者の指定は一発話ずつ囲んでください")
        require(not stack, "発話の鉤括弧が閉じていません")
        require(all(a in boundaries and b in boundaries for a, b, _ in ranges),
                "発話内の相手は文単位で指定してください")
        if labels is not None:
            labels[number, len(prefix)] = dict(span.attrib, ranges=ranges, length=len(speech))

        append_contents(node, span)


def parse(text, title=None, *, labels=None):
    lines = text.removesuffix("\n").split("\n")
    require(len(lines) >= 4 and lines[0] == OPEN and lines[-1] == "</article>",
            f'{OPEN} と </article> で章を囲んでください')
    blocks = []
    refs, notes = set(), set()
    previous = None
    for number, line in enumerate(lines[1:-1], 2):
        try:
            require(line.startswith("  <") and line.endswith(">") and "<?" not in line
                    and "<!" not in line and not re.search(r"\sxmlns[:=\s]", line),
                    "各要素は半角空白2字で下げて一行に書きます。コメント・宣言は使えません")
            node = ET.fromstring(line)
            tag = node.tag
            require(not any(c in s for s in node.itertext() for c in "\r\n\t"),
                    "段落内の改行には br を使います")
            if tag == "hr":
                require(node.attrib in ({}, {"class": "space"}), "hr の属性は class=space のみです")
            elif tag != "aside":
                require(not node.attrib, f"{tag} に属性は指定できません")
            if number == 2:
                require(tag == "h1" and not len(node) and (node.text or "").strip(), "先頭に h1 が必要です")
                require(title is None or node.text == title, f"章題は「{title}」です")
            elif tag == "p" and not notes:
                unwrap_labels(node, number, labels)
                check_inline(node, refs)
            elif tag == "hr" and previous == "p":
                require(not len(node) and not node.text, "hr は空要素です")
            elif tag == "aside" and previous in ("p", "aside"):
                key = node.get("id", "")
                require(len(node.attrib) == 1 and re.fullmatch(r"fn[1-9][0-9]*", key)
                        and key not in notes, "脚注の id が不正または重複しています")
                notes.add(key)
                check_inline(node, refs)
            else:
                raise ValueError(f"<{tag}> はここに置けません。本文は p、段落間は hr、末尾に aside")
            blocks.append(node)
            previous = tag
        except (ValueError, ET.ParseError) as exc:
            raise ValueError(f"{number}行目 {exc}") from None
    require(previous in ("p", "aside"), "章末に段落が必要です")
    require(refs == notes, f"参照と脚注が対応しません {sorted(refs ^ notes)}")
    require(not refs or not any(block.find("span") is not None for block in blocks),
            "自動採番の脚注と a・aside による手動の脚注は章内で併用できません")
    return blocks


def review_text(path, text, *, labels=None):
    if path.suffix != ".xml":
        return text
    rows = [""]
    for node in parse(text, labels=labels):
        rows.append(plain(node) if node.tag == "p" else "＊" if node.tag == "hr" else "")
    return "\n".join(rows + ["", ""])


def parse_bibliography(text, title):
    """Keep headings and external links out of the chapter grammar."""
    require('<!' not in text and '<?' not in text, '宣言・コメントは使えません')
    try:
        article = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(str(exc)) from None

    def check_text(node, tag):
        require(node.tag == tag and not node.attrib and not len(node) and (node.text or '').strip(),
                f'{tag} に文字だけを指定してください')

    def check_container(node):
        require(not (node.text or '').strip() and all(not (n.tail or '').strip() for n in node),
                f'{node.tag} 直下に文字は置けません')

    require(article.tag == 'article' and article.attrib == {'lang': 'ja'}
            and len(article) >= 4 and len(article) % 2 == 0, '参考文献は h1、p の後に h2 と ul を並べます')
    check_container(article)
    check_text(article[0], 'h1')
    require(article[0].text == title, f'表題は「{title}」です')
    check_text(article[1], 'p')
    urls = set()
    for heading, items in zip(article[2::2], article[3::2]):
        check_text(heading, 'h2')
        require(items.tag == 'ul' and not items.attrib and len(items), f'{heading.text} に文献一覧が必要です')
        check_container(items)
        for item in items:
            require(item.tag == 'li' and not item.attrib and len(item) == 2,
                    '文献ごとに li に書誌、リンクと確認日を指定してください')
            link, accessed = item
            url = link.get('href', '')
            require(link.tag == 'a' and len(link.attrib) == 1 and not len(link)
                    and (link.text or '').strip() and re.fullmatch(r'https?://[^/\s?#]+\S*', url),
                    f'{heading.text} の文献リンクを確認してください')
            require(url not in urls, f'文献リンクが重複しています {url}')
            urls.add(url)
            check_text(accessed, 'time')
            try:
                day = date.fromisoformat(accessed.text)
            except ValueError:
                raise ValueError(f"確認日が不正です {url}") from None
            require(day.isoformat() == accessed.text and not (accessed.tail or "").strip(),
                    "末尾に確認日を YYYY-MM-DD で指定してください")
    return list(article)


def check_bibliography(root, pages):
    """Compare the edited snapshot with the registry only on request."""
    require(BIBLIOGRAPHY in pages, "巻末の参考文献がありません")
    actual = {item[0].get("href"): item[1].text
              for block in pages[BIBLIOGRAPHY] for item in block.findall("li")}
    cache = root / ".bibliography-cache"
    registry = json.loads((cache / "registry.json").read_text(encoding="utf-8"))
    expected = {}
    for path in set(registry["records"].values()):
        record = json.loads((cache / path / "metadata.json").read_text(encoding="utf-8"))
        expected[record["url"]] = record["accessed_at"]
    errors = []
    for url in sorted(expected.keys() | actual.keys()):
        if url not in actual:
            errors.append(f"巻末に未掲載: {url}")
        elif url not in expected:
            errors.append(f"登録簿にない文献: {url}")
        elif actual[url] != expected[url]:
            errors.append(f"確認日が異なります: {url}（登録簿: {expected[url]}）")
    require(not errors, "\n".join(errors))
    return len(actual)


def validate(root):
    folder = root / "manuscript"
    ideas = (root / "docs/ideas/README.md").read_text(encoding="utf-8")
    catalog = {}
    part = None
    for line in ideas.splitlines():
        if line.startswith("## "):
            part = line
        match = re.match(r"- \[(.+?)\]\((chapter-\d\d|epilogue)\.md\)", line)
        if match:
            require(part, "章別構想の部見出しがありません")
            catalog[match[2] + ".xml"] = (part, match[1])
    require(catalog, "章別構想の索引が読めません")
    for stem, title in BACK_MATTER.items():
        catalog[f"{stem}.xml"] = ("## 巻末", title)
    for path in folder.iterdir():
        if path.name.startswith(("chapter-", "epilogue.")) or path.suffix == ".xml":
            require(path.name in catalog, f"本文ファイル名を確認してください {path.name}")
    index = []
    pages = {}
    for name, (part, title) in catalog.items():
        path = folder / name
        if not path.exists():
            continue
        if part not in index:
            index.append(part)
        index.append(f"- [{title}]({name})")
        try:
            parser = parse_bibliography if path.stem == BIBLIOGRAPHY else parse
            pages[path.stem] = parser(path.read_text(encoding="utf-8"), title)
        except ValueError as exc:
            raise ValueError(f"{name} {exc}") from None
    actual = (folder / "README.md").read_text(encoding="utf-8").splitlines()
    require(index == [s for s in actual if s.startswith(("## ", "- ["))],
            "manuscript/README.md の部・章題・巻末・リンク・順序を確認してください")
    return pages


def preview_blocks(blocks, footer=None):
    """Move inline notes to the chapter end without changing the source blocks."""
    notes = []
    backlinks = {}
    for block in deepcopy(blocks):
        if block.tag == "aside":
            notes.append(block)
            continue
        if block.tag == "p":
            for i, child in enumerate(block):
                if child.tag == "span":
                    number = len(notes) + 1
                    key = f"fn{number}"
                    label = f"注{number}"
                    ref = ET.Element("a", href=f"#{key}")
                    ref.text, ref.tail = label, child.tail
                    block[i] = ref
                    child.tag, child.attrib, child.tail = "aside", {"id": key}, None
                    child.text = f"{label}　{child.text or ''}"
                    notes.append(child)
                elif child.tag == "a":
                    ref = child
                    key = ref.get("href")[1:]
                else:
                    continue
                ids = backlinks.setdefault(key, [])
                ids.append(f"ref-{key}-{len(ids) + 1}")
                ref.set("id", ids[-1])
        yield block
    if footer is not None:
        yield footer
    for note in notes:
        ids = backlinks[note.get("id")]
        for i, ref_id in enumerate(ids, 1):
            link = ET.SubElement(note, "a", href=f"#{ref_id}")
            link.text = "本文へ" if len(ids) == 1 else f"本文へ（{i}）"
        yield note


def bibliography_html(blocks):
    links = []
    body = []
    for node in deepcopy(blocks):
        if node.tag == 'h2':
            key = f'group-{len(links) + 1}'
            node.set('id', key)
            links.append(f'<a href="#{key}">{escape(node.text)}</a>')
        body.append(ET.tostring(node, encoding='unicode', method='html'))
    body.insert(2, '<nav id="groups" aria-label="文献の分類">' + ''.join(links) + '</nav>')
    return ('<body class="bibliography"><nav><a href="index.html">目次</a>'
            '<a href="#groups">分類へ</a></nav><main>' + ''.join(body) + '</main></body></html>')


def preview_head(title, filename=""):
    title = escape(title)
    og_title = f"{title}｜不知所言" if filename else title
    og_type = "article" if filename else "website"
    return ('<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{title}</title>'
            f'<meta property="og:title" content="{og_title}">'
            f'<meta property="og:type" content="{og_type}">'
            f'<meta property="og:url" content="{PREVIEW_URL}{filename}">'
            '<meta property="og:site_name" content="不知所言">'
            '<meta property="og:description" content="正史三国志を題材にした歴史小説『不知所言』。">'
            '<meta property="og:locale" content="ja_JP">'
            '<link rel="stylesheet" href="preview.css"></head>')


def preview(pages, folder):
    folder.mkdir(exist_ok=True)
    for asset in ("preview.css", "preview.js"):
        source = folder.parent / "manuscript" / asset
        require(source.is_file(), f"{asset} がありません")
        copyfile(source, folder / asset)
    links = []
    next_page = dict(zip(pages, list(pages)[1:]))
    for stem, blocks in pages.items():
        title = blocks[0].text
        head = preview_head(title, f"{stem}.html")
        links.append(f'<li><a href="{stem}.html">{escape(title)}</a></li>')
        if stem == BIBLIOGRAPHY:
            page = head + bibliography_html(blocks)
            (folder / f"{stem}.html").write_text(page, encoding="utf-8")
            continue
        footer = None
        if stem in next_page:
            target = next_page[stem]
            footer = ET.Element("footer")
            link = ET.SubElement(footer, "a", href=f"{target}.html", rel="next")
            label = "巻末" if target in BACK_MATTER else "次章"
            link.text = f"{label}　{pages[target][0].text}"
        body = []
        for node in preview_blocks(blocks, footer):
            html = ET.tostring(node, encoding="unicode", method="html")
            if node.tag == "p" and plain(node).startswith(("「", "『")):
                html = html.replace("<p>", '<p class="flush">', 1)
            body.append(html)
        nav = ('<nav><a href="index.html">目次</a>'
               '<span id="pager" hidden><button id="next" aria-label="次のページ">次へ</button>'
               '<output aria-live="polite"></output><button id="prev" aria-label="前のページ">前へ</button></span>'
               '<button id="mode" type="button" aria-controls="chapter">横書きにする</button></nav>')
        page = (f'{head}<body class="reader">{nav}'
                '<article id="chapter" tabindex="0" class="vertical">\n'
                + "\n".join(body) + '</article><script src="preview.js"></script></body></html>')
        (folder / f"{stem}.html").write_text(page, encoding="utf-8")
    page = (preview_head("不知所言") + f'<body><h1><a href="{REPOSITORY_URL}">不知所言</a></h1><ul>'
            + "".join(links) + "</ul></body></html>")
    (folder / "index.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="検証後に閲覧用HTMLを生成")
    parser.add_argument("--check-bibliography", action="store_true", help="巻末のURL・確認日を書誌キャッシュと照合")
    args = parser.parse_args()
    try:
        pages = validate(ROOT)
        count = len(pages.keys() - BACK_MATTER.keys())
        titles = ''.join(f'「{title}」' for stem, title in BACK_MATTER.items() if stem in pages)
        extra = f"、巻末{titles}" if titles else ""
        print(f"本文XML {count}章{extra} 検証済み")
        if args.check_bibliography:
            print(f"参考文献 {check_bibliography(ROOT, pages)}件 照合済み")
        if args.preview:
            preview(pages, ROOT / ".preview")
            print(".preview/index.html")
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
