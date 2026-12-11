# -*- coding: utf-8 -*-
"""AI Radar 抓取流水线：抓取 → 规范化 → 去重 → 打分 → 输出数据。"""
import glob
import hashlib
import json
import math
import os
import re
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import KUALA_LUMPUR, first_sentence, now_utc, truncate, today_local
from sources import SOURCES, fetch_source

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
ASSETS_DIR = os.path.join(ROOT, "assets")
STARS_FILE = os.path.join(DATA_DIR, "_stars.json")

MAX_ITEMS = 60
KEEP_HOURS = 36
GROUP_MIN = {"lab": 8, "cn": 10, "community": 8, "product": 5, "paper": 8, "oss": 8}

# ------------------------------------------------------------------ 文本处理

STOPWORDS = {
    "the", "a", "an", "and", "or", "for", "with", "from", "this", "that", "these", "those",
    "your", "you", "our", "its", "his", "her", "how", "why", "what", "when", "who", "new",
    "now", "into", "about", "after", "over", "more", "than", "can", "will", "has", "have",
    "are", "was", "were", "not", "but", "all", "via", "using", "use", "one", "two",
}


def norm_text(text):
    text = (text or "").lower()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[\W_]+", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def tokens(text):
    text = norm_text(text)
    latin = {w for w in text.split() if len(w) > 2 and w not in STOPWORDS}
    cjk = "".join(ch for ch in text if "\u4e00" <= ch <= "\u9fff")
    grams = {cjk[i:i + 2] for i in range(max(0, len(cjk) - 1))}
    return latin | grams


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def norm_url(url):
    url = (url or "").strip()
    url = re.sub(r"^https?://", "", url, flags=re.I)
    url = re.sub(r"^www\.", "", url, flags=re.I)
    url = url.split("#")[0]
    url = re.sub(r"[?&](utm_[^&]*|ref=[^&]*)$", "", url)
    return url.rstrip("/").lower()


def make_id(item):
    key = norm_url(item["url"]) or norm_text(item["title"])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


# ------------------------------------------------------------------ 标签

TAG_RULES = [
    ("融资", ["raise", "raised", "funding", "series a", "series b", "valuation", "融资", "估值", "收购", "acquire"]),
    ("开源", ["open source", "open-source", "open weight", "开源", "weights", "github"]),
    ("论文", ["arxiv", "paper", "论文", "benchmark", "benchmarks", "dataset", "leaderboard"]),
    ("Agent", ["agent", "agents", "agentic", "智能体", "mcp", "tool use", "computer use"]),
    ("视频", ["video", "sora", "veo", "视频", "diffusion video", "world model"]),
    ("图像", ["image", "midjourney", "diffusion", "图像", "text-to-image", "vision"]),
    ("语音", ["speech", "voice", "audio", "语音", "tts", "asr", "music"]),
    ("芯片", ["chip", "gpu", "tpu", "芯片", "nvidia", "英伟达", "asic", "semiconductor"]),
    ("基础设施", ["power grid", "data center", "datacenter", "energy", "infrastructure",
                  "能源", "数据中心", "电力", "基建", "算力中心"]),
    ("安全", ["safety", "alignment", "安全", "对齐", "jailbreak", "regulation", "监管", "privacy"]),
    ("推理", ["reasoning", "推理", "chain of thought", "thinking"]),
    ("多模态", ["multimodal", "多模态", "omni"]),
    ("模型", ["model", "models", "llm", "gpt", "claude", "gemini", "llama", "qwen", "deepseek", "大模型", "模型"]),
    ("产品", ["launch", "launched", "release", "released", "发布", "上线", "app", "api", "tool"]),
]

TAG_ORDER = ["模型", "Agent", "开源", "论文", "融资", "产品", "视频", "图像", "语音", "芯片",
             "基础设施", "安全", "推理", "多模态"]


def infer_tags(item):
    blob = " ".join([item.get("title", ""), item.get("summary", "")[:300],
                     " ".join(item.get("keywords") or []), " ".join(item.get("topics") or [])]).lower()
    hits = []
    for tag, keys in TAG_RULES:
        if any(k in blob for k in keys):
            hits.append(tag)
    hits.sort(key=lambda t: TAG_ORDER.index(t) if t in TAG_ORDER else 99)
    return hits[:3] or ["动态"]


# ------------------------------------------------------------------ 中文摘要

ORGS = [
    ("OpenAI", "OpenAI"), ("Anthropic", "Anthropic"), ("Google DeepMind", "DeepMind"),
    ("DeepMind", "DeepMind"), ("Google", "谷歌"), ("Meta", "Meta"), ("Microsoft", "微软"),
    ("NVIDIA", "英伟达"), ("Nvidia", "英伟达"), ("Apple", "苹果"), ("Amazon", "亚马逊"),
    ("Alibaba", "阿里"), ("ByteDance", "字节"), ("Tencent", "腾讯"), ("Baidu", "百度"),
    ("DeepSeek", "DeepSeek"), ("Qwen", "阿里通义"), ("Mistral", "Mistral"), ("xAI", "xAI"),
    ("Hugging Face", "Hugging Face"), ("Stability", "Stability AI"), ("Runway", "Runway"),
]

ACTIONS = [
    (r"open[- ]?sourc", "开源了"),
    (r"(raise[sd]?\b.{0,40}(round|fund|million|billion|valuation)|funding round|series [a-e]\b|融资|估值)", "完成新一轮融资"),
    (r"(acquir|acquisi|buys? out)", "宣布收购"),
    (r"(partner|partnership|collaborat)", "宣布合作"),
    (r"(introduc|unveil|launch|announc|releas|debut|ship|roll out)", "发布"),
    (r"(update|upgrad|refresh|new version|version \d)", "更新"),
    (r"(benchmark|evaluat|leaderboard|score)", "公布评测结果"),
    (r"(research|study|findings|paper|report|map[s]?|reconstruct)", "发布研究"),
    (r"(hire|hiring|team|talent|recruit)", "扩充团队"),
    (r"(expand|available in|rolling out to)", "扩大覆盖范围"),
    (r"(invest|donat|commit)", "加大投入"),
    (r"(sue|lawsuit|copyright|regulat|ban|policy)", "卷入监管与法律动态"),
]

TOPIC_SCAN = [
    ("人权", ["human rights"]), ("农业", ["farmer", "farm", "agricultur"]),
    ("医疗", ["health", "medical", "clinic", "drug", "therap"]),
    ("生物", ["protein", "biolog", "molecul", "gene", "cell", "cryo"]),
    ("科研", ["science", "scientist", "research"]),
    ("教育", ["education", "school", "student", "teacher"]),
    ("金融", ["finance", "bank", "trading", "fintech"]),
    ("编程", ["code", "coding", "developer", "programming", "software"]),
    ("机器人", ["robot", "embodied", "manipulat"]),
    ("游戏", ["game", "gaming", "playground"]),
    ("音乐", ["music", "song", "audio generation"]),
    ("视频", ["video", "sora", "veo", "film"]),
    ("图像", ["image", "photo", "visual", "diffusion"]),
    ("语音", ["speech", "voice", "audio", "transcri"]),
    ("搜索", ["search", "retrieval", "rag"]),
    ("芯片", ["chip", "gpu", "tpu", "semiconductor", "nvidia"]),
    ("能源", ["energy", "power grid", "electric"]),
    ("数据中心", ["data center", "datacenter", "cloud infrastructure"]),
    ("安全", ["safety", "security", "alignment", "jailbreak", "privacy"]),
    ("政策", ["policy", "regulation", "law", "government", "congress", "act"]),
    ("开源", ["open source", "open-source", "open weight", "open-weight"]),
    ("智能体", ["agent", "agentic", "tool use"]),
    ("多模态", ["multimodal", "omni"]),
    ("推理", ["reasoning", "chain of thought"]),
    ("模型", ["model", "llm", "gpt", "claude", "gemini", "llama"]),
]

NOUN_GLOSS = [
    ("detector", "检测器"), ("benchmark", "基准"), ("dataset", "数据集"), ("framework", "框架"),
    ("assistant", "助手"), ("browser", "浏览器"), ("search", "搜索"), ("chip", "芯片"),
    ("robot", "机器人"), ("engine", "引擎"), ("platform", "平台"), ("suite", "套件"),
    ("api", "API"), ("agent", "智能体"), ("model", "模型"), ("models", "模型"),
]

CITY_WORDS = {"san francisco", "new york", "london", "tokyo", "beijing", "shanghai", "paris"}

PAPER_GLOSS = [
    ("reasoning", "推理"), ("agent", "智能体"), ("multimodal", "多模态"),
    ("diffusion", "扩散模型"), ("retrieval", "检索增强"), ("reinforcement", "强化学习"),
    ("fine-tun", "微调"), ("benchmark", "基准测试"), ("dataset", "数据集"),
    ("video", "视频"), ("image", "图像"), ("speech", "语音"), ("3d", "三维"),
    ("robot", "机器人"), ("protein", "蛋白质"), ("compress", "压缩"), ("quantiz", "量化"),
    ("llm", "大模型"), ("language model", "语言模型"), ("vision", "视觉"),
    ("embedding", "向量表示"), ("graph", "图结构"), ("code", "代码"), ("safety", "安全"),
]

TOPIC_CN = {
    "模型": "基础模型", "Agent": "智能体", "开源": "开源", "论文": "研究与论文",
    "融资": "资本动向", "产品": "产品落地", "视频": "视频生成", "图像": "图像生成",
    "语音": "语音", "芯片": "算力芯片", "安全": "安全与对齐", "推理": "推理能力",
    "多模态": "多模态", "动态": "行业动态",
}

MODEL_RE = re.compile(
    r"(GPT-?[\d.]+[a-zA-Z]*|Claude(?:\s+[\d.]+)?(?:\s+\w+)?|Gemini(?:\s+[\d.]+)?(?:\s+\w+)?|"
    r"Llama(?:\s+[\d.]+)?|Qwen[\d.]*|DeepSeek[\s-]?[VvRr]?[\d.]*|Sora(?:\s+\d)?|Veo(?:\s+\d)?|"
    r"Grok(?:\s+[\d.]+)?|Mistral[\s-]?\w*|o[1-4](?:-mini|-pro)?)")


def find_org(item):
    text = item.get("title", "") + " " + (item.get("repo") or "")
    for en, cn in ORGS:
        if re.search(r"\b" + re.escape(en) + r"\b", text, flags=re.I):
            return cn
    return None


def find_action(title):
    low = title.lower()
    for pattern, verb in ACTIONS:
        if re.search(pattern, low):
            return verb
    return "有新动态"


def find_models(title):
    found = []
    for match in MODEL_RE.finditer(title):
        name = match.group(1).strip()
        if name and name.lower() not in [f.lower() for f in found]:
            found.append(name)
    return found[:2]


SOURCE_ORG_CN = {
    "openai": "OpenAI", "googleai": "谷歌", "deepmind": "DeepMind", "metaai": "Meta",
    "hfblog": "Hugging Face", "qbitai": "量子位", "ithome": "IT之家", "arxiv": "arXiv",
    "hfpaper": "HF", "github": "GitHub", "hn": "Hacker News", "ph": "Product Hunt",
}


def scan_topics(item, limit=2):
    blob = (item.get("title", "") + " " + (item.get("excerpt") or item.get("summary") or "")[:240]).lower()
    hits = []
    for cn, keys in TOPIC_SCAN:
        if any(k in blob for k in keys):
            hits.append(cn)
    return hits[:limit]


def proper_noun(title):
    """提取标题里的产品/项目专名，并把中心词换成中文。"""
    for match in re.finditer(r"\b([A-Z][A-Za-z0-9]*(?:[ \-][A-Z][A-Za-z0-9]*){0,2})\b", title):
        phrase = match.group(1).strip()
        low = phrase.lower()
        if low in CITY_WORDS or low in {"the", "new", "ai", "a", "an"}:
            continue
        if match.start() == 0 and re.fullmatch(r"[A-Z][a-z]+", phrase):
            continue
        if len(phrase) < 3:
            continue
        phrase = phrase.rstrip(" .,:;")
        out = phrase
        for en, cn in NOUN_GLOSS:
            if re.search(r"\b" + en + r"\b", phrase, re.I):
                out = re.sub(r"\b" + en + r"\b", cn, phrase, flags=re.I)
                break
        return out
    return ""


def zh_summary(item, source):
    """生成一句中文摘要。kind: excerpt（中文原文摘录）/ machine（规则生成）。"""
    lang = item.get("lang")
    title = item.get("title", "")
    body = item.get("excerpt") or item.get("summary") or ""

    if lang == "zh":
        text = first_sentence(body, 96)
        if len(text) >= 12:
            return text, "excerpt"
        if len(text) >= 6:
            return f"{source['name']}报道：{text}。", "excerpt"
        topics = scan_topics(item) or [TOPIC_CN.get(t, t) for t in item.get("tags", [])[:2]
                                       if t not in ("动态",)]
        if topics:
            return f"{source['name']}报道，主题涉及{('、'.join(topics))}。", "machine"
        return f"{source['name']}有最新报道。", "machine"

    sid = source["id"]
    if sid in ("arxiv", "hfpaper"):
        paper_topics = [t for t in item.get("tags", []) if t not in ("融资", "产品", "开源", "动态")]
        translated = []
        for word in item.get("keywords") or []:
            low = str(word).lower()
            for en, cn in PAPER_GLOSS:
                if en in low and cn not in translated:
                    translated.append(cn)
                    break
        topics = translated[:2] or paper_topics[:2]
        prefix = "HF 今日论文" if sid == "hfpaper" else "arXiv 新论文"
        if topics:
            return f"{prefix}，方向涉及{('、'.join(topics))}。摘要见原文。", "machine"
        return f"{prefix}，摘要见原文。", "machine"

    if sid == "github":
        repo = item.get("repo") or title
        stars = item.get("heat", {}).get("stars") or 0
        topics = [TOPIC_CN.get(t, t) for t in item.get("tags", [])[:2] if t not in ("开源", "论文")]
        tail = f"，涉及{('、'.join(topics))}" if topics else ""
        growth = item.get("heat", {}).get("growth")
        grow = f"，七日内新增 {growth:,} 星" if growth and growth >= 20 else f"，当前 {stars:,} 星"
        return f"新开源项目 {repo}{grow}{tail}。", "machine"

    if sid == "ph":
        tagline = re.sub(r"[\s|,，]+$", "", body.replace("Discussion", "").replace("Link", "").strip())
        tagline = truncate(tagline, 70)
        return (f"Product Hunt 今日新品「{title}」" + (f"：{tagline}" if tagline else "。")), "machine"

    if sid == "hn":
        points = item.get("heat", {}).get("points") or 0
        comments = item.get("heat", {}).get("comments") or 0
        topics = [TOPIC_CN.get(t, t) for t in item.get("tags", [])[:2]]
        tail = f"，主题是{('、'.join(topics))}" if topics else ""
        return f"Hacker News 热帖，{points} 分、{comments} 条讨论{tail}。", "machine"

    org = SOURCE_ORG_CN.get(source["id"]) if source["group"] == "lab" else None
    org = org or find_org(item) or SOURCE_ORG_CN.get(source["id"], source["name"])
    action = find_action(title)
    if action == "有新动态":
        action = "发布新内容" if source["group"] in ("lab", "product") else "有新动态"
    models = find_models(title)
    topics = scan_topics(item) or [TOPIC_CN.get(t, t) for t in item.get("tags", [])[:2]
                                   if t not in ("产品", "模型", "动态")]
    subject = "、".join(models) if models else proper_noun(title)
    parts = [f"{org}{action}"]
    if subject:
        parts.append("：" + subject)
    if topics:
        parts.append("，主题涉及" + "、".join(topics))
    return "".join(parts) + "。", "machine"


# ------------------------------------------------------------------ 去重

def cluster(items):
    """同一事件合并：URL 相同或标题相似度 ≥ 0.7。"""
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    url_map, sigs = {}, []
    for idx, item in enumerate(items):
        u = norm_url(item["url"])
        if u:
            if u in url_map:
                union(url_map[u], idx)
            else:
                url_map[u] = idx
        sigs.append(tokens(item["title"]))

    for i in range(len(items)):
        if len(sigs[i]) < 3:
            continue
        for j in range(i + 1, len(items)):
            if len(sigs[j]) < 3:
                continue
            if jaccard(sigs[i], sigs[j]) >= 0.7:
                union(i, j)

    groups = {}
    for idx in range(len(items)):
        groups.setdefault(find(idx), []).append(idx)
    return list(groups.values())


def merge_groups(items):
    merged = []
    for idxs in cluster(items):
        members = [items[i] for i in idxs]
        members.sort(key=lambda x: (-x["weight"], x["published_ts"]))
        main = dict(members[0])
        related = [{"source": m["source"], "title": m["title"], "url": m["url"]}
                   for m in members[1:]]
        main["related"] = related
        main["also_reported"] = len(related)
        if related:
            main["score"] = main["score"] + min(2.5, 0.6 * len(related))
        merged.append(main)
    return merged


# ------------------------------------------------------------------ 打分

def score_item(item):
    heat = item.get("heat") or {}
    base = item["weight"] * 2.0
    bonus = 0.0
    if heat.get("points"):
        bonus += 0.7 * min(8.0, math.log1p(heat["points"]))
    if heat.get("upvotes"):
        bonus += 0.8 * math.log1p(heat["upvotes"])
    if heat.get("stars"):
        bonus += 0.55 * math.log1p(heat["stars"])
    if heat.get("growth"):
        bonus += 1.1 * math.log1p(heat["growth"])
    hours = max(0.0, (now_utc().timestamp() - item["published_ts"]) / 3600)
    decay = 0.5 ** (hours / 20)
    return round((base + bonus) * (0.55 + 0.45 * decay), 3)


# ------------------------------------------------------------------ 读取历史

def load_recent_days(limit=4):
    files = sorted(glob.glob(os.path.join(DATA_DIR, "*", "*.json")), reverse=True)
    days = []
    for path in files[:limit]:
        with open(path, "r", encoding="utf-8") as fh:
            days.append(json.load(fh))
    return days


def load_stars():
    if os.path.exists(STARS_FILE):
        try:
            with open(STARS_FILE, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except json.JSONDecodeError:
            return {}
    return {}


# ------------------------------------------------------------------ 主流程

def main():
    started = time.time()
    history = load_recent_days(4)
    today = today_local().isoformat()
    existing_today = next((d for d in history if d.get("date") == today), None)

    seen_urls, seen_sigs = set(), []
    for day in history:
        for item in day.get("items", []):
            if day.get("date") == today:
                continue
            seen_urls.add(norm_url(item.get("url", "")))
            seen_sigs.append(tokens(item.get("title", "")))

    star_state = load_stars()
    cutoff_date = (today_local() - timedelta(days=30)).isoformat()
    new_star_state = {k: v for k, v in star_state.items() if v.get("date", "") >= cutoff_date}
    raw_items, health = [], []

    for source in SOURCES:
        t0 = time.time()
        try:
            fetched = fetch_source(source)
            for raw in fetched:
                published = raw.get("published") or now_utc()
                if published.tzinfo is None:
                    published = published.replace(tzinfo=timezone.utc)
                max_age = source.get("max_age_hours", KEEP_HOURS)
                if (now_utc() - published).total_seconds() > max_age * 3600:
                    continue
                if norm_url(raw["url"]) in seen_urls:
                    continue
                sig = tokens(raw["title"])
                if any(jaccard(sig, old) >= 0.72 for old in seen_sigs if old):
                    continue
                tags = infer_tags(raw)
                if source["group"] == "paper":
                    tags = [t for t in tags if t not in ("融资", "产品", "开源")][:3] or ["论文"]
                item = {
                    "id": make_id(raw),
                    "title": raw["title"],
                    "url": raw["url"],
                    "source": source["name"],
                    "source_id": source["id"],
                    "group": source["group"],
                    "group_cn": source["group_cn"],
                    "type": source["type"],
                    "lang": raw.get("lang", "en"),
                    "tags": tags,
                    "published_at": published.astimezone(KUALA_LUMPUR).isoformat(),
                    "published_ts": published.timestamp(),
                    "weight": source["weight"],
                    "heat": dict(raw.get("heat") or {}),
                    "excerpt": truncate(raw.get("summary", ""), 320),
                }
                if raw.get("keywords"):
                    item["keywords"] = raw["keywords"]
                if raw.get("topics"):
                    item["topics"] = raw["topics"]
                if raw.get("repo"):
                    item["repo"] = raw["repo"]
                    stars = item["heat"].get("stars") or 0
                    prev = star_state.get(raw["repo"], {}).get("stars")
                    if prev is not None:
                        item["heat"]["growth"] = max(0, stars - prev)
                    new_star_state[raw["repo"]] = {"stars": stars, "date": today}
                if raw.get("discuss_url"):
                    item["discuss_url"] = raw["discuss_url"]
                summary, kind = zh_summary(item, source)
                item["summary_zh"] = summary
                item["summary_kind"] = kind
                item["score"] = score_item(item)
                raw_items.append(item)
            health.append({"id": source["id"], "name": source["name"], "ok": True,
                           "count": len(fetched), "seconds": round(time.time() - t0, 1)})
            print(f"[ok]   {source['name']:<16} {len(fetched):>2} 条  {time.time() - t0:.1f}s")
        except Exception as exc:  # noqa: BLE001
            health.append({"id": source["id"], "name": source["name"], "ok": False, "count": 0,
                           "error": f"{type(exc).__name__}: {exc}", "seconds": round(time.time() - t0, 1)})
            print(f"[fail] {source['name']:<16} {type(exc).__name__}: {exc}")
            traceback.print_exc(limit=1)

    # 同一天重跑时保留旧条目
    if existing_today:
        for item in existing_today.get("items", []):
            if norm_url(item.get("url", "")) in {norm_url(i["url"]) for i in raw_items}:
                continue
            item.setdefault("related", [])
            raw_items.append({**item, "weight": item.get("weight", 3),
                              "published_ts": item.get("published_ts") or 0})

    merged = merge_groups(raw_items)
    merged.sort(key=lambda x: -x["score"])

    # 单源上限 10 条，避免某个源刷屏
    capped, per_source = [], {}
    for item in merged:
        if per_source.get(item["source_id"], 0) >= 10:
            continue
        per_source[item["source_id"]] = per_source.get(item["source_id"], 0) + 1
        capped.append(item)

    # 分组保底配额，保证中文 / 论文 / 开源都有位置
    chosen, chosen_ids = [], set()
    for group, minimum in GROUP_MIN.items():
        for item in [x for x in capped if x["group"] == group][:minimum]:
            chosen.append(item)
            chosen_ids.add(item["id"])
    rest = [x for x in capped if x["id"] not in chosen_ids]
    merged = (chosen + rest)[:MAX_ITEMS]
    merged.sort(key=lambda x: -x["score"])

    def diversify(items, window=14, per_source=2):
        """前 window 条里每个来源最多 per_source 条，避免某个源霸屏。"""
        head, counts = [], {}
        for item in items:
            if len(head) >= window:
                break
            sid = item["source_id"]
            if counts.get(sid, 0) >= per_source:
                continue
            counts[sid] = counts.get(sid, 0) + 1
            head.append(item)
        chosen = {id(item) for item in head}
        return head + [item for item in items if id(item) not in chosen]

    merged = diversify(merged)

    # 今日精选：优先事件，分数前三且分组互不相同
    picks, groups_used = [], set()
    for item in [x for x in merged if x["type"] == "event"] + merged:
        if item["id"] in picks or item["group"] in groups_used:
            continue
        picks.append(item["id"])
        groups_used.add(item["group"])
        if len(picks) == 3:
            break

    for item in merged:
        item.pop("weight", None)
        item.pop("published_ts", None)

    # ---- 写当日文件
    month = today[:7]
    month_dir = os.path.join(DATA_DIR, month)
    os.makedirs(month_dir, exist_ok=True)
    day_payload = {
        "date": today,
        "generated_at": now_utc().astimezone(KUALA_LUMPUR).isoformat(timespec="seconds"),
        "count": len(merged),
        "picks": picks,
        "items": merged,
    }
    with open(os.path.join(month_dir, f"{today}.json"), "w", encoding="utf-8") as fh:
        json.dump(day_payload, fh, ensure_ascii=False, indent=1)

    # ---- 索引
    index = []
    for path in sorted(glob.glob(os.path.join(DATA_DIR, "*", "*.json")), reverse=True):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                day = json.load(fh)
            index.append({"date": day["date"], "count": day.get("count", len(day.get("items", []))),
                          "top": [i["title"] for i in day.get("items", [])[:3]]})
        except Exception:  # noqa: BLE001
            continue
    with open(os.path.join(DATA_DIR, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)

    with open(os.path.join(DATA_DIR, "_health.json"), "w", encoding="utf-8") as fh:
        json.dump({"generated_at": day_payload["generated_at"], "sources": health}, fh,
                  ensure_ascii=False, indent=1)

    with open(STARS_FILE, "w", encoding="utf-8") as fh:
        json.dump(new_star_state, fh, ensure_ascii=False, indent=1)

    # ---- latest.json（供外部复用）
    with open(os.path.join(ROOT, "latest.json"), "w", encoding="utf-8") as fh:
        json.dump(day_payload, fh, ensure_ascii=False, indent=1)

    # ---- feed.xml
    write_feed(merged)

    # ---- 前端嵌入数据
    os.makedirs(ASSETS_DIR, exist_ok=True)
    days_for_archive = []
    for path in sorted(glob.glob(os.path.join(DATA_DIR, "*", "*.json")), reverse=True)[:30]:
        with open(path, "r", encoding="utf-8") as fh:
            days_for_archive.append(json.load(fh))
    with open(os.path.join(ASSETS_DIR, "data-today.js"), "w", encoding="utf-8") as fh:
        fh.write("window.RADAR_TODAY = ")
        json.dump(day_payload, fh, ensure_ascii=False)
        fh.write(";\nwindow.RADAR_INDEX = ")
        json.dump(index, fh, ensure_ascii=False)
        fh.write(";\nwindow.RADAR_HEALTH = ")
        json.dump({"generated_at": day_payload["generated_at"], "sources": health}, fh,
                  ensure_ascii=False)
        fh.write(";\n")
    with open(os.path.join(ASSETS_DIR, "data-archive.js"), "w", encoding="utf-8") as fh:
        fh.write("window.RADAR_ARCHIVE = ")
        json.dump(days_for_archive, fh, ensure_ascii=False)
        fh.write(";\n")

    ok = sum(1 for h in health if h["ok"])
    print(f"\n完成：{ok}/{len(SOURCES)} 个源成功，合并后 {len(merged)} 条，用时 {time.time() - started:.1f}s")
    print(f"输出：data/{month}/{today}.json")
    if ok < len(SOURCES):
        print("警告：有源抓取失败，见 data/_health.json")


def write_feed(items):
    now = now_utc().astimezone(KUALA_LUMPUR)
    entries = []
    for item in sorted(items, key=lambda x: x.get("published_at", ""), reverse=True)[:50]:
        entries.append(
            "  <item>\n"
            f"    <title>{escape(item['title'])}</title>\n"
            f"    <link>{escape(item['url'])}</link>\n"
            f"    <guid isPermaLink=\"false\">{item['id']}</guid>\n"
            f"    <pubDate>{item.get('published_at', '')}</pubDate>\n"
            f"    <description>{escape(item.get('summary_zh', ''))}</description>\n"
            f"    <category>{escape(item.get('source', ''))}</category>\n"
            "  </item>"
        )
    xml = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<rss version=\"2.0\">\n<channel>\n"
        "  <title>AI Radar</title>\n"
        "  <link>https://example.github.io/ai-radar/</link>\n"
        "  <description>每日 AI 事件与项目聚合</description>\n"
        "  <language>zh-cn</language>\n"
        f"  <lastBuildDate>{now.strftime('%a, %d %b %Y %H:%M:%S %z')}</lastBuildDate>\n"
        + "\n".join(entries) + "\n</channel>\n</rss>\n"
    )
    with open(os.path.join(ROOT, "feed.xml"), "w", encoding="utf-8") as fh:
        fh.write(xml)


if __name__ == "__main__":
    main()
