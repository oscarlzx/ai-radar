# -*- coding: utf-8 -*-
"""12 个信源的定义与抓取器。每个抓取器返回统一的原始条目列表。"""
import re

from common import http_get, http_json, parse_feed, parse_date, strip_html, truncate, now_utc

UA_JSON = {"Accept": "application/json"}

SOURCES = [
    # ---- 官方实验室 ----
    {"id": "openai", "name": "OpenAI", "group": "lab", "group_cn": "官方", "weight": 5,
     "type": "event", "kind": "rss", "lang": "en", "limit": 8,
     "url": "https://openai.com/news/rss.xml"},
    {"id": "googleai", "name": "Google AI", "group": "lab", "group_cn": "官方", "weight": 5,
     "type": "event", "kind": "rss", "lang": "en", "limit": 8,
     "url": "https://blog.google/technology/ai/rss/"},
    {"id": "deepmind", "name": "DeepMind", "group": "lab", "group_cn": "官方", "weight": 5,
     "type": "event", "kind": "rss", "lang": "en", "limit": 8,
     "url": "https://deepmind.google/blog/rss.xml"},
    {"id": "metaai", "name": "Meta Engineering", "group": "lab", "group_cn": "官方", "weight": 4,
     "type": "event", "kind": "rss", "lang": "en", "limit": 4, "filter_ai": True,
     "url": "https://engineering.fb.com/feed/"},
    {"id": "hfblog", "name": "Hugging Face", "group": "lab", "group_cn": "官方", "weight": 4,
     "type": "event", "kind": "rss", "lang": "en", "limit": 6,
     "url": "https://huggingface.co/blog/feed.xml"},
    # ---- 中文媒体 ----
    {"id": "qbitai", "name": "量子位", "group": "cn", "group_cn": "中文", "weight": 3,
     "type": "event", "kind": "rss", "lang": "zh", "limit": 10,
     "url": "https://www.qbitai.com/feed"},
    {"id": "ithome", "name": "IT之家", "group": "cn", "group_cn": "中文", "weight": 2,
     "type": "event", "kind": "rss", "lang": "zh", "limit": 8, "filter_ai": True,
     "url": "https://www.ithome.com/rss/"},
    # ---- 社区 ----
    {"id": "hn", "name": "Hacker News", "group": "community", "group_cn": "社区", "weight": 3,
     "type": "event", "kind": "hn", "lang": "en", "limit": 12},
    # ---- 产品 ----
    {"id": "ph", "name": "Product Hunt", "group": "product", "group_cn": "产品", "weight": 3,
     "type": "project", "kind": "ph", "lang": "en", "limit": 8,
     "url": "https://www.producthunt.com/feed"},
    # ---- 论文 ----
    {"id": "arxiv", "name": "arXiv", "group": "paper", "group_cn": "论文", "weight": 3,
     "type": "project", "kind": "arxiv", "lang": "en", "limit": 8, "max_age_hours": 96},
    {"id": "hfpaper", "name": "HF Daily Papers", "group": "paper", "group_cn": "论文", "weight": 4,
     "type": "project", "kind": "hfpaper", "lang": "en", "limit": 8, "max_age_hours": 96},
    # ---- 开源 ----
    {"id": "github", "name": "GitHub", "group": "oss", "group_cn": "开源", "weight": 4,
     "type": "project", "kind": "github", "lang": "en", "limit": 10},
]

AI_KEYWORDS = [
    "ai", "agent", "llm", "gpt", "claude", "gemini", "llama", "qwen", "deepseek", "mistral",
    "model", "neural", "transformer", "diffusion", "machine learning", "deep learning",
    "chatbot", "copilot", "prompt", "rag", "embedding", "inference", "fine-tune", "multimodal",
    "智能", "模型", "大模型", "生成", "算法",
]

_AI_PATTERNS = [
    r"\bai\b", r"\bagents?\b", r"\bagentic\b", r"\bllms?\b", r"\bgpt", r"\bclaude", r"\bgemini",
    r"\bllama", r"\bqwen", r"\bdeepseek", r"\bmistral", r"\bmodels?\b", r"\bneural\b",
    r"\btransformer", r"\bdiffusion\b", r"\bmachine learning\b", r"\bdeep learning\b",
    r"\bchatbot", r"\bcopilot\b", r"\bprompts?\b", r"\brag\b", r"\bembeddings?\b",
    r"\binference\b", r"\bfine-?tun", r"\bmultimodal\b", r"\bgpus?\b", r"\btpus?\b",
]
_AI_ZH = ["智能", "模型", "大模型", "生成", "算法", "算力", "芯片", "机器人"]


def is_ai_related(text):
    """判断一段中英文混合文本是否与 AI 相关（避免 'ai' 命中 'said'）。"""
    low = (text or "").lower()
    if any(word in low for word in _AI_ZH):
        return True
    return any(re.search(pattern, low) for pattern in _AI_PATTERNS)


META_PATTERNS = [
    re.compile(r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]*?content=["\']([^"\']+)', re.I),
    re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*?(?:name|property)=["\'](?:description|og:description)["\']', re.I),
]


PARA_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.I | re.S)
BOILERPLATE = ("公众号", "扫码", "关注我们", "登录", "注册", "版权", "免责声明", "责任编辑")


def page_summary(url):
    """抓文章页导语：优先 meta description，太短则取正文第一段。"""
    if not url.startswith("http"):
        return ""
    try:
        page = http_get(url, timeout=15, retries=0)
    except Exception:  # noqa: BLE001
        return ""
    best = ""
    for pattern in META_PATTERNS:
        match = pattern.search(page)
        if match:
            best = strip_html(match.group(1))
            break
    if len(best) >= 40:
        return best
    for match in PARA_RE.finditer(page):
        text = strip_html(match.group(1))
        if len(text) < 50:
            continue
        if any(word in text[:20] for word in BOILERPLATE):
            continue
        if text.count("。") < 1:
            continue
        return text
    return best


def _mk(source, title, url, summary, published, lang=None, heat=None, extra=None):
    item = {
        "title": re.sub(r"\s+", " ", strip_html(title)).strip(),
        "url": (url or "").strip(),
        "summary": strip_html(summary or ""),
        "published": published,
        "lang": lang or source.get("lang", "en"),
        "heat": heat or {},
        "source_id": source["id"],
    }
    if extra:
        item.update(extra)
    return item


# ---------------------------------------------------------------- RSS
def fetch_rss(source):
    text = http_get(source["url"])
    entries = parse_feed(text)[: source["limit"] * 4]
    cutoff = now_utc().timestamp() - 60 * 60 * 48
    candidates = []
    for entry in entries:
        published = entry["published"]
        if published and published.timestamp() < cutoff:
            continue
        if source.get("filter_ai") and not is_ai_related(entry["title"] + " " + entry["summary"][:200]):
            continue
        candidates.append(entry)
        if len(candidates) >= source["limit"]:
            break

    # 导语过短（中文源常见）时，并发抓正文页 meta description 补全
    def enrich(entry):
        if len(entry["summary"]) < 40:
            return page_summary(entry["url"]) or entry["summary"]
        return entry["summary"]

    if any(len(entry["summary"]) < 40 for entry in candidates):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=5) as pool:
            summaries = list(pool.map(enrich, candidates))
    else:
        summaries = [entry["summary"] for entry in candidates]

    return [_mk(source, entry["title"], entry["url"], summary, entry["published"])
            for entry, summary in zip(candidates, summaries)]


# ---------------------------------------------------------------- Hacker News
def fetch_hn(source):
    cutoff = int(now_utc().timestamp() - 60 * 60 * 36)
    seen, items = set(), []
    for query in ("AI", "LLM", "OpenAI"):
        url = ("https://hn.algolia.com/api/v1/search_by_date"
               f"?query={query}&tags=story&hitsPerPage=25"
               f"&numericFilters=created_at_i>{cutoff},points>25")
        try:
            data = http_json(url, headers=UA_JSON)
        except Exception:
            continue
        for hit in data.get("hits", []):
            oid = hit.get("objectID")
            if not oid or oid in seen:
                continue
            seen.add(oid)
            title = hit.get("title") or ""
            if not is_ai_related(title):
                continue
            link = hit.get("url") or f"https://news.ycombinator.com/item?id={oid}"
            items.append(_mk(
                source, title, link, "", parse_date(hit.get("created_at")),
                heat={"points": hit.get("points") or 0, "comments": hit.get("num_comments") or 0},
                extra={"discuss_url": f"https://news.ycombinator.com/item?id={oid}"},
            ))
    items.sort(key=lambda x: -(x["heat"].get("points") or 0))
    return items[: source["limit"]]


# ---------------------------------------------------------------- Product Hunt
def fetch_ph(source):
    entries = parse_feed(http_get(source["url"]))[:40]
    items = []
    for entry in entries:
        blob = entry["title"] + " " + entry["summary"]
        if not is_ai_related(blob):
            continue
        summary = re.sub(r"\s*(Discussion|Link)\s*$", "", entry["summary"]).strip()
        summary = re.sub(r"\s*(Discussion|Link)\s*", " ", summary).strip()
        items.append(_mk(source, entry["title"], entry["url"], summary, entry["published"]))
        if len(items) >= source["limit"]:
            break
    return items


# ---------------------------------------------------------------- arXiv
def fetch_arxiv(source):
    from urllib.parse import quote
    query = "cat:cs.AI OR cat:cs.CL OR cat:cs.LG"
    url = ("https://export.arxiv.org/api/query?search_query=" + quote(query)
           + f"&sortBy=submittedDate&sortOrder=descending&max_results={source['limit'] * 2}")
    entries = parse_feed(http_get(url))
    items = []
    for entry in entries[: source["limit"] * 2]:
        title = re.sub(r"\s+", " ", entry["title"]).strip()
        items.append(_mk(source, title, entry["url"], entry["summary"], entry["published"]))
        if len(items) >= source["limit"]:
            break
    return items


# ---------------------------------------------------------------- HF Daily Papers
def fetch_hfpaper(source):
    data = http_json("https://huggingface.co/api/daily_papers?limit=30", headers=UA_JSON)
    items = []
    for entry in data:
        paper = entry.get("paper") or {}
        title = entry.get("title") or paper.get("title") or ""
        if not title:
            continue
        published = parse_date(entry.get("publishedAt") or paper.get("publishedAt"))
        summary = entry.get("summary") or paper.get("summary") or ""
        keywords = paper.get("ai_keywords") or []
        items.append(_mk(
            source, title, f"https://huggingface.co/papers/{paper.get('id', '')}",
            summary, published,
            heat={"upvotes": paper.get("upvotes") or 0},
            extra={"keywords": keywords[:5], "arxiv_id": paper.get("id", "")},
        ))
    items.sort(key=lambda x: -(x["heat"].get("upvotes") or 0))
    return items[: source["limit"]]


# ---------------------------------------------------------------- GitHub
def fetch_github(source):
    import os
    from datetime import timedelta
    since = (now_utc() - timedelta(days=7)).strftime("%Y-%m-%d")
    headers = {**UA_JSON, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    seen, items = set(), []
    for topic in ("llm", "ai"):
        url = ("https://api.github.com/search/repositories"
               f"?q=topic:{topic}+created:%3E{since}&sort=stars&order=desc&per_page=15")
        try:
            data = http_json(url, headers=headers)
        except Exception:
            continue
        for repo in data.get("items", []):
            full = repo.get("full_name")
            if not full or full in seen:
                continue
            seen.add(full)
            stars = repo.get("stargazers_count") or 0
            if stars < 40:
                continue
            desc = repo.get("description") or ""
            topics = repo.get("topics") or []
            items.append(_mk(
                source, full, repo.get("html_url"), desc,
                now_utc(),
                heat={"stars": stars},
                extra={"repo": full, "topics": topics[:6], "created": repo.get("created_at")},
            ))
    items.sort(key=lambda x: -(x["heat"].get("stars") or 0))
    return items[: source["limit"]]


FETCHERS = {
    "rss": fetch_rss,
    "hn": fetch_hn,
    "ph": fetch_ph,
    "arxiv": fetch_arxiv,
    "hfpaper": fetch_hfpaper,
    "github": fetch_github,
}


def fetch_source(source):
    return FETCHERS[source["kind"]](source)
