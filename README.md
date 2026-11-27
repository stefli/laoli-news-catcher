# 科技新闻捕手（本地可运行版）

把 Grok Bot 上「新闻捕手」的**小时报 / 晨汇总口径**尽量搬到你自己的 Windows 电脑上：定时抓取公开互联网科技信源，先得到去重后的原始汇总，再按需用本机模型写成接近现有栏目的日报。

本程序**不依赖 Grok Bot**，也不自动创建 `stefli/newsdesk` Issue。它不是新闻捕手 agent 的完整复制，差别见下文。

## 环境要求

- Python 3.10 或更高（3.11+ 更稳），Windows / Linux / macOS 均可
- 能访问外网（RSS/Atom）
- 写报才需要本机 OpenAI 兼容接口（例如 Magpie）；**抓取不需要任何 API key**

时区固定按 **Asia/Shanghai（北京时间）** 显示，并对照美东 `America/New_York`（EST/EDT 自动切换）。

## 在 Windows 上安装

1. 把整个 `laoli-news-catcher` 文件夹拷到本机，例如 `C:\Users\<YOU>\laoli-news-catcher`。
2. 打开「终端」或 PowerShell，进入该目录：

```powershell
cd C:\Users\<YOU>\laoli-news-catcher
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

如果系统只有 `python` 命令，把上面的 `py -3` 改成 `python`。

建议在系统环境里打开 UTF-8，避免中文乱码：

```powershell
$env:PYTHONUTF8 = "1"
```

Linux / macOS 同样是 `python3 -m venv .venv`，然后 `source .venv/bin/activate`。

## 两种模式

### 1. collect：只抓取（无需 API key）

```powershell
python catcher.py collect
```

默认抓近 **24 小时**（可用 `--hours 12` 改成 12 小时）。它会：

- 读取 `sources.yaml` 里默认启用的官方 RSS/Atom、GitHub Releases Atom、Product Hunt 公开 feed 等
- 按时间窗过滤、按 URL/GUID 去重，并对照 `data/seen.jsonl` 标记「已见」
- 写出结构化 JSON 和可读 Markdown 原始汇总（**还不是小时报**）

示例输出：

- `data/out/collect-YYYYMMDD-HHMM-CST.json`
- `data/out/collect-YYYYMMDD-HHMM-CST.md`

`data/` 已加入 `.gitignore`，不要把缓存和密钥提交到 git。

常用参数：

```powershell
python catcher.py collect --hours 12
python catcher.py collect --include-undated
python catcher.py collect --no-x
```

### 2. report：根据 collect 结果写报（需要本机模型接口）

先复制环境变量模板：

```powershell
copy .env.example .env
```

用文本编辑器填写 `.env`（不要把真实密钥发到聊天或写进仓库）：

```
OPENAI_BASE_URL=http://127.0.0.1:8787/v1
OPENAI_API_KEY=sk-local
OPENAI_MODEL=你的本地模型名
OPENAI_TEMPERATURE=0.2
OPENAI_SEED=42
```

本机 Magpie 只要提供 OpenAI 兼容的 `/v1/chat/completions` 即可。端口以你本机为准，常见是 `http://127.0.0.1:8787/v1`，也有人是别的本地端口。模型名必须写成 Magpie / 本地服务里实际存在的名字。

然后：

```powershell
python catcher.py report
python catcher.py report --morning
```

- 默认写【科技新闻小时报】
- `--morning` 写《可选评测/分享 · 可加池晨汇总》，会按选题技能标可加池/可开做建议，但**不会**自动建 GitHub Issue
- 若未配置 `OPENAI_BASE_URL` 和 `OPENAI_MODEL`，程序会拒绝写报，并提示你先跑 `collect`
- 若还没有 collect 结果，同样会拒绝并告诉你先抓取

写完后务必按下面的复核清单看一遍，不要把模型稿直接当已发布稿。

## 可选：官方 X API

现有 Grok 新闻捕手大量依赖 X 首发（官号、博主实测、Techmeme/路透转帖）。本程序把 X 做成**可选模块**：只有你在 `.env` 里提供官方 API 的 `X_BEARER_TOKEN` 时才会去拉 `sources.yaml` 里的 `x_accounts`（来自 `BLOGGERS.md` 里有明确 handle 的账号）。

- 不提供 token 时，collect 照常跑公开 RSS，只是会漏掉大量 X 首发
- 不使用 Nitter、匿名镜像、登录墙绕过或非官方下载器
- 你需要自己在 X 开发者平台申请 API，并承担配额与费用；本程序不会代你申请

## 如何保证输出尽量一致

完全「和 Grok 捕手每次一字不差」做不到，因为执行环境、可见信源和模型都不同。下面这些锁定项是为了让**同一台机器、同一份规则**尽量稳定，而不是每次换一套口味。

1. **锁定选题技能 git SHA**  
   程序内置并随包分发的 `skill/laoli-topic-taste/` 来自 `b4f31790450e7427f8533c27dc079e93f2920f0f`（`b4f3179`，2026-11-10 06:18 +0800）。筛题必须读 `SKILL.md`、`BLOGGERS.md`、`TRAINING_TOPICS.md` 全文，**禁止**简化成「大厂新品 + 有价值开源」两句话。升级技能时先记下新旧 SHA，再替换 `skill/laoli-topic-taste/` 并改 `news_catcher/__init__.py` 里的 `__topic_taste_sha__`。

2. **锁定信源清单**  
   只以 `sources.yaml` 为准。默认启用的源都经过可读性验证；打不开的源只出现在 `notes_disabled`，不要靠不稳定抓虫补上。增删信源时留下日期和原因，必要时对 `sources.yaml` 做一次文件哈希备份。

3. **锁定报表模板和编辑规则**  
   写报只使用 `editorial.md` + `templates/hourly.md` / `templates/morning.md`。不要另写一套栏目名。本地规则整理自可见样例和选题技能，**不是**对 Grok 捕手隐藏提示词的还原。

4. **锁定本地模型接口**  
   在 `.env` 里固定 `OPENAI_BASE_URL`、`OPENAI_MODEL`、`OPENAI_TEMPERATURE=0.2`、`OPENAI_SEED=42`（若后端支持 seed）。换模型要当作口径变更记录下来。不要为了「写得更漂亮」随便改温度。

5. **去重缓存**  
   `data/seen.jsonl` 记住已经出现过的条目，减轻把旧闻当新发。换机器时把 `data/` 一起拷走，否则会失去去重历史。

6. **写报后复核清单（发布前必做）**
   - 每条关键事实都有出处链接，链接能打开，且不是模型编造的。
   - 时间是北京时间，并对照美东；没有把时间窗外的旧闻写成「刚刚发布」。
   - 没有把计划、讨论、传闻写成已经落地；没有把非官方数字写成官方原话。
   - 对照 collect JSON：标题、日期、链接、关键数字都能在原始条目里找到。
   - 无高信号时允许沉默，没有为了填满五个栏目而注水。
   - 筛题仍按 topic-taste，而不是「大厂 + 开源」两句话；国内用不上或无订阅的产品已标旁观，没有写「我跑通了」。
   - 未启用 X 时，没有假装扫过 X 官号或博主时间线。
   - 晨汇总没有假装已经开了 newsdesk Issue。

## 和现有 Grok 新闻捕手的差距（请预期）

- **X 首发是最大缺口。** 没有官方 X API 时，会漏掉大量官号原帖、博主实测、以及样例里常见的「Techmeme/路透先在 X 放大」。Anthropic、xAI、Cursor、DeepSeek/月之/智谱官网目前也没有可用的官方 RSS，这些公司的很多首发在 Grok 捕手里是靠 X 发现的。
- **路透等部分通讯社 RSS 当前不可用**（验证时 401/403 或 SSL 失败），默认未启用。小时报样例经常引路透，本地只能从 Techmeme、其他媒体或官博间接看到。
- **筛题口味**可以靠锁定的 `laoli-topic-taste` 接近，但历史点名、选题池状态、已成片目录、newsdesk 私有 Issue 不会自动同步，所以「今日优先」不会和捕手上午那版完全一样。
- **文风**取决于本地模型。模板和 editorial 能约束栏目、时间、出处和不复读，但段落节奏、补漏判断、一眼续的老练程度，通常仍弱于 Grok 捕手。
- **不写 GitHub Issue，不派工坊，不加池。** newsdesk 仍只是 Issues + 日结，不是本程序的一部分。
- **新开源「首发仓库」发现能力有限。** 默认只盯一份策展过的 GitHub Releases Atom，不会全网搜索新仓库。

把技能和本程序一起交给 Cursor、本机 Codex 或 WorkBuddy，可以对齐流程；效果不会自动一样，还取决于当时的模型、素材和复核。

## 目录说明

```
laoli-news-catcher/
  catcher.py                  入口：python catcher.py collect|report
  sources.yaml                可维护的公开信源清单
  editorial.md                本地写报编辑规则
  templates/                  小时报 / 晨汇总模板
  skill/laoli-topic-taste/    锁定 SHA 的选题技能全文
  .env.example                环境变量模板（无真实密钥）
  requirements.txt            硬性依赖（目前仅 tzdata）
  data/                       运行时缓存与输出（不入库）
```

## 许可

供所有者本人在本机使用的工作流。不要把 `.env`、token 或 `data/` 里的私有缓存发到公开仓库。
