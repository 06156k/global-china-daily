"""公开文章正文提取模块：仅针对直连开放网页提取完整公开正文，不绕过任何付费墙或反爬验证。"""

from __future__ import annotations

import html
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from typing import Any, Dict, List
from urllib.parse import urlparse

import requests

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

# 已知付费墙或跳转中转域名，直接跳过正文抓取，保留权威度排序并用摘要编译
SKIP_FULLTEXT_DOMAINS = (
    "news.google.com",
    "ft.com",
    "wsj.com",
    "bloomberg.com",
    "nytimes.com",
    "economist.com",
    "asia.nikkei.com",
    "scmp.com",
    "reuters.com",
)


class _ArticleParagraphParser(HTMLParser):
    """提取网页主体（优先 <article>/<main>）内的有效正文段落。"""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_article = 0
        self._in_p = False
        self._buf: List[str] = []
        self.article_paragraphs: List[str] = []
        self.all_paragraphs: List[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        t = tag.lower()
        if t in ("script", "style", "nav", "header", "footer", "aside", "noscript", "svg", "form"):
            self._skip_depth += 1
            return
        if t in ("article", "main"):
            self._in_article += 1
        elif t == "p" and self._skip_depth == 0:
            self._in_p = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "nav", "header", "footer", "aside", "noscript", "svg", "form"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if t in ("article", "main"):
            self._in_article = max(0, self._in_article - 1)
        elif t == "p" and self._in_p:
            self._in_p = False
            text = re.sub(r"\s+", " ", html.unescape("".join(self._buf))).strip()
            if len(text) >= 40 and not _looks_like_boilerplate(text):
                self.all_paragraphs.append(text)
                if self._in_article > 0:
                    self.article_paragraphs.append(text)
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_p and self._skip_depth == 0:
            self._buf.append(data)


def _looks_like_boilerplate(text: str) -> bool:
    low = text.lower()
    boilerplate_markers = (
        "subscribe to",
        "sign up for",
        "already a subscriber",
        "cookie policy",
        "privacy policy",
        "all rights reserved",
        "advertisement",
        "follow us on",
        "download the app",
    )
    return any(m in low for m in boilerplate_markers)


def _can_fetch_fulltext(url: str) -> bool:
    if not url or not url.startswith("http"):
        return False
    host = (urlparse(url).hostname or "").lower()
    return not any(host == d or host.endswith(f".{d}") for d in SKIP_FULLTEXT_DOMAINS)


def fetch_public_article_text(url: str, timeout: float = 10.0, max_chars: int = 5500) -> str:
    """尝试获取公开可访问页面的完整正文；若遇到付费墙/拦截/正文过短则返回空字符串。"""
    if not _can_fetch_fulltext(url):
        return ""
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            timeout=timeout,
        )
        if resp.status_code != 200 or "text/html" not in resp.headers.get("Content-Type", ""):
            return ""
        parser = _ArticleParagraphParser()
        parser.feed(resp.text)
        paras = parser.article_paragraphs if len(parser.article_paragraphs) >= 3 else parser.all_paragraphs
        if len(paras) < 3:
            return ""

        joined: List[str] = []
        total = 0
        for p in paras:
            if total + len(p) > max_chars:
                break
            joined.append(p)
            total += len(p) + 2
        text = "\n\n".join(joined)
        return text if len(text) >= 400 else ""
    except Exception:
        return ""


def enrich_items_with_fulltext(
    items: List[Dict[str, Any]],
    max_articles: int = 6,
    timeout: float = 10.0,
) -> List[Dict[str, Any]]:
    """在不改变权威度排序的前提下，为其中支持公开直连的条目并发抓取完整正文。"""
    enriched = [dict(it) for it in items]
    candidate_indices = [i for i, it in enumerate(enriched) if _can_fetch_fulltext(it.get("url", ""))][:max_articles]
    if not candidate_indices:
        return enriched

    with ThreadPoolExecutor(max_workers=5) as pool:
        future_map = {
            pool.submit(fetch_public_article_text, enriched[idx]["url"], timeout): idx
            for idx in candidate_indices
        }
        for future in as_completed(future_map):
            idx = future_map[future]
            body = future.result()
            if body:
                enriched[idx]["raw_full_text"] = body
    return enriched
