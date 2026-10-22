#!/usr/bin/env python3
"""Check local inline Markdown links in this repository, or a supplied root.

External links and fenced code examples are skipped. Reference-style links
and HTML anchors are outside this check's scope.
"""

import argparse
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urlsplit


def prose(text):
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if marker:
            value = marker[1]
            if fence is None:
                fence = value
            elif value[0] == fence[0] and len(value) >= len(fence):
                fence = None
            continue
        if fence is None:
            yield number, line


def headings(text):
    result = set()
    for _, line in prose(text):
        match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if not match:
            continue
        title = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", match[1])
        title = re.sub(r"<[^>]+>", "", title).replace("`", "").replace("*", "")
        base = "".join(
            char for char in title.lower()
            if char in "-_" or not unicodedata.category(char).startswith(("P", "S"))
        ).replace(" ", "-")
        anchor = base
        suffix = 0
        while anchor in result:
            suffix += 1
            anchor = f"{base}-{suffix}"
        result.add(anchor)
    return result


def links(line):
    for match in re.finditer(r"\]\(", line):
        start = match.end()
        depth = 1
        for index in range(start, len(line)):
            char = line[index]
            if index > start and line[index - 1] == "\\":
                continue
            depth += (char == "(") - (char == ")")
            if depth == 0:
                value = line[start:index].strip()
                if value.startswith("<"):
                    yield value[1:value.index(">")]
                else:
                    yield value.split(maxsplit=1)[0] if value else ""
                break


def check(root):
    root = root.resolve()
    documents = sorted(
        path for path in root.rglob("*.md")
        if not any(part in {".git", ".bibliography-cache"} for part in path.relative_to(root).parts)
    )
    anchors = {}
    errors = []
    checked = 0
    for source in documents:
        for number, line in prose(source.read_text(encoding="utf-8")):
            for value in links(line):
                url = urlsplit(value)
                if url.scheme or url.netloc:
                    continue
                checked += 1
                target = (source.parent / unquote(url.path)).resolve() if url.path else source
                problem = None
                if url.path.startswith("/") or not target.is_relative_to(root):
                    problem = "リポジトリ内の相対パスを使ってください"
                elif not target.exists():
                    problem = "参照先がありません"
                elif url.fragment and target.suffix == ".md":
                    if target not in anchors:
                        anchors[target] = headings(target.read_text(encoding="utf-8"))
                    if unquote(url.fragment) not in anchors[target]:
                        problem = "見出しがありません"
                if problem:
                    errors.append(f"{source.relative_to(root)}:{number}: {value}: {problem}")
    return len(documents), checked, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    if not args.root.is_dir():
        parser.error("検査対象のディレクトリがありません")
    count, checked, errors = check(args.root)
    for error in errors:
        print(error)
    print(f"Markdown {count}件、相対リンク {checked}件、エラー {len(errors)}件")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
