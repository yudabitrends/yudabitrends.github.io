#!/usr/bin/env python3

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse, unquote
from xml.etree import ElementTree as ET
import sys
import re


SITE_URL = "https://yuda-bi.com"
DOCS_DIR = Path(__file__).resolve().parents[1] / "docs"

CRITICAL_PAGES = {
    "index.html": {
        "lang": "en",
        "title": "Yuda Bi",
        "description": "Yuda Bi studies how indirect observations reveal hidden structure in signals, brain networks, physical systems and molecules, and how communication and privacy limit inference.",
    },
}

DISALLOWED_SNIPPETS = {
    "link.rel = 'canonical'": "仍存在运行时 canonical 注入脚本",
}

DISALLOWED_CSS_PATTERNS = {
    re.compile(r'@import\s*(?:url\()?["\']https://fonts\.googleapis\.com', re.IGNORECASE): "Google Fonts 依赖仍存在于生成站点中",
    re.compile(r'url\(["\']?https://fonts\.gstatic\.com', re.IGNORECASE): "Google Fonts preconnect 仍存在于生成站点中",
}

DISALLOWED_HTML_SNIPPETS = {
    "fonts.googleapis.com": "Google Fonts 依赖仍存在于生成站点中",
    "fonts.gstatic.com": "Google Fonts preconnect 仍存在于生成站点中",
}

SKIP_SCHEMES = {"", "mailto", "tel", "javascript", "data", "blob"}


@dataclass
class ParsedPage:
    title: str = ""
    html_lang: Optional[str] = None
    meta_name: Dict[str, str] = field(default_factory=dict)
    meta_property: Dict[str, str] = field(default_factory=dict)
    ids: List[str] = field(default_factory=list)
    canonicals: List[str] = field(default_factory=list)
    links: List[Tuple[str, str]] = field(default_factory=list)


class SiteHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.page = ParsedPage()
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = {key: value or "" for key, value in attrs}

        if attr_map.get("id"):
            self.page.ids.append(attr_map["id"])

        if tag == "html":
            self.page.html_lang = attr_map.get("lang") or attr_map.get("xml:lang")
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            name = attr_map.get("name")
            prop = attr_map.get("property")
            content = attr_map.get("content", "")
            if name:
                self.page.meta_name[name] = content
            if prop:
                self.page.meta_property[prop] = content
        elif tag == "link":
            href = attr_map.get("href")
            if href:
                self.page.links.append((tag, href))
            rel_values = {part.strip().lower() for part in attr_map.get("rel", "").split()}
            if "canonical" in rel_values and href:
                self.page.canonicals.append(href)
        elif tag in {"a", "img", "script", "source"}:
            attr_name = "href" if tag == "a" else "src"
            target = attr_map.get(attr_name)
            if target:
                self.page.links.append((tag, target))

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.page.title += data


def parse_page(page_path: Path) -> ParsedPage:
    parser = SiteHTMLParser()
    parser.feed(page_path.read_text(encoding="utf-8"))
    parser.close()
    parser.page.title = parser.page.title.strip()
    return parser.page


def iter_html_pages() -> List[Path]:
    return [
        path
        for path in DOCS_DIR.rglob("*.html")
        if not any(part.startswith("._") for part in path.parts)
    ]


def iter_text_assets() -> List[Path]:
    allowed_suffixes = {".css", ".html", ".js"}
    return [
        path
        for path in DOCS_DIR.rglob("*")
        if path.is_file()
        and path.suffix.lower() in allowed_suffixes
        and not any(part.startswith("._") for part in path.parts)
    ]


def normalize_site_url(url: str) -> Tuple[str, str]:
    parsed = urlparse(url)
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    return parsed.netloc, path


def expected_canonical(rel_path: str) -> str:
    if rel_path == "index.html":
        return f"{SITE_URL}/"
    if rel_path.endswith("index.html"):
        web_path = rel_path[: -len("index.html")]
        return f"{SITE_URL}/{web_path}".replace("//", "/", 1).replace("https:/", "https://")
    return f"{SITE_URL}/{rel_path}"


def resolve_docs_target(source_path: Path, raw_target: str) -> Optional[Path]:
    parsed = urlparse(raw_target)
    scheme = parsed.scheme.lower()

    if scheme and scheme not in {"http", "https"}:
        return None
    if scheme in {"http", "https"}:
        if normalize_site_url(raw_target)[0] != normalize_site_url(SITE_URL)[0]:
            return None
        target_path = unquote(parsed.path or "/")
        return resolve_site_path(target_path)

    path_text = unquote(parsed.path)
    if not path_text:
        return None
    if path_text.startswith("/"):
        return resolve_site_path(path_text)

    return resolve_candidate((source_path.parent / path_text).resolve())


def resolve_site_path(path_text: str) -> Optional[Path]:
    clean_path = path_text.lstrip("/")
    if not clean_path:
        return resolve_candidate(DOCS_DIR / "index.html")
    return resolve_candidate(DOCS_DIR / clean_path)


def resolve_candidate(candidate: Path) -> Optional[Path]:
    try:
        candidate.relative_to(DOCS_DIR.resolve())
    except ValueError:
        return None

    if candidate.is_dir():
        index_candidate = candidate / "index.html"
        if index_candidate.exists():
            return index_candidate
        return candidate
    if candidate.exists():
        return candidate

    if candidate.suffix == "":
        html_candidate = candidate.with_suffix(".html")
        if html_candidate.exists():
            return html_candidate
        index_candidate = candidate / "index.html"
        if index_candidate.exists():
            return index_candidate

    return None


def check_metadata(rel_path: str, expected: Dict[str, str], errors: List[str]) -> None:
    page_path = DOCS_DIR / rel_path
    if not page_path.exists():
        errors.append(f"{rel_path}: 关键页面缺失")
        return

    parsed = parse_page(page_path)
    description = parsed.meta_name.get("description", "")
    og_description = parsed.meta_property.get("og:description", "")
    twitter_description = parsed.meta_name.get("twitter:description", "")
    og_title = parsed.meta_property.get("og:title", "")
    twitter_title = parsed.meta_name.get("twitter:title", "")

    if parsed.html_lang != expected["lang"]:
        errors.append(f"{rel_path}: lang 应为 {expected['lang']}，实际为 {parsed.html_lang!r}")

    if parsed.title != expected["title"]:
        errors.append(f"{rel_path}: <title> 应为 {expected['title']!r}，实际为 {parsed.title!r}")

    if description != expected["description"]:
        errors.append(f"{rel_path}: meta description 未匹配预期文案")

    if og_title != expected["title"]:
        errors.append(f"{rel_path}: og:title 未与页面标题同步")

    if twitter_title != expected["title"]:
        errors.append(f"{rel_path}: twitter:title 未与页面标题同步")

    if og_description != description:
        errors.append(f"{rel_path}: og:description 未与页面 description 同步")

    if twitter_description != description:
        errors.append(f"{rel_path}: twitter:description 未与页面 description 同步")

    if not parsed.canonicals:
        errors.append(f"{rel_path}: 缺少静态 canonical link")
    else:
        actual_canonical = parsed.canonicals[0]
        if normalize_site_url(actual_canonical) != normalize_site_url(expected_canonical(rel_path)):
            errors.append(
                f"{rel_path}: canonical 不符合预期，实际为 {actual_canonical!r}"
            )

    for meta_key, label in (("og:image", "og:image"), ("twitter:image", "twitter:image")):
        image_target = parsed.meta_property.get(meta_key) if meta_key.startswith("og:") else parsed.meta_name.get(meta_key)
        if not image_target:
            errors.append(f"{rel_path}: 缺少 {label}")
            continue
        resolved = resolve_docs_target(page_path, image_target)
        if resolved is None or not resolved.exists():
            errors.append(f"{rel_path}: {label} 指向了不存在的站内资源 {image_target!r}")


def check_internal_links(errors: List[str]) -> None:
    pages = {path.resolve(): parse_page(path) for path in iter_html_pages()}
    for html_path, parsed in pages.items():
        rel_source = html_path.relative_to(DOCS_DIR)
        if len(parsed.ids) != len(set(parsed.ids)):
            errors.append(f"{rel_source}: duplicate HTML id")
        for tag, raw_target in parsed.links:
            url = urlparse(raw_target)
            if url.scheme and url.scheme.lower() not in {"http", "https"}:
                continue
            if url.netloc and url.netloc != urlparse(SITE_URL).netloc:
                continue
            resolved = resolve_docs_target(html_path, raw_target) if url.path else html_path
            if resolved is None or not resolved.exists():
                errors.append(f"{rel_source}: {tag} points to missing internal resource {raw_target!r}")
                continue
            fragment = unquote(url.fragment)
            target_page = pages.get(resolved.resolve())
            if fragment and target_page is not None and fragment not in target_page.ids:
                errors.append(f"{rel_source}: missing fragment {raw_target!r}")


class ResearchParser(HTMLParser):
    """Keep just the homepage elements needed to check the topic collections."""

    def __init__(self) -> None:
        super().__init__()
        self.topics: List[ET.Element] = []
        self.notes: List[str] = []
        self.stack: List[ET.Element] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attributes = {key: value or "" for key, value in attrs}
        if tag == "article":
            classes = attributes.get("class", "").split()
            if "paper" in classes:
                self.notes.append(attributes.get("id", ""))
            if "topic" in classes:
                self.stack = [ET.Element(tag, attributes)]
                self.topics.append(self.stack[0])
        elif self.stack and tag in {"figure", "img", "figcaption", "span", "ol", "li", "h4", "a"}:
            element = ET.SubElement(self.stack[-1], tag, attributes)
            if tag != "img":
                self.stack.append(element)

    def handle_endtag(self, tag: str) -> None:
        if self.stack and self.stack[-1].tag == tag:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        if self.stack:
            parent = self.stack[-1]
            if len(parent):
                parent[-1].tail = (parent[-1].tail or "") + data
            else:
                parent.text = (parent.text or "") + data


def single_text(elements: List[ET.Element]) -> str:
    """Require one element, allowing inline markup and wrapped text."""
    return " ".join("".join(elements[0].itertext()).split()) if len(elements) == 1 else ""


def check_research_topics(errors: List[str]) -> None:
    path = DOCS_DIR / "index.html"
    if not path.exists():
        return  # Already reported by check_metadata.
    parser = ResearchParser()
    parser.feed(path.read_text(encoding="utf-8"))
    parser.close()

    if len(parser.topics) != 6:
        errors.append(f"index.html: 应有 6 个研究主题，实际为 {len(parser.topics)}")
    images: Dict[bytes, str] = {}
    titles: Dict[str, str] = {}
    linked_notes = set()
    for topic in parser.topics:
        location = f"index.html#{topic.get('id', '')}"
        figures = topic.findall(".//figure")
        diagrams = topic.findall(".//figure//img")
        captions = topic.findall(".//figure/figcaption")
        if len(figures) != 1 or len(diagrams) != 1:
            errors.append(f"{location}: 主题必须有一张机制图")
        else:
            image = diagrams[0]
            if not image.get("alt", "").strip():
                errors.append(f"{location}: 机制图缺少 alt 文本")
            source = resolve_docs_target(path, image.get("src", ""))
            # Catch copies of the same artwork even if the filenames differ.
            content = source.read_bytes() if source and source.is_file() else b""
            if not content:
                errors.append(f"{location}: 机制图缺少有效的站内资源")
            elif content in images:
                errors.append(f"{location}: 与 {images[content]} 使用了同一张机制图")
            else:
                images[content] = location
        if not single_text(captions):
            errors.append(f"{location}: 机制图需要一段非空图注")

        counts = [s for s in topic.iter("span") if "paper-count" in s.get("class", "").split()]
        declared = re.match(r"(\d+)\b", single_text(counts))
        items = [
            li for ol in topic.iter("ol") if "studies" in ol.get("class", "").split()
            for li in ol.findall("li")
        ]
        if not items or not declared or int(declared[1]) != len(items):
            errors.append(f"{location}: 论文计数应与非空列表一致，实际有 {len(items)} 篇")
        for item in items:
            title = single_text(item.findall("h4"))
            if not title:
                errors.append(f"{location}: 每篇论文应有一个非空标题")
            elif title.casefold() in titles:
                errors.append(f"{location}: 与 {titles[title.casefold()]} 重复的论文标题 {title!r}")
            else:
                titles[title.casefold()] = location
            for anchor in item.iter("a"):
                href = anchor.get("href", "")
                if href.startswith("#"):
                    linked_notes.add(unquote(href[1:]))

    for note in parser.notes:
        if not note or note not in linked_notes:
            errors.append(f"index.html: 论文详解 #{note} 缺少来自主题论文列表的链接")


def check_disallowed_snippets(errors: List[str]) -> None:
    for asset_path in iter_text_assets():
        content = asset_path.read_text(encoding="utf-8")
        for needle, message in DISALLOWED_SNIPPETS.items():
            if needle in content:
                rel_source = asset_path.relative_to(DOCS_DIR)
                errors.append(f"{rel_source}: {message}")
        if asset_path.suffix.lower() == ".html":
            for needle, message in DISALLOWED_HTML_SNIPPETS.items():
                if needle in content:
                    rel_source = asset_path.relative_to(DOCS_DIR)
                    errors.append(f"{rel_source}: {message}")
        if asset_path.suffix.lower() == ".css":
            for pattern, message in DISALLOWED_CSS_PATTERNS.items():
                if pattern.search(content):
                    rel_source = asset_path.relative_to(DOCS_DIR)
                    errors.append(f"{rel_source}: {message}")


def main() -> int:
    if not DOCS_DIR.exists():
        print(f"docs 目录不存在: {DOCS_DIR}", file=sys.stderr)
        return 1

    errors: List[str] = []

    for rel_path, expected in CRITICAL_PAGES.items():
        check_metadata(rel_path, expected, errors)

    check_internal_links(errors)
    check_research_topics(errors)
    check_disallowed_snippets(errors)

    if errors:
        print("Site quality checks failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    print("Site quality checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
