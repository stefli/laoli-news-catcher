from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from news_catcher import __topic_taste_sha__, __version__
from news_catcher.cache import append_seen, load_seen
from news_catcher.collect import (
    collect_feeds,
    collect_x,
    default_window,
    load_config,
    write_outputs,
)
from news_catcher.envload import env, load_dotenv
from news_catcher.paths import ROOT, resolve_under_root
from news_catcher.report import (
    ReportConfigError,
    build_messages,
    chat_completion,
    default_report_name,
    latest_collect,
    load_collect,
)
from news_catcher.timeutil import now_shanghai, parse_datetime


def _configure_stdio() -> None:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="catcher.py",
        description="本地科技新闻捕手：抓取公开信源，并按小时报/晨汇总口径写报。",
    )
    parser.add_argument("--version", action="version", version=f"laoli-news-catcher {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    collect = sub.add_parser("collect", help="只抓取、去重、按时间窗过滤，不调用模型")
    collect.add_argument("--hours", type=float, default=None, help="时间窗小时数，默认读 sources.yaml（24）")
    collect.add_argument("--sources", default="sources.yaml", help="信源清单路径")
    collect.add_argument("--out", default="data/out", help="输出目录")
    collect.add_argument("--data-dir", default="data", help="缓存目录（seen.jsonl）")
    collect.add_argument("--include-undated", action="store_true", help="保留没有发布时间、且缓存里未见过的条目")
    collect.add_argument("--no-x", action="store_true", help="即使配置了 X_BEARER_TOKEN 也不调用 X API")
    collect.add_argument("--no-save-seen", action="store_true", help="写完输出后不把本窗条目记入去重缓存")

    report = sub.add_parser("report", help="读取 collect 结果，调用本地 OpenAI 兼容接口写报")
    report.add_argument("--input", default=None, help="collect JSON 路径；默认取 data/out 里最新一份")
    report.add_argument("--out-dir", default="data/out", help="写报输出目录")
    report.add_argument("--morning", action="store_true", help="写《可选评测可加池晨汇总》，而不是小时报")
    report.add_argument("--model", default=None, help="覆盖 OPENAI_MODEL")
    report.add_argument("--base-url", default=None, help="覆盖 OPENAI_BASE_URL")
    report.add_argument("--temperature", type=float, default=None, help="覆盖 OPENAI_TEMPERATURE")
    report.add_argument("--seed", type=int, default=None, help="覆盖 OPENAI_SEED；负数表示不传 seed")
    return parser


def cmd_collect(args: argparse.Namespace) -> int:
    sources_path = resolve_under_root(args.sources, "sources.yaml")
    if not sources_path.is_file():
        print(f"找不到信源清单：{sources_path}", file=sys.stderr)
        return 2
    config = load_config(sources_path)
    start, end = default_window(config, args.hours)
    data_dir = resolve_under_root(args.data_dir, "data")
    out_dir = resolve_under_root(args.out, "data/out")
    data_dir.mkdir(parents=True, exist_ok=True)
    seen = load_seen(data_dir)

    items, ok, failed = collect_feeds(config, start, end, include_undated=args.include_undated, seen=seen)

    token = env("X_BEARER_TOKEN") or env("TWITTER_BEARER_TOKEN")
    x_enabled = bool(token) and not args.no_x
    if x_enabled:
        x_items, x_ok, x_failed = collect_x(config, start, end, token, seen=seen)
        items.extend(x_items)
        # re-dedupe across RSS + X
        from news_catcher.collect import _dedupe

        items = _dedupe(items)
        ok.extend(x_ok)
        failed.extend(x_failed)
    elif token and args.no_x:
        print("已配置 X token，但本轮因 --no-x 跳过。")
    else:
        print("未配置 X_BEARER_TOKEN，跳过 X 模块（collect 仍继续）。")

    json_path, md_path = write_outputs(
        items,
        ok,
        failed,
        start=start,
        end=end,
        out_dir=out_dir,
        x_enabled=x_enabled,
        include_undated=args.include_undated,
        config_path=sources_path,
        skill_sha=__topic_taste_sha__,
    )
    if not args.no_save_seen:
        added = append_seen(data_dir, [i.to_dict() for i in items], first_seen=now_shanghai())
    else:
        added = 0

    print(f"时间窗：{start.isoformat()} → {end.isoformat()}（Asia/Shanghai）")
    print(f"成功信源：{len(ok)}  失败信源：{len(failed)}  窗内条目：{len(items)}  新写入缓存：{added}")
    if failed:
        print("失败信源：")
        for src in failed:
            print(f"  - {src.get('name') or src.get('id')}: {src.get('error')}")
    print(f"JSON：{json_path}")
    print(f"Markdown：{md_path}")
    return 0 if ok else 1


def _require_model_config(args: argparse.Namespace) -> tuple[str, str | None, str, float, int | None]:
    base = args.base_url or env("OPENAI_BASE_URL")
    model = args.model or env("OPENAI_MODEL")
    key = env("OPENAI_API_KEY")  # optional for some local servers
    if args.temperature is not None:
        temperature = args.temperature
    else:
        raw = env("OPENAI_TEMPERATURE", "0.2")
        temperature = float(raw) if raw is not None else 0.2
    if args.seed is not None:
        seed = None if args.seed < 0 else args.seed
    else:
        raw_seed = env("OPENAI_SEED", "42")
        seed = None if raw_seed in ("", "none", "None", "-1") else int(raw_seed)
    if not base or not model:
        raise ReportConfigError(
            "未配置本地/兼容模型接口，拒绝写报，以免空跑或误调收费云模型。\n"
            "请先复制 .env.example 为 .env，填写 OpenAI 兼容接口，例如本机 Magpie：\n"
            "  OPENAI_BASE_URL=http://127.0.0.1:8787/v1\n"
            "  OPENAI_API_KEY=sk-local\n"
            "  OPENAI_MODEL=你的本地模型名\n"
            "  OPENAI_TEMPERATURE=0.2\n"
            "  OPENAI_SEED=42\n"
            "若还没有抓取结果，请先运行：python catcher.py collect\n"
            "collect 不需要任何 API key。"
        )
    return base, key, model, temperature, seed


def cmd_report(args: argparse.Namespace) -> int:
    try:
        base, key, model, temperature, seed = _require_model_config(args)
    except ReportConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    out_dir = resolve_under_root(args.out_dir, "data/out")
    if args.input:
        input_path = resolve_under_root(args.input, args.input)
    else:
        found = latest_collect(out_dir)
        if not found:
            print(
                f"在 {out_dir} 里没有找到 collect-*-CST.json。请先运行：python catcher.py collect",
                file=sys.stderr,
            )
            return 2
        input_path = found
    if not input_path.is_file():
        print(f"找不到 collect 结果：{input_path}", file=sys.stderr)
        return 2

    collect = load_collect(input_path)
    system, user = build_messages(collect, morning=args.morning, root=ROOT)
    try:
        text = chat_completion(
            base_url=base,
            api_key=key,
            model=model,
            system=system,
            user=user,
            temperature=temperature,
            seed=seed,
        )
    except ReportConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / default_report_name(collect, args.morning)
    out_path.write_text(text, encoding="utf-8")
    kind = "晨汇总" if args.morning else "小时报"
    print(f"已根据 {input_path.name} 生成{kind}：{out_path}")
    print(f"模型：{model} @ {base}  temperature={temperature}  seed={seed}")
    print("写报后请按 README 里的复核清单核对，不要直接当已发布稿。")
    return 0


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    load_dotenv(ROOT / ".env")
    # Also accept a .env in the current working directory without overriding root values.
    cwd_env = Path.cwd() / ".env"
    if cwd_env.resolve() != (ROOT / ".env").resolve():
        load_dotenv(cwd_env)
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "collect":
        return cmd_collect(args)
    if args.command == "report":
        return cmd_report(args)
    parser.print_help()
    return 2
