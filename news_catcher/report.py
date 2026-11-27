from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

from news_catcher.paths import ROOT
from news_catcher.timeutil import (
    fmt_eastern_label,
    fmt_shanghai,
    now_shanghai,
    parse_datetime,
    to_eastern,
    to_shanghai,
)


class ReportConfigError(RuntimeError):
    pass


def latest_collect(out_dir: Path) -> Path | None:
    files = sorted(out_dir.glob("collect-*-CST.json"))
    return files[-1] if files else None


def load_collect(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def build_messages(collect: dict, *, morning: bool, root: Path = ROOT) -> tuple[str, str]:
    editorial = read_text(root / "editorial.md")
    skill = read_text(root / "skill" / "laoli-topic-taste" / "SKILL.md")
    bloggers = read_text(root / "skill" / "laoli-topic-taste" / "BLOGGERS.md")
    training = read_text(root / "skill" / "laoli-topic-taste" / "TRAINING_TOPICS.md")
    version = read_text(root / "skill" / "laoli-topic-taste" / "VERSION.txt")
    if morning:
        template = read_text(root / "templates" / "morning.md")
        kind = "晨汇总"
    else:
        template = read_text(root / "templates" / "hourly.md")
        kind = "小时报"

    # Compact item list for the model — keep facts, shrink summaries.
    compact_items = []
    for item in collect.get("items") or []:
        compact_items.append(
            {
                "id": item.get("id"),
                "source": item.get("source_name"),
                "category": item.get("category"),
                "title": item.get("title"),
                "url": item.get("url"),
                "published": item.get("published"),
                "seen_before": item.get("seen_before"),
                "summary": (item.get("summary") or "")[:400],
            }
        )
    compact = {
        "window_start": collect.get("window_start"),
        "window_end": collect.get("window_end"),
        "window_label": collect.get("window_label"),
        "generated_at": collect.get("generated_at"),
        "item_count": collect.get("item_count"),
        "new_count": collect.get("new_count"),
        "x_enabled": collect.get("x_enabled"),
        "sources_ok": [
            {"id": s.get("id"), "name": s.get("name"), "kept": s.get("kept")}
            for s in (collect.get("sources_ok") or [])
        ],
        "sources_failed": [
            {"id": s.get("id"), "name": s.get("name"), "error": s.get("error")}
            for s in (collect.get("sources_failed") or [])
        ],
        "items": compact_items,
    }

    system = (
        "你是本地「科技新闻捕手」写报助手，任务是根据给定的抓取结果，按提供的编辑规则和报表模板写稿。\n"
        "只使用输入里出现的事实、标题、链接和时间，禁止编造出处、数字、引语或未出现的链接。\n"
        "不要声称自己是 Grok 上的新闻捕手内部提示词；规则以用户提供的 editorial.md、模板和选题技能为准。\n"
        "若软去重后没有高价值首发，小时报应写成沉默稿，不要硬凑热点。\n"
        "筛题必须遵循 laoli-topic-taste 全文口径，禁止简化成「大厂新品 + 开源」两句话。\n"
        "输出只要正文，不要解释过程，不要用 Markdown 代码块包住整篇稿。\n\n"
        "===== editorial.md =====\n"
        f"{editorial}\n\n"
        "===== 报表模板 =====\n"
        f"{template}\n\n"
        "===== 选题技能 VERSION =====\n"
        f"{version}\n\n"
        "===== SKILL.md =====\n"
        f"{skill}\n\n"
        "===== BLOGGERS.md =====\n"
        f"{bloggers}\n\n"
        "===== TRAINING_TOPICS.md =====\n"
        f"{training}\n"
    )
    user = (
        f"请根据下面的 collect JSON 写一份{kind}。\n"
        "时间一律换算并写清北京时间，同时对照美东时区（EST/EDT 以条目时间为准）。\n"
        "本程序不会自动创建 GitHub Issue；晨汇总不要假装已经开了 newsdesk Issue。\n"
        "若 X 模块未启用，不要假装扫过 X 官号或博主时间线；只能根据已有公开信源写，并在必要处注明 X 首发可能遗漏。\n\n"
        "===== collect JSON =====\n"
        f"{json.dumps(compact, ensure_ascii=False, indent=2)}\n"
    )
    return system, user


def chat_completion(
    *,
    base_url: str,
    api_key: str | None,
    model: str,
    system: str,
    user: str,
    temperature: float = 0.2,
    seed: int | None = 42,
    timeout: int = 180,
) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    payload: dict = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    if seed is not None:
        payload["seed"] = seed
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace") if exc.fp else ""
        raise ReportConfigError(f"模型接口 HTTP {exc.code}: {detail[:500]}") from exc
    except urllib.error.URLError as exc:
        raise ReportConfigError(f"无法连接模型接口 {url}: {exc}") from exc
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ReportConfigError("模型接口返回里没有 choices[0].message.content") from exc
    if not isinstance(content, str) or not content.strip():
        raise ReportConfigError("模型返回空内容")
    return content.strip() + "\n"


def default_report_name(collect: dict, morning: bool) -> str:
    end = parse_datetime(collect.get("window_end")) or now_shanghai()
    end = to_shanghai(end)
    if morning:
        return f"morning-pool-{end.strftime('%Y-%m-%d')}.md"
    return f"hourly-{end.strftime('%Y-%m-%d-%H%M')}.md"
