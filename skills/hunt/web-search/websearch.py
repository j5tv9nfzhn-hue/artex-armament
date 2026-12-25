#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ARTEX 联网搜索与网页抓取（stdlib only，无第三方依赖）。

子命令
  search    多引擎免费检索（Bing / 360 / DuckDuckGo / Brave / Mojeek / Startpage /
            Ecosia / Yahoo / Baidu / Sogou / Qwant / Marginalia / Wikipedia /
            GitHub / SearXNG），并发请求、按 URL 去重合并
  fetch     抓取单个 URL：HTML → 标题 / 描述 / 正文 / 链接；二进制只回状态码 /
            长度 / 类型 / 前 16 字节 hex（不把二进制读进上下文）
  links     列页面链接
  wayback   Wayback Machine CDX 历史快照
  crt       crt.sh 证书透明子域枚举
  urlscan   urlscan.io 搜索
  nvd       NVD CVE 查询（cveId 或 keywordSearch）
  cve       单个 CVE 聚合（CVE.org + EPSS + CISA KEV + NVD）
  kev       CISA KEV 已知在野利用查询

示例
  python -X utf8 websearch.py search --query "example" --json --out out\\search.json
  python -X utf8 websearch.py fetch --url "https://example.com" --max-chars 8000
  python -X utf8 websearch.py cve --cve CVE-2021-44228 --json

约定
  - 只读网络请求，不写临时文件；--out 才会落盘（UTF-8 JSON）。
  - 所有引擎/接口都是免费匿名入口，失败时返回错误信息并继续尝试其他源。
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import gzip
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from html.parser import HTMLParser

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
TEXT_HINTS = ("text/", "application/json", "application/javascript", "application/xml",
              "application/xhtml", "image/svg", "application/ld+json")
MAX_BYTES = 5_000_000


# --------------------------------------------------------------------------- #
# HTTP / 文本基础
# --------------------------------------------------------------------------- #

def http_get(url: str, timeout: float = 15, headers: dict | None = None,
             data: bytes | None = None, max_bytes: int = MAX_BYTES):
    """返回 (status, headers_lower, body_bytes)；HTTP 错误也返回状态码与响应体。"""
    h = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
    }
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
        status = resp.status
        hdrs = {k.lower(): v for k, v in resp.headers.items()}
        body = resp.read(max_bytes)
    except urllib.error.HTTPError as e:
        status = e.code
        hdrs = {k.lower(): v for k, v in (e.headers or {}).items()}
        try:
            body = e.read(max_bytes)
        except Exception:
            body = b""
    enc = hdrs.get("content-encoding", "").lower()
    if "gzip" in enc:
        try:
            body = gzip.decompress(body)
        except Exception:
            pass
    elif "deflate" in enc:
        try:
            body = zlib.decompress(body)
        except Exception:
            try:
                body = zlib.decompress(body, -zlib.MAX_WBITS)
            except Exception:
                pass
    return status, hdrs, body


def decode_body(body: bytes, content_type: str = "") -> str:
    charset = ""
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    if m:
        charset = m.group(1)
    if not charset:
        head = body[:4096].decode("ascii", "ignore")
        m = re.search(r'<meta[^>]+charset=["\']?([\w-]+)', head, re.I)
        if m:
            charset = m.group(1)
    if charset:
        cs = charset.lower()
        if cs in ("gb2312", "gbk", "gb18030"):
            cs = "gb18030"
        try:
            return body.decode(cs, "replace")
        except LookupError:
            pass
    for cs in ("utf-8", "gb18030"):
        try:
            return body.decode(cs)
        except UnicodeDecodeError:
            continue
    return body.decode("utf-8", "replace")


def is_binary(content_type: str, body: bytes) -> bool:
    ct = (content_type or "").lower()
    if ct:
        if any(ct.startswith(t) or t in ct for t in TEXT_HINTS):
            return False
        if ct.startswith(("image/", "audio/", "video/", "font/", "application/octet-stream",
                          "application/pdf", "application/zip", "application/gzip",
                          "application/x-", "application/wasm")):
            return True
    return b"\x00" in body[:512]


def clean_text(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "head"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
             "section", "article", "header", "footer", "table", "ul", "ol",
             "pre", "blockquote", "hr", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(raw: str) -> str:
    p = _TextExtractor()
    try:
        p.feed(raw)
        p.close()
    except Exception:
        pass
    text = "".join(p.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def extract_title(raw: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
    return clean_text(m.group(1)) if m else ""


def extract_meta_description(raw: str) -> str:
    for pat in (
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)["\']',
        r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+name=["\']description["\']',
        r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']*)["\']',
    ):
        m = re.search(pat, raw, re.S | re.I)
        if m:
            return clean_text(m.group(1))
    return ""


def attr(attrs: str, name: str) -> str:
    m = re.search(r'(?:^|\s)' + re.escape(name) + r'\s*=\s*"([^"]*)"', attrs or "")
    if m:
        return m.group(1)
    m = re.search(r"(?:^|\s)" + re.escape(name) + r"\s*=\s*'([^']*)'", attrs or "")
    return m.group(1) if m else ""


def iter_anchors(raw: str):
    for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", raw, re.S | re.I):
        yield m.start(), m.end(), m.group(1), m.group(2)


def extract_links(raw: str, base_url: str, limit: int = 80):
    out, seen = [], set()
    for _, _, attrs, inner in iter_anchors(raw):
        href = html.unescape(attr(attrs, "href") or "").strip()
        if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        url = urllib.parse.urljoin(base_url, href)
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        out.append({"url": url, "text": clean_text(inner)[:200]})
        if len(out) >= limit:
            break
    return out


def host_of(url: str) -> str:
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def is_excluded(url: str, exclude) -> bool:
    host = host_of(url)
    return any(host == d or host.endswith("." + d) for d in (exclude or ()))


def decode_bing_url(url: str) -> str:
    if "bing.com/ck/a" in url:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        u = (qs.get("u") or [""])[0]
        if u.startswith("a1"):
            b64 = u[2:]
            b64 += "=" * (-len(b64) % 4)
            try:
                return base64.urlsafe_b64decode(b64).decode("utf-8", "replace")
            except Exception:
                pass
    return url


def decode_ddg_url(url: str) -> str:
    if url.startswith("//"):
        url = "https:" + url
    if "uddg=" in url:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if qs.get("uddg"):
            return qs["uddg"][0]
    return url


# --------------------------------------------------------------------------- #
# 各引擎解析器（返回 [{title, url, snippet}]）
# --------------------------------------------------------------------------- #

def parse_bing(raw: str, limit: int):
    out = []
    parts = re.split(r'<li[^>]+class="[^"]*\bb_algo\b[^"]*"', raw)
    for part in parts[1:]:
        m = re.search(r"<h2[^>]*>\s*<a\b([^>]*)>(.*?)</a>", part, re.S | re.I)
        if not m:
            continue
        url = decode_bing_url(html.unescape(attr(m.group(1), "href") or ""))
        title = clean_text(m.group(2))
        if not url.startswith("http") or not title:
            continue
        sm = re.search(r"<p[^>]*>(.*?)</p>", part, re.S | re.I)
        out.append({"title": title, "url": url,
                    "snippet": clean_text(sm.group(1)) if sm else ""})
        if len(out) >= limit:
            break
    return out


def parse_so360(raw: str, limit: int):
    out = []
    for m in re.finditer(r'<h3[^>]*class="[^"]*res-title[^"]*"[^>]*>\s*<a\b([^>]*)>(.*?)</a>',
                         raw, re.S | re.I):
        attrs, inner = m.group(1), m.group(2)
        url = html.unescape(attr(attrs, "data-mdurl") or attr(attrs, "href") or "")
        title = clean_text(inner)
        if not url.startswith("http") or not title:
            continue
        chunk = raw[m.end():m.end() + 2500]
        sm = re.search(r'(?:class="[^"]*res-desc[^"]*"[^>]*>|data-result-summary[^>]*>)'
                       r"(.*?)</(?:p|div|span|li)>", chunk, re.S | re.I)
        out.append({"title": title, "url": url,
                    "snippet": clean_text(sm.group(1)) if sm else ""})
        if len(out) >= limit:
            break
    return out


def _parse_anchor_class(raw: str, link_class: str, snippet_class: str, limit: int,
                        url_decode=None, url_attr: str = "href"):
    out = []
    for start, end, attrs, inner in iter_anchors(raw):
        cls = attr(attrs, "class") or ""
        if link_class not in cls:
            continue
        url = html.unescape(attr(attrs, url_attr) or "")
        if url_decode:
            url = url_decode(url)
        title = clean_text(inner)
        if not url.startswith("http") or not title:
            continue
        chunk = raw[end:end + 1500]
        sm = re.search(r'class="[^"]*' + re.escape(snippet_class) + r'[^"]*"[^>]*>(.*?)</(?:a|div|p|span|td)>',
                       chunk, re.S | re.I)
        out.append({"title": title, "url": url,
                    "snippet": clean_text(sm.group(1)) if sm else ""})
        if len(out) >= limit:
            break
    return out


def parse_ddg(raw: str, limit: int):
    return _parse_anchor_class(raw, "result__a", "result__snippet", limit, decode_ddg_url)


def parse_ddg_lite(raw: str, limit: int):
    return _parse_anchor_class(raw, "result-link", "result-snippet", limit, decode_ddg_url)


def parse_mojeek(raw: str, limit: int):
    return _parse_anchor_class(raw, "ob", "s", limit)


def parse_startpage(raw: str, limit: int):
    return _parse_anchor_class(raw, "w-gl__result-title", "w-gl__description", limit)


def parse_brave(raw: str, limit: int):
    return _parse_anchor_class(raw, "heading", "snippet", limit) or parse_generic(
        raw, limit, ("brave.com",))


def parse_baidu(raw: str, limit: int):
    out = []
    for m in re.finditer(r'<h3[^>]*class="[^"]*\bt\b[^"]*"[^>]*>\s*<a\b([^>]*)>(.*?)</a>',
                         raw, re.S | re.I):
        attrs, inner = m.group(1), m.group(2)
        url = html.unescape(attr(attrs, "mu") or attr(attrs, "href") or "")
        title = clean_text(inner)
        if not url.startswith("http") or not title:
            continue
        chunk = raw[m.end():m.end() + 2000]
        sm = re.search(r'class="[^"]*(?:content-right|c-abstract|summary)[^"]*"[^>]*>(.*?)</(?:span|div|p)>',
                       chunk, re.S | re.I)
        out.append({"title": title, "url": url,
                    "snippet": clean_text(sm.group(1)) if sm else ""})
        if len(out) >= limit:
            break
    return out


def parse_sogou(raw: str, limit: int):
    out = []
    for m in re.finditer(r'<h3[^>]*class="[^"]*vr-title[^"]*"[^>]*>\s*<a\b([^>]*)>(.*?)</a>',
                         raw, re.S | re.I):
        attrs, inner = m.group(1), m.group(2)
        url = html.unescape(attr(attrs, "href") or "")
        title = clean_text(inner)
        if not url.startswith("http") or not title:
            continue
        chunk = raw[m.end():m.end() + 2000]
        sm = re.search(r'class="[^"]*(?:star-wiki|text-layout|fz-mid|space-txt)[^"]*"[^>]*>(.*?)</(?:p|div|span)>',
                       chunk, re.S | re.I)
        out.append({"title": title, "url": url,
                    "snippet": clean_text(sm.group(1)) if sm else ""})
        if len(out) >= limit:
            break
    return out


def parse_qwant_json(raw: str, limit: int):
    data = json.loads(raw)
    items = (((data.get("data") or {}).get("result") or {}).get("items")
             or (data.get("result") or {}).get("items") or [])
    out = []
    for it in items[:limit]:
        url = it.get("url") or ""
        if not url.startswith("http"):
            continue
        out.append({"title": clean_text(it.get("title") or ""), "url": url,
                    "snippet": clean_text(it.get("desc") or it.get("description") or "")})
    return out


def parse_wikipedia_json(raw: str, limit: int):
    data = json.loads(raw)
    out = []
    for it in ((data.get("query") or {}).get("search") or [])[:limit]:
        title = it.get("title") or ""
        out.append({
            "title": title,
            "url": "https://zh.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
            "snippet": clean_text(it.get("snippet") or ""),
        })
    return out


def parse_github_json(raw: str, limit: int):
    data = json.loads(raw)
    out = []
    for it in (data.get("items") or [])[:limit]:
        out.append({
            "title": it.get("full_name") or "",
            "url": it.get("html_url") or "",
            "snippet": clean_text(it.get("description") or ""),
        })
    return out


def parse_searx_json(raw: str, limit: int):
    data = json.loads(raw)
    out = []
    for it in (data.get("results") or [])[:limit]:
        url = it.get("url") or ""
        if not url.startswith("http"):
            continue
        out.append({"title": clean_text(it.get("title") or ""), "url": url,
                    "snippet": clean_text(it.get("content") or "")})
    return out


def parse_searx_html(raw: str, limit: int):
    out = []
    for m in re.finditer(r'<article[^>]*class="[^"]*result[^"]*"[^>]*>(.*?)</article>',
                         raw, re.S | re.I):
        block = m.group(1)
        am = re.search(r'<a\b([^>]*)>(.*?)</a>', block, re.S | re.I)
        if not am:
            continue
        url = html.unescape(attr(am.group(1), "href") or "")
        if not url.startswith("http"):
            continue
        pm = re.search(r"<p[^>]*>(.*?)</p>", block, re.S | re.I)
        out.append({"title": clean_text(am.group(2)), "url": url,
                    "snippet": clean_text(pm.group(1)) if pm else ""})
        if len(out) >= limit:
            break
    return out


def parse_generic(raw: str, limit: int, exclude=()):
    out, seen = [], set()
    for start, end, attrs, inner in iter_anchors(raw):
        href = html.unescape(attr(attrs, "href") or "")
        if not href.startswith("http"):
            continue
        if is_excluded(href, exclude):
            continue
        title = clean_text(inner)
        if len(title) < 6 or href in seen:
            continue
        seen.add(href)
        chunk = raw[end:end + 600]
        snippet = clean_text(re.sub(r"<[^>]+>", " ", chunk))[:300]
        out.append({"title": title[:200], "url": href, "snippet": snippet})
        if len(out) >= limit:
            break
    return out


ENGINES = {
    "bing": {
        "url": "https://www.bing.com/search?q={q}&count={n}",
        "parse": parse_bing, "exclude": ("bing.com", "microsoft.com"),
    },
    "so360": {
        "url": "https://www.so.com/s?q={q}",
        "parse": parse_so360, "exclude": ("so.com", "360.cn"),
    },
    "ddg": {
        "url": "https://html.duckduckgo.com/html/?q={q}",
        "parse": parse_ddg, "exclude": ("duckduckgo.com",),
    },
    "ddg-lite": {
        "url": "https://lite.duckduckgo.com/lite/?q={q}",
        "parse": parse_ddg_lite, "exclude": ("duckduckgo.com",),
    },
    "brave": {
        "url": "https://search.brave.com/search?q={q}",
        "parse": parse_brave, "exclude": ("brave.com",),
    },
    "mojeek": {
        "url": "https://www.mojeek.com/search?q={q}",
        "parse": parse_mojeek, "exclude": ("mojeek.com",),
    },
    "startpage": {
        "url": "https://www.startpage.com/sp/search?query={q}",
        "parse": parse_startpage, "exclude": ("startpage.com",),
    },
    "ecosia": {
        "url": "https://www.ecosia.org/search?q={q}",
        "parse": lambda raw, limit: parse_generic(raw, limit, ("ecosia.org", "bing.com")),
        "exclude": ("ecosia.org", "bing.com"),
    },
    "yahoo": {
        "url": "https://search.yahoo.com/search?p={q}",
        "parse": lambda raw, limit: parse_generic(raw, limit, ("yahoo.com",)),
        "exclude": ("yahoo.com",),
    },
    "baidu": {
        "url": "https://www.baidu.com/s?wd={q}",
        "parse": parse_baidu, "exclude": ("baidu.com",),
    },
    "sogou": {
        "url": "https://www.sogou.com/web?query={q}",
        "parse": parse_sogou, "exclude": ("sogou.com",),
    },
    "qwant": {
        "url": "https://api.qwant.com/v3/search/web?q={q}&count={n}&locale=en_US&offset=0&device=desktop",
        "parse": parse_qwant_json, "json": True, "exclude": ("qwant.com",),
    },
    "marginalia": {
        "url": "https://old-search.marginalia.nu/search?query={q}",
        "parse": lambda raw, limit: parse_generic(raw, limit, ("marginalia.nu", "marginalia-search.com")),
        "exclude": ("marginalia.nu", "marginalia-search.com"),
    },
    "wikipedia": {
        "url": "https://zh.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&format=json&srlimit={n}",
        "parse": parse_wikipedia_json, "json": True, "exclude": ("wikipedia.org",),
    },
    "github": {
        "url": "https://api.github.com/search/repositories?q={q}&per_page={n}",
        "parse": parse_github_json, "json": True, "exclude": ("github.com",),
    },
    "searx": {
        "url": "https://searx.be/search?q={q}&format=json",
        "parse": parse_searx_json, "json": True, "exclude": ("searx.be",),
    },
}

DEFAULT_ENGINES = ["bing", "so360", "ddg", "brave", "mojeek", "startpage",
                   "ecosia", "yahoo", "baidu", "sogou", "qwant", "marginalia"]


def run_engine(name: str, query: str, limit: int, timeout: float):
    spec = ENGINES[name]
    url = spec["url"].format(q=urllib.parse.quote_plus(query), n=limit)
    try:
        status, headers, body = http_get(url, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return {"engine": name, "ok": False, "error": f"{type(e).__name__}: {e}", "results": []}
    if status != 200:
        return {"engine": name, "ok": False, "error": f"HTTP {status}", "results": []}
    try:
        if spec.get("json"):
            results = spec["parse"](body.decode("utf-8", "replace"), limit)
        else:
            results = spec["parse"](decode_body(body, headers.get("content-type", "")), limit)
    except Exception as e:  # noqa: BLE001
        return {"engine": name, "ok": False, "error": f"parse: {type(e).__name__}: {e}", "results": []}
    results = [r for r in results if r.get("url") and not is_excluded(r["url"], spec.get("exclude"))]
    return {"engine": name, "ok": True, "error": None, "results": results[:limit]}


def normalize_url(url: str) -> str:
    try:
        u = urllib.parse.urlsplit(url)
        q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True)
             if not k.lower().startswith(("utm_", "gclid", "fbclid", "ref"))]
        path = u.path.rstrip("/") or "/"
        return urllib.parse.urlunsplit((u.scheme, u.netloc.lower(), path,
                                        urllib.parse.urlencode(q), ""))
    except Exception:
        return url


def cmd_search(args) -> int:
    if args.engines in ("all", "*"):
        names = list(ENGINES)
    elif args.engines in ("default", ""):
        names = list(DEFAULT_ENGINES)
    else:
        names = [x.strip() for x in args.engines.split(",") if x.strip()]
    unknown = [n for n in names if n not in ENGINES]
    if unknown:
        print(f"unknown engine(s): {', '.join(unknown)}; available: {', '.join(ENGINES)}",
              file=sys.stderr)
        return 2
    per_engine = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(names)))) as ex:
        futs = [ex.submit(run_engine, n, args.query, args.limit, args.timeout) for n in names]
        for fut in concurrent.futures.as_completed(futs):
            per_engine.append(fut.result())
    order = {n: i for i, n in enumerate(names)}
    per_engine.sort(key=lambda r: order.get(r["engine"], 99))

    merged, seen = [], {}
    for block in per_engine:
        for r in block["results"]:
            key = normalize_url(r["url"])
            if key in seen:
                item = seen[key]
                if block["engine"] not in item["sources"]:
                    item["sources"].append(block["engine"])
                if not item.get("snippet") and r.get("snippet"):
                    item["snippet"] = r["snippet"]
                continue
            item = {"title": r.get("title", ""), "url": r["url"],
                    "snippet": r.get("snippet", ""), "sources": [block["engine"]]}
            seen[key] = item
            merged.append(item)

    payload = {
        "query": args.query,
        "engines": [{"engine": b["engine"], "ok": b["ok"], "error": b["error"],
                     "count": len(b["results"])} for b in per_engine],
        "results": merged[:args.limit * 2],
    }
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for b in per_engine:
            if b["ok"]:
                print(f"[{b['engine']}] {len(b['results'])} results")
            else:
                print(f"[{b['engine']}] FAILED: {b['error']}")
        print(f"\nmerged {len(merged)} unique results for: {args.query}")
        for i, r in enumerate(payload["results"], 1):
            print(f"\n{i}. {r['title']}\n   {r['url']}\n   {r['snippet'][:240]}"
                  f"\n   sources: {', '.join(r['sources'])}")
        if args.out:
            print(f"\nsaved: {args.out}")
    return 0


def cmd_fetch(args) -> int:
    try:
        status, headers, body = http_get(args.url, timeout=args.timeout)
    except Exception as e:  # noqa: BLE001
        print(f"fetch failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    ct = headers.get("content-type", "")
    if is_binary(ct, body):
        payload = {"url": args.url, "status": status, "content_type": ct,
                   "bytes": len(body), "binary": True, "hex16": body[:16].hex()}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"binary response: status={status} type={ct} bytes={len(body)} "
                  f"hex16={payload['hex16']}")
        return 0
    text = decode_body(body, ct)
    payload = {"url": args.url, "status": status, "content_type": ct,
               "bytes": len(body), "binary": False}
    if "html" in ct.lower() or "<html" in text[:500].lower():
        payload["title"] = extract_title(text)
        payload["description"] = extract_meta_description(text)
        payload["text"] = html_to_text(text)[:args.max_chars]
        if args.links:
            payload["links"] = extract_links(text, args.url, args.links)
    else:
        payload["text"] = text[:args.max_chars]
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"status={status} type={ct} bytes={len(body)}")
        if payload.get("title"):
            print(f"title: {payload['title']}")
        if payload.get("description"):
            print(f"description: {payload['description']}")
        print(payload.get("text", "")[:args.max_chars])
        if args.links and payload.get("links"):
            print("\nlinks:")
            for l in payload["links"]:
                print(f"- {l['text'][:80]} | {l['url']}")
        if args.out:
            print(f"\nsaved: {args.out}")
    return 0


def cmd_links(args) -> int:
    try:
        status, headers, body = http_get(args.url, timeout=args.timeout)
    except Exception as e:  # noqa: BLE001
        print(f"fetch failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    raw = decode_body(body, headers.get("content-type", ""))
    links = extract_links(raw, args.url, args.limit)
    payload = {"url": args.url, "status": status, "links": links}
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for l in links:
            print(f"{l['text'][:80]} | {l['url']}")
    return 0


def cmd_wayback(args) -> int:
    url = ("https://web.archive.org/cdx/search/cdx?url=" + urllib.parse.quote(args.url, safe="")
           + f"&output=json&limit={args.limit}&fl=timestamp,original,statuscode,mimetype&collapse=urlkey")
    try:
        status, _, body = http_get(url, timeout=args.timeout)
    except Exception as e:  # noqa: BLE001
        print(f"wayback failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if status != 200:
        print(f"wayback HTTP {status}", file=sys.stderr)
        return 1
    try:
        rows = json.loads(body.decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001
        print(f"wayback bad json: {e}", file=sys.stderr)
        return 1
    items = []
    if rows and isinstance(rows[0], list) and rows[0] and rows[0][0] == "timestamp":
        rows = rows[1:]
    for r in rows:
        if isinstance(r, list) and len(r) >= 4:
            items.append({"timestamp": r[0], "url": r[1], "status": r[2], "mime": r[3]})
    payload = {"url": args.url, "count": len(items), "snapshots": items}
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for it in items:
            print(f"{it['timestamp']} {it['status']} {it['mime']} {it['url']}")
    return 0


def cmd_crt(args) -> int:
    url = f"https://crt.sh/?q=%25.{urllib.parse.quote(args.domain)}&output=json"
    try:
        status, _, body = http_get(url, timeout=args.timeout)
    except Exception as e:  # noqa: BLE001
        print(f"crt.sh failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if status != 200:
        print(f"crt.sh HTTP {status}", file=sys.stderr)
        return 1
    try:
        rows = json.loads(body.decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001
        print(f"crt.sh bad json: {e}", file=sys.stderr)
        return 1
    names, seen = [], set()
    for r in rows:
        for n in str(r.get("name_value", "")).splitlines():
            n = n.strip().lower().lstrip("*.")
            if n and n not in seen:
                seen.add(n)
                names.append(n)
    payload = {"domain": args.domain, "count": len(names), "subdomains": sorted(names)}
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for n in payload["subdomains"]:
            print(n)
    return 0


def cmd_urlscan(args) -> int:
    url = ("https://urlscan.io/api/v1/search/?q=" + urllib.parse.quote(args.query)
           + f"&size={args.limit}")
    try:
        status, _, body = http_get(url, timeout=args.timeout)
    except Exception as e:  # noqa: BLE001
        print(f"urlscan failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if status != 200:
        print(f"urlscan HTTP {status}", file=sys.stderr)
        return 1
    data = json.loads(body.decode("utf-8", "replace"))
    items = []
    for r in data.get("results") or []:
        page = r.get("page") or {}
        task = r.get("task") or {}
        items.append({"url": page.get("url"), "domain": page.get("domain"),
                      "ip": page.get("ip"), "time": task.get("time"),
                      "result": "https://urlscan.io/result/" + str(r.get("task", {}).get("uuid", "")) + "/"})
    payload = {"query": args.query, "count": len(items), "results": items}
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for it in items:
            print(f"{it['time']} {it['url']} ({it['ip']})")
    return 0


def _nvd_parse(data: dict, limit: int):
    out = []
    for v in (data.get("vulnerabilities") or [])[:limit]:
        cve = v.get("cve") or {}
        desc = ""
        for d in cve.get("descriptions") or []:
            if d.get("lang") == "en":
                desc = d.get("value") or ""
                break
        if not desc and cve.get("descriptions"):
            desc = cve["descriptions"][0].get("value") or ""
        score, severity, vector = None, "", ""
        metrics = cve.get("metrics") or {}
        for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
            if metrics.get(key):
                m = metrics[key][0]
                cd = m.get("cvssData") or {}
                score = cd.get("baseScore")
                severity = cd.get("baseSeverity") or m.get("baseSeverity") or ""
                vector = cd.get("vectorString") or ""
                break
        refs = [r.get("url") for r in (cve.get("references") or []) if r.get("url")][:5]
        out.append({"id": cve.get("id"), "description": desc, "cvss": score,
                    "severity": severity, "vector": vector,
                    "published": cve.get("published"), "references": refs})
    return out


def cmd_nvd(args) -> int:
    if args.cve:
        url = ("https://services.nvd.nist.gov/rest/json/cves/2.0?cveId="
               + urllib.parse.quote(args.cve))
    elif args.keyword:
        url = ("https://services.nvd.nist.gov/rest/json/cves/2.0?keywordSearch="
               + urllib.parse.quote(args.keyword) + f"&resultsPerPage={args.limit}")
    else:
        print("nvd: need --cve or --keyword", file=sys.stderr)
        return 2
    try:
        status, _, body = http_get(url, timeout=args.timeout)
    except Exception as e:  # noqa: BLE001
        print(f"nvd failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if status != 200:
        print(f"nvd HTTP {status}", file=sys.stderr)
        return 1
    data = json.loads(body.decode("utf-8", "replace"))
    items = _nvd_parse(data, args.limit)
    payload = {"query": args.cve or args.keyword, "count": len(items), "items": items}
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for it in items:
            print(f"{it['id']} cvss={it['cvss']} {it['severity']}\n  {it['description'][:300]}")
    return 0


def fetch_kev(timeout: float, kev_file: str | None = None):
    if kev_file:
        with open(kev_file, "r", encoding="utf-8") as f:
            return json.load(f)
    url = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
    status, _, body = http_get(url, timeout=max(timeout, 30))
    if status != 200:
        raise RuntimeError(f"KEV HTTP {status}")
    return json.loads(body.decode("utf-8", "replace"))


def kev_lookup(cve_id: str, kev_data: dict):
    for v in kev_data.get("vulnerabilities") or []:
        if (v.get("cveID") or "").upper() == cve_id.upper():
            return {"cveID": v.get("cveID"), "vendorProject": v.get("vendorProject"),
                    "product": v.get("product"), "vulnerabilityName": v.get("vulnerabilityName"),
                    "dateAdded": v.get("dateAdded"), "dueDate": v.get("dueDate"),
                    "knownRansomwareCampaignUse": v.get("knownRansomwareCampaignUse"),
                    "requiredAction": v.get("requiredAction"),
                    "shortDescription": v.get("shortDescription")}
    return None


def cmd_cve(args) -> int:
    cve_id = args.cve.strip().upper()
    payload = {"id": cve_id, "sources": {}}
    # CVE.org
    try:
        status, _, body = http_get(f"https://cveawg.mitre.org/api/cve/{urllib.parse.quote(cve_id)}",
                                   timeout=args.timeout)
        if status == 200:
            data = json.loads(body.decode("utf-8", "replace"))
            cna = ((data.get("containers") or {}).get("cna") or {})
            desc = ""
            for d in cna.get("descriptions") or []:
                if d.get("lang") == "en":
                    desc = d.get("value") or ""
                    break
            if not desc and cna.get("descriptions"):
                desc = cna["descriptions"][0].get("value") or ""
            cvss, severity = None, ""
            metric_blocks = list(cna.get("metrics") or [])
            for adp in (data.get("containers") or {}).get("adp") or []:
                metric_blocks.extend(adp.get("metrics") or [])
            for m in metric_blocks:
                for k in ("cvssV3_1", "cvssV3_0", "cvssV4_0", "cvssV2_0"):
                    if m.get(k):
                        cvss = m[k].get("baseScore")
                        severity = m[k].get("baseSeverity") or ""
                        break
                if cvss is not None:
                    break
            refs = [r.get("url") for r in (cna.get("references") or []) if r.get("url")][:8]
            payload["sources"]["cveorg"] = {
                "description": desc, "cvss": cvss, "severity": severity, "references": refs,
                "published": (data.get("cveMetadata") or {}).get("datePublished"),
                "state": (data.get("cveMetadata") or {}).get("state"),
            }
            payload["description"] = desc
            payload["cvss"] = cvss
            payload["severity"] = severity
            payload["references"] = refs
        else:
            payload["sources"]["cveorg"] = {"error": f"HTTP {status}"}
    except Exception as e:  # noqa: BLE001
        payload["sources"]["cveorg"] = {"error": f"{type(e).__name__}: {e}"}
    # EPSS
    try:
        status, _, body = http_get(f"https://api.first.org/data/v1/epss?cve={urllib.parse.quote(cve_id)}",
                                   timeout=args.timeout)
        if status == 200:
            data = json.loads(body.decode("utf-8", "replace"))
            row = (data.get("data") or [{}])[0]
            payload["sources"]["epss"] = {"epss": row.get("epss"), "percentile": row.get("percentile"),
                                          "date": row.get("date")}
            payload["epss"] = row.get("epss")
        else:
            payload["sources"]["epss"] = {"error": f"HTTP {status}"}
    except Exception as e:  # noqa: BLE001
        payload["sources"]["epss"] = {"error": f"{type(e).__name__}: {e}"}
    # KEV
    try:
        kev = kev_lookup(cve_id, fetch_kev(args.timeout, args.kev_file))
        payload["sources"]["kev"] = kev or {"kev": False}
        payload["kev"] = bool(kev)
    except Exception as e:  # noqa: BLE001
        payload["sources"]["kev"] = {"error": f"{type(e).__name__}: {e}"}
    # NVD（可选）
    if args.nvd:
        try:
            status, _, body = http_get(
                "https://services.nvd.nist.gov/rest/json/cves/2.0?cveId=" + urllib.parse.quote(cve_id),
                timeout=args.timeout)
            if status == 200:
                items = _nvd_parse(json.loads(body.decode("utf-8", "replace")), 1)
                payload["sources"]["nvd"] = items[0] if items else {}
                if items and not payload.get("description"):
                    payload["description"] = items[0].get("description")
                    payload["cvss"] = items[0].get("cvss")
            else:
                payload["sources"]["nvd"] = {"error": f"HTTP {status}"}
        except Exception as e:  # noqa: BLE001
            payload["sources"]["nvd"] = {"error": f"{type(e).__name__}: {e}"}
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"{cve_id}  kev={payload.get('kev')}  epss={payload.get('epss')}  cvss={payload.get('cvss')}")
        if payload.get("description"):
            print(payload["description"][:600])
        for ref in (payload.get("references") or [])[:5]:
            print(f"- {ref}")
    return 0


def cmd_kev(args) -> int:
    try:
        data = fetch_kev(args.timeout, args.kev_file)
    except Exception as e:  # noqa: BLE001
        print(f"kev failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    vulns = data.get("vulnerabilities") or []
    if args.cve:
        hits = [v for v in vulns if (v.get("cveID") or "").upper() == args.cve.upper()]
    elif args.search:
        q = args.search.lower()
        hits = [v for v in vulns if q in " ".join(
            str(v.get(k) or "") for k in ("cveID", "vendorProject", "product",
                                          "vulnerabilityName", "shortDescription")).lower()]
    else:
        hits = vulns
    hits = hits[:args.limit]
    payload = {"count": len(hits), "items": hits}
    if args.out:
        write_json(args.out, payload)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for v in hits:
            print(f"{v.get('cveID')} | {v.get('vendorProject')} {v.get('product')} | "
                  f"added={v.get('dateAdded')} | {v.get('vulnerabilityName')}")
    return 0


def write_json(path: str, payload) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="ARTEX 联网搜索与网页抓取（stdlib only）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="多引擎免费检索")
    s.add_argument("--query", "-q", required=True)
    s.add_argument("--engines", default="default",
                   help="逗号分隔或 all/default；可用: " + ", ".join(ENGINES))
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--timeout", type=float, default=12)
    s.add_argument("--json", action="store_true")
    s.add_argument("--out")
    s.set_defaults(func=cmd_search)

    f = sub.add_parser("fetch", help="抓取 URL 并提取文本")
    f.add_argument("--url", "-u", required=True)
    f.add_argument("--max-chars", type=int, default=8000)
    f.add_argument("--links", type=int, default=0, help="同时提取 N 条链接")
    f.add_argument("--timeout", type=float, default=15)
    f.add_argument("--json", action="store_true")
    f.add_argument("--out")
    f.set_defaults(func=cmd_fetch)

    l = sub.add_parser("links", help="列页面链接")
    l.add_argument("--url", "-u", required=True)
    l.add_argument("--limit", type=int, default=80)
    l.add_argument("--timeout", type=float, default=15)
    l.add_argument("--json", action="store_true")
    l.add_argument("--out")
    l.set_defaults(func=cmd_links)

    w = sub.add_parser("wayback", help="Wayback CDX 历史快照")
    w.add_argument("--url", "-u", required=True)
    w.add_argument("--limit", type=int, default=20)
    w.add_argument("--timeout", type=float, default=20)
    w.add_argument("--json", action="store_true")
    w.add_argument("--out")
    w.set_defaults(func=cmd_wayback)

    c = sub.add_parser("crt", help="crt.sh 证书透明子域")
    c.add_argument("--domain", "-d", required=True)
    c.add_argument("--timeout", type=float, default=25)
    c.add_argument("--json", action="store_true")
    c.add_argument("--out")
    c.set_defaults(func=cmd_crt)

    u = sub.add_parser("urlscan", help="urlscan.io 搜索")
    u.add_argument("--query", "-q", required=True)
    u.add_argument("--limit", type=int, default=20)
    u.add_argument("--timeout", type=float, default=15)
    u.add_argument("--json", action="store_true")
    u.add_argument("--out")
    u.set_defaults(func=cmd_urlscan)

    n = sub.add_parser("nvd", help="NVD CVE 查询")
    n.add_argument("--cve")
    n.add_argument("--keyword")
    n.add_argument("--limit", type=int, default=10)
    n.add_argument("--timeout", type=float, default=20)
    n.add_argument("--json", action="store_true")
    n.add_argument("--out")
    n.set_defaults(func=cmd_nvd)

    cv = sub.add_parser("cve", help="单个 CVE 聚合（CVE.org + EPSS + KEV + NVD）")
    cv.add_argument("--cve", required=True)
    cv.add_argument("--nvd", action="store_true", help="同时查 NVD（无 key 有速率限制）")
    cv.add_argument("--kev-file", help="本地 KEV JSON（避免重复下载）")
    cv.add_argument("--timeout", type=float, default=20)
    cv.add_argument("--json", action="store_true")
    cv.add_argument("--out")
    cv.set_defaults(func=cmd_cve)

    k = sub.add_parser("kev", help="CISA KEV 查询")
    k.add_argument("--cve")
    k.add_argument("--search")
    k.add_argument("--limit", type=int, default=30)
    k.add_argument("--kev-file", help="本地 KEV JSON")
    k.add_argument("--timeout", type=float, default=30)
    k.add_argument("--json", action="store_true")
    k.add_argument("--out")
    k.set_defaults(func=cmd_kev)
    return ap


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
