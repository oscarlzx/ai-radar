# -*- coding: utf-8 -*-
"""把 data/ 里的 JSON 渲染成静态页面：index.html / archive.html / tags.html。"""
import glob
import json
import os
from datetime import datetime

import sources as src

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
TEMPLATE = os.path.join(ROOT, "templates", "base.html")

WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
GROUP_CN = {"lab": "官方", "cn": "中文", "community": "社区", "product": "产品",
            "paper": "论文", "oss": "开源", "local": "本地"}


def load_days():
    days = []
    for path in sorted(glob.glob(os.path.join(DATA_DIR, "*", "*.json")), reverse=True):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                days.append(json.load(fh))
        except Exception:  # noqa: BLE001
            continue
    return days


def load_json(name, default):
    path = os.path.join(DATA_DIR, name)
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def cn_date(iso):
    dt = datetime.fromisoformat(iso)
    return f"{dt.year}年{dt.month}月{dt.day}日 · {WEEKDAYS[dt.weekday()]}"


def source_options():
    seen, names = set(), []
    for source in src.SOURCES:
        if source["name"] in seen:
            continue
        seen.add(source["name"])
        names.append(source["name"])
    return names


def health_block(health):
    if not health:
        return ""
    rows = []
    for entry in health.get("sources", []):
        state = "正常" if entry.get("ok") else "失败"
        cls = "ok" if entry.get("ok") else "bad"
        detail = f"{entry.get('count', 0)} 条" if entry.get("ok") else (entry.get("error") or "未知错误")
        rows.append(
            f'<li><span class="dot {cls}"></span><b>{entry["name"]}</b>'
            f'<span class="muted">{state} · {detail}</span></li>'
        )
    updated = health.get("generated_at", "")[:16].replace("T", " ")
    return (
        '<details class="health"><summary>信源健康状态 · 更新于 ' + updated + '</summary><ul>'
        + "".join(rows) + "</ul></details>"
    )


def page_shell(title, page, body, health=None):
    with open(TEMPLATE, "r", encoding="utf-8") as fh:
        template = fh.read()
    return (template
            .replace("{{TITLE}}", title)
            .replace("{{PAGE}}", page)
            .replace("{{BODY}}", body)
            .replace("{{HEALTH}}", health_block(health or {})))


def build_index(today, index, health):
    date_cn = cn_date(today["date"])
    sources = source_options()
    options = "".join(f'<option value="{name}">{name}</option>' for name in sources)
    body = f"""
<main class="wrap" id="main">
  <section class="intro">
    <p class="kicker">{date_cn}</p>
    <h1>今天值得看的 AI 动态</h1>
    <p class="sub"><span id="statLine">{today['count']} 条 · {len(sources)} 个信源 · 每日 08:00 自动更新</span></p>
  </section>

  <section class="toolbar">
    <div class="search">
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path></svg>
      <input id="q" type="search" placeholder="搜索标题、摘要、标签（按 / 聚焦）" autocomplete="off">
      <kbd>/</kbd>
    </div>
    <div class="filters">
      <div class="seg" id="typeSeg" role="tablist">
        <button class="active" data-type="all">全部</button>
        <button data-type="event">事件</button>
        <button data-type="project">项目</button>
      </div>
      <select id="sourceSel" aria-label="来源筛选"><option value="all">全部来源</option>{options}<option value="本地">本地添加</option></select>
      <select id="sortSel" aria-label="排序"><option value="score">推荐排序</option><option value="time">最新优先</option></select>
    </div>
  </section>

  <section class="picks" id="picks" aria-label="今日精选"></section>

  <section class="stream" id="stream" aria-label="条目列表"></section>
  <p class="empty" id="empty" hidden>没有匹配的条目，换个关键词或筛选试试。</p>

  <section class="manual">
    <form id="manualForm">
      <label for="manualUrl">手动添加一条</label>
      <div class="manual-row">
        <input id="manualUrl" type="url" placeholder="粘贴链接，回车保存" required>
        <button type="submit">添加</button>
      </div>
      <p class="hint">只存在这台电脑的浏览器里，不会上传，也不会进归档。</p>
    </form>
  </section>
</main>
"""
    return page_shell(f"AI Radar · {today['date']}", "index", body, health)


def build_archive(days, health):
    total = len(days)
    body = f"""
<main class="wrap" id="main">
  <section class="intro">
    <p class="kicker">全部历史</p>
    <h1>归档</h1>
    <p class="sub"><span id="archiveStat">{total} 天</span> · 按日期回看每天的完整列表</p>
  </section>
  <div class="archive-layout">
    <aside class="date-rail" id="dates" aria-label="日期列表"></aside>
    <section class="archive-main">
      <div class="toolbar slim">
        <div class="search">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path></svg>
          <input id="q" type="search" placeholder="在这一天里搜索" autocomplete="off">
        </div>
      </div>
      <h2 class="day-title" id="dayTitle">选择日期</h2>
      <section class="stream" id="stream"></section>
      <p class="empty" id="empty" hidden>这一天没有条目。</p>
    </section>
  </div>
</main>
"""
    return page_shell("AI Radar · 归档", "archive", body, health)


def build_tags(health):
    body = """
<main class="wrap" id="main">
  <section class="intro">
    <p class="kicker">按主题浏览</p>
    <h1>标签</h1>
    <p class="sub">近 30 天出现过的主题，点一个看相关条目</p>
  </section>
  <section class="tag-cloud" id="cloud"></section>
  <h2 class="day-title" id="tagTitle" hidden></h2>
  <section class="stream" id="stream"></section>
  <p class="empty" id="empty" hidden>这个标签下暂时没有条目。</p>
</main>
"""
    return page_shell("AI Radar · 标签", "tags", body, health)


def main():
    days = load_days()
    if not days:
        raise SystemExit("data 目录里还没有数据，先跑 fetch.py")
    index = load_json("index.json", [])
    health = load_json("_health.json", {})
    today = days[0]

    pages = {
        "index.html": build_index(today, index, health),
        "archive.html": build_archive(days, health),
        "tags.html": build_tags(health),
    }
    for name, html in pages.items():
        with open(os.path.join(ROOT, name), "w", encoding="utf-8") as fh:
            fh.write(html)
        print(f"写入 {name}  {len(html) / 1024:.0f} KB")

    print(f"完成：{today['date']} · {today['count']} 条 · 归档 {len(days)} 天")


if __name__ == "__main__":
    main()

