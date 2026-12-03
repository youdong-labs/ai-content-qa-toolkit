# AI Content QA Toolkit / AI 内容生产质检双件套

Two small, dependency-free Python tools we use as build-time gates for
LLM-generated narrative content (text games, interactive fiction, dialogue
tables). Born in production: hundreds of model-generated events had to be
checked before they were allowed into a game build.

两个零依赖的 Python 小工具，是我们给 LLM 生成的叙事内容（文字游戏、互动小说、
对话表）设的构建期质检闸口：内容不过检，进不了游戏包。

## Tools / 工具

### 1. `tools/deai_check.py` — AI-flavour detector / 去 AI 味机检

Scans Chinese text for the fingerprints of unedited model output:

- **HARD** (exit 1): stock "style" phrases （命运的齿轮、深邃的眼眸、综上所述…)
  and your own banned words (brand names, IP names, project blacklists).
- **FLAG** (review list): common AI tells （在这一刻、缓缓地、一抹…), repeated
  openings across entries, and near-duplicate bodies (4-gram Jaccard > 0.6) —
  the "every event reads the same" problem, caught mechanically.

### 2. `tools/validate_events.py` — event-table validator / 事件表校验器

Structural gate for narrative event tables. Everything project-specific is
in one JSON config (attributes, stages, categories, flag vocabulary, text
length windows, per-stage fallback quota):

- field schema & unknown-field rejection, id uniqueness
- title/body/option-result length windows
- attribute keys & numeric effect deltas, flag vocabulary
- predecessor-chain integrity (`cond_prev` must exist)
- **fallback quota**: each stage needs enough *unconditional* events, so the
  runtime event pool can never run dry mid-game

## Quick start / 快速开始

```bash
# validator against the fictional sample (passes)
python3 tools/validate_events.py examples/sample_events.json \
    --config examples/validator_config.json

# AI-flavour check (passes; try examples/bad_events.json to see it fail)
python3 tools/deai_check.py examples/sample_events.json \
    --banned examples/banned_words.txt

# both tools exit 1 on failure, so they drop straight into CI / pre-build hooks
```

Requires Python 3.10+. No third-party dependencies.

## Event format / 事件格式

See `examples/sample_events.json` (a tiny fictional star-freighter story —
no real project content). The shape:

```json
{"id": 101, "title": "...", "body": "...", "stage": "cruise",
 "category": "trade", "once": false, "cooldown": 0,
 "cond": "", "cond_prev": null,
 "effects": {"funds": -20}, "flags_add": ["met_trader"],
 "options": [{"text": "...", "result": "...",
              "effects": {"morale": 5}, "flags_add": []}]}
```

Adapt the config, not the code: your attributes, stages, categories and
flag vocabulary go into your own `validator_config.json`.

## Why / 为什么做这个

LLM batch generation fails in predictable ways: stock phrases everywhere,
templated sentence shapes, duplicated bodies, broken flag references, and
event pools that quietly run dry in late stages. Human review does not
scale to thousands of entries; these two gates catch the mechanical 90%
before a human reads a single line.

大模型批量生成内容的翻车方式高度可预测：套话、模板句式、正文雷同、旗标引用
断裂、后期阶段事件池悄悄见底。几千条内容靠人肉审不过来，这两道闸先把机械层
的九成问题拦下来，人再去看剩下的。

## License

MIT
