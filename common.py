# -*- coding: utf-8 -*-
"""公共抓取工具：HTTP、RSS/Atom 解析、时间与文本清洗。只用标准库。"""
import gzip
import html
import io
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
KUALA_LUMPUR = timezone(timedelta(hours=8))


def http_get(url, timeout=30, retries=2, headers=None):
    """GET 一个 URL，返回解码后的文本。失败抛异常。"""
    hdrs = {
        "User-Agent": UA,
        "Accept": "application/rss+xml, application/atom+xml, application/json, text/xml, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "identity",
    }
    if headers:
        hdrs.update(headers)
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                encoding = resp.headers.get("Content-Encoding", "")
                if encoding == "gzip":
                    raw = gzip.decompress(raw)
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise last


def http_json(url, **kwargs):
    return json.loads(http_get(url, **kwargs))


def strip_html(text):
    """去标签、解实体、压空白。"""
    if not text:
        return ""
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    text = text.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip()


def truncate(text, limit):
    """按字符截断：硬标点（句号类）保留并结束，软标点（逗号类）补省略号。"""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for mark in ("。", "！", "？", ". ", "! ", "? "):
        pos = cut.rfind(mark)
        if pos >= limit * 0.5:
            return cut[: pos + len(mark)].strip()
    for mark in ("；", ";", "，"):
        pos = cut.rfind(mark)
        if pos >= limit * 0.55:
            return cut[:pos].rstrip() + "…"
    return cut.rstrip() + "…"


def first_sentence(text, limit=110):
    text = (text or "").strip()
    if not text:
        return ""
    match = re.search(r"[。！？!?]\s*", text)
    if match and match.end() >= 24:
        return truncate(text[: match.end()].strip(), limit)
    match = re.search(r"(?<=[a-z0-9)])\.\s+", text)
    if match and match.end() >= 40:
        return truncate(text[: match.end()].strip(), limit)
    return truncate(text, limit)


def parse_date(value):
    """尽量把各种时间字符串解析成 aware datetime（UTC）。"""
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    value = str(value).strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt:
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        pass
    cleaned = value.replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.fromisoformat(cleaned) if fmt is None else datetime.strptime(cleaned, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def local_name(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(node, names):
    for child in list(node):
        if local_name(child.tag) in names:
            if child.text and child.text.strip():
                return child.text.strip()
            # Atom link 用 href 属性
            href = child.attrib.get("href")
            if href:
                return href.strip()
    return ""


def _sanitize_xml(text):
    """修掉常见的不合法 XML：控制字符、裸 & 符号。"""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return re.sub(r"&(?!(?:#\d+|#x[0-9a-fA-F]+|\w+);)", "&amp;", text)


def parse_feed(xml_text):
    """解析 RSS 2.0 / Atom，返回 [{title,url,summary,published}]。解析失败会先清洗再试。"""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        root = ET.fromstring(_sanitize_xml(xml_text))
    is_atom = local_name(root.tag) == "feed"
    entries = []
    containers = [n for n in root.iter() if local_name(n.tag) in (("entry") if is_atom else ("item", "entry"))]
    for node in containers:
        title = strip_html(_child_text(node, {"title"}))
        url = _child_text(node, {"link", "guid", "id"})
        if url and not url.startswith("http"):
            for child in list(node):
                if local_name(child.tag) == "link" and child.attrib.get("href"):
                    url = child.attrib["href"].strip()
                    break
        summary = strip_html(_child_text(node, {"description", "summary", "content", "encoded"}))
        published = parse_date(_child_text(node, {"pubdate", "published", "updated", "date", "created"}))
        if title:
            entries.append({"title": title, "url": url, "summary": summary, "published": published})
    return entries


def now_utc():
    return datetime.now(timezone.utc)


def today_local():
    return now_utc().astimezone(KUALA_LUMPUR).date()
