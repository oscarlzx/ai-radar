# AI Radar

一个自用的 AI 信息聚合站：每天 08:00（UTC+8）自动抓取 12 个公开信源，去重合并、按热度排序、生成一句中文摘要，输出为纯静态页面，托管在 GitHub Pages。

- 线上地址：`https://<你的用户名>.github.io/ai-radar/`（部署后填写）
- 数据格式：`data/YYYY-MM/YYYY-MM-DD.json`（按日归档）+ `data/index.json`（日期索引）
- 订阅：`feed.xml`（RSS，最新 50 条）、`latest.json`（最新一天全量）

## 目录

```
fetch.py                  抓取 → 规范化 → 去重 → 打分 → 写数据
render.py                 读数据生成 index / archive / tags
sources.py                12 个信源的定义与解析器
common.py                 HTTP、RSS/Atom 解析、时间与文本清洗
templates/base.html       页面骨架
assets/style.css          样式（深色默认，可切亮色）
assets/app.js             筛选、搜索、已读、收藏、详情浮层、手动添加
assets/data-*.js          构建时注入页面的数据（避免 file:// 的跨域限制）
data/                     按日 JSON、健康状态、GitHub 星标快照
.github/workflows/daily.yml  每天 00:00 UTC 自动跑
```

## 本地运行

```bash
python fetch.py     # 抓取当天数据
python render.py    # 生成三个页面
python -m http.server 8010   # 打开 http://127.0.0.1:8010
```

只依赖 Python 3.11+ 标准库，无第三方包。

## 信源

| 分组 | 信源 | 方式 |
|---|---|---|
| 官方 | OpenAI、Google AI、DeepMind、Meta Engineering、Hugging Face | RSS |
| 中文 | 量子位、IT之家（AI 关键词过滤） | RSS + 正文页补全 |
| 社区 | Hacker News | Algolia API |
| 产品 | Product Hunt | RSS + AI 过滤 |
| 论文 | arXiv（cs.AI / cs.CL / cs.LG）、HF Daily Papers | API |
| 开源 | GitHub 新建高星仓库 | Search API |

已知限制：Anthropic 官方 RSS 返回 404、Reddit JSON 需 OAuth、X/Twitter 无免费抓取，均未纳入；X 上的好内容可以用首页底部的「手动添加」自行补录（只存本机浏览器）。

## 处理规则

- **去重**：URL 相同合并；标题归一化后 Jaccard ≥ 0.7 视为同一事件，主条目取权重最高且最早者，其余折叠为「另有 N 家报道」。
- **排序**：来源权重 ×2 + 热度加分（HN 点数 / PH 票数 / star 增速），按 20 小时半衰做时间衰减；前 14 条每个来源最多 2 条。
- **配额**：官方 8、中文 10、社区 8、产品 5、论文 8、开源 8，合计不足 60 时按分数补足。
- **摘要**：中文源取正文首句（导语太短会抓文章页 meta/首段补全）；英文源用规则生成，页面明确标注「机器摘要」，详情里保留原文摘录。

## 部署

1. 建公开仓库 `ai-radar`，把本目录推到 `main`。
2. Settings → Pages → Source 选 `Deploy from a branch`，分支 `main`、目录 `/ (root)`。
3. Actions 里手动跑一次 `daily`，确认数据和页面被提交。
4. 次日照常验证 08:00 自动更新。

`.nojekyll` 已就位，避免 Pages 的 Jekyll 处理 `data/` 目录。

## 后续可做

- 接大模型把「机器摘要」换成真正的翻译与要点。
- 周报页、标签趋势、公开仓美化。
- 用 RSSHub 兜底 X/Twitter。

内容版权归各来源所有，本站只做个人聚合与索引。
