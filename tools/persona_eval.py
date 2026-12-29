# -*- coding: utf-8 -*-
"""人设卡离线评估：用真实 her→me 对话对，跑完整的 analyze()，看候选像不像本人、Jev 选得对不对。

每个用例是一行 JSONL：

    {"messages": [["her", "..."], ["me", "..."], ...], "actual_reply": "...", "context_note": ""}

- messages：旧 → 新；最后一条必须是 her（要回的那句）；me 的短句和「her→me」紧邻回复对会自动抽出来喂给起草；
- actual_reply：你当时真实的回复，只用来对照（可省略）；
- context_note：对象 / 场景备注，只作上下文、不决定语气（可省略）；
- 可选 "id"：给用例起个名字，便于对结果。

每个用例打印：3 条候选、情商档位、★ 最佳、判断参考、实际回复、人工评分空位。
结果只写到屏幕 / --out（JSONL）；绝不打印 API key。

用法（在仓库根目录，用项目 .venv 的 Python）：

    $py = "<venv>\\Scripts\\python.exe"

    & $py tools/persona_eval.py `
        --cases docs/persona-eval-sample.jsonl `
        --persona-file my-persona.md `
        --provider custom_openai `
        --model deepseek-v4.1-flash-1214 `
        --base-url https://maas-api.antdigital.com/v1 `
        --jev-provider openrouter --context 20 --limit 5 `
        --out eval-results.jsonl

Key：只读环境变量 JEV_API_KEY / LLM_API_KEY（老的 OPENROUTER_API_KEY / DEEPSEEK_API_KEY 也认）。
Windows 上如果进程环境里没有，会像 app/settings.py 一样回退读 HKCU\\Environment（用户环境变量），
再把值放进进程环境——全程只判断有没有，不打印、不写文件。

代理：openai SDK 的 httpx 传输层遇到 NO_PROXY 里的 [::1] 这类方括号 IPv6 会报 "Invalid port"，
请求还没发出去就失败。这里只把 NO_PROXY/no_proxy 里带方括号的项摘掉，其余代理设置不动。
本机直连能通就不需要任何代理；要代理就设 HTTP(S)_PROXY / HTTPS_PROXY，脚本不改它们。

思考模式与 cat 端点（--thinking，默认关，跟设置页的「思考模式」一致）：
- maas-api 上的 deepseek-v4.1-flash-1214 模型默认自带推理。**推荐 --provider cat**（Cat MaaS 预设）：
  来源表会发送 thinking:disabled，关着思考也能稳定出候选，而且便宜、快。
- 若用 --provider custom_openai 直连同一端点：不会发送禁用推理字段，首轮可能把 400 token
  全花在推理上、正文为空；core/draft.py 现在会自动放大预算（4000/8000）重试一次，但多一次调用。
- --thinking 只是显式打开设置页的「思考模式」（max_tokens 4000/8000）；一般不需要。
  （背景与验证见 docs/QA-PERSONA-REPORT.md；本脚本只如实调用 analyze()，不偷偷改请求。）

退出码：0 全部成功；1 有用例失败（沿用可用用例继续跑）；2 参数 / 文件 / key 等启动错误。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)  # 直接 python tools/persona_eval.py 也能找到 core/

from core.engine import analyze
from core.jev_client import JevError, redact_secrets
from core.persona import MAX_PERSONA_CHARS
from core.providers import CUSTOM, DRAFT_PROVIDERS, JEV_ENV, JEV_PROVIDERS, LEGACY, LLM_ENV
from core.questions import guidance_text

_DEFAULT_PROVIDER = "custom_openai"
_DEFAULT_JEV_PROVIDER = "openrouter"
_DEFAULT_CONTEXT = 20


class CliError(Exception):
    """启动阶段的错误：打印一句人话、退出码 2，不抛堆栈。"""


# ---------------------------------------------------------------------------
# key / 代理环境
# ---------------------------------------------------------------------------

def _registry_value(name: str) -> str:
    """Windows 用户环境变量（HKCU\\Environment）里的值；非 Windows / 没这个值返回空串。"""
    if os.name != "nt":
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _ = winreg.QueryValueEx(key, name)
        return str(value or "").strip()
    except Exception:
        return ""


def _ensure_keys() -> list[str]:
    """确保两把 key 在 os.environ 里（core 的 _api_key 只读环境变量）；返回仍然缺少的变量名。

    进程环境优先；没有就看老变量名；再没有且在 Windows 上，就回退读用户环境变量。
    只把值放进进程环境，绝不打印、绝不落盘。
    """
    missing: list[str] = []
    for env in (JEV_ENV, LLM_ENV):
        names = [env] + ([LEGACY[env]] if LEGACY.get(env) else [])
        if any((os.environ.get(name) or "").strip() for name in names):
            continue
        for name in names:
            value = _registry_value(name)
            if value:
                os.environ[name] = value
                break
        else:
            missing.append(env)
    return missing


def _clean_no_proxy() -> list[str]:
    """摘掉 NO_PROXY/no_proxy 里带方括号的项（如 [::1]），规避 httpx 的 Invalid port。
    其余项和 HTTP(S)_PROXY 原样保留。返回被改过的变量名。"""
    changed: list[str] = []
    for name in ("NO_PROXY", "no_proxy"):
        raw = os.environ.get(name)
        if not raw:
            continue
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        kept = [p for p in parts if "[" not in p and "]" not in p]
        if len(kept) == len(parts):
            continue
        if kept:
            os.environ[name] = ",".join(kept)
        else:
            os.environ.pop(name, None)
        changed.append(name)
    return changed


# ---------------------------------------------------------------------------
# 用例 / 人设读取与校验
# ---------------------------------------------------------------------------

def _validate_case(obj) -> dict:
    """校验一行用例；不合法抛 ValueError（哪条不对说清楚）。"""
    if not isinstance(obj, dict):
        raise ValueError("每行必须是一个 JSON 对象")
    raw_messages = obj.get("messages")
    if not isinstance(raw_messages, list) or not raw_messages:
        raise ValueError('messages 必须是非空数组，如 [["her","..."],["me","..."]]')
    messages: list[tuple] = []
    for i, item in enumerate(raw_messages):
        if isinstance(item, dict):
            who, text, name = item.get("from"), item.get("text"), item.get("name")
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            who, text = item[0], item[1]
            name = item[2] if len(item) > 2 else None
        else:
            raise ValueError(f'messages[{i}] 应是 ["her"|"me", "文本"] 或 {{"from","text"}}')
        if who not in ("her", "me"):
            raise ValueError(f"messages[{i}] 的 from 只能是 her 或 me，收到 {who!r}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"messages[{i}] 的文本必须是非空字符串")
        if name is not None and not isinstance(name, str):
            raise ValueError(f"messages[{i}] 的 name 必须是字符串")
        messages.append((who, text, name) if name else (who, text))
    if messages[-1][0] != "her":
        raise ValueError("最后一条必须是 her（对方）说的话：评估的是 me 对最新一条的回复")

    actual = obj.get("actual_reply", "")
    if actual is None:
        actual = ""
    if not isinstance(actual, str):
        raise ValueError("actual_reply 必须是字符串（可省略）")
    note = obj.get("context_note", "")
    if note is None:
        note = ""
    if not isinstance(note, str):
        raise ValueError("context_note 必须是字符串（可省略）")
    case_id = obj.get("id")
    if case_id is not None and not isinstance(case_id, (str, int)):
        raise ValueError("id 必须是字符串或数字（可省略）")
    return {
        "id": str(case_id) if case_id is not None else None,
        "messages": messages,
        "actual_reply": actual.strip(),
        "context_note": note.strip(),
        "source_line": None,
    }


def _load_cases(path: str) -> tuple[list[dict], list[dict]]:
    """读 JSONL；文件级错误抛 CliError，单行错误进 errors 列表（其他行照跑）。"""
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.readlines()
    except OSError as exc:
        raise CliError(f"读不到用例文件 {path}：{exc}") from None
    cases: list[dict] = []
    errors: list[dict] = []
    for lineno, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError as exc:
            errors.append({"source_line": lineno, "error": f"不是合法 JSON：{exc}"})
            continue
        try:
            case = _validate_case(obj)
        except ValueError as exc:
            errors.append({"source_line": lineno, "error": str(exc)})
            continue
        case["source_line"] = lineno
        cases.append(case)
    return cases, errors


def _load_persona(path: str | None) -> str:
    if not path:
        return ""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except OSError as exc:
        raise CliError(f"读不到人设文件 {path}：{exc}") from None


# ---------------------------------------------------------------------------
# 展示
# ---------------------------------------------------------------------------

def _clip(text, limit: int = 160) -> str:
    """屏幕上把一条压成一行，超长截断；只影响展示，不改发给模型的内容。"""
    one = " ".join(str(text or "").split())
    return one if len(one) <= limit else one[: limit - 1] + "…"


def _add_usage(total: dict, one: dict | None) -> None:
    for key, value in (one or {}).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total[key] = total.get(key, 0) + value
        else:
            total[key] = value


def _usage_text(usage: dict) -> str:
    parts = []
    if "input_tokens" in usage:
        parts.append(f"in={usage['input_tokens']}")
    if "output_tokens" in usage:
        parts.append(f"out={usage['output_tokens']}")
    if "cost" in usage:
        parts.append(f"cost=${usage['cost']}")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# 参数
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="persona_eval.py",
        description="人设卡离线评估：对每个 her→me 用例跑 analyze()，打印候选、情商档位、最佳项与判断参考。",
        epilog=(
            "示例（PowerShell，仓库根目录）：\n"
            "  & $py tools/persona_eval.py --cases docs/persona-eval-sample.jsonl \\\n"
            "      --persona-file my-persona.md --provider cat \\\n"
            "      --jev-provider openrouter --context 20 --limit 3\n\n"
            "  --provider cat = Cat MaaS (AntDigital) 预设：base 与 deepseek-v4.1-flash-1214 已内置，\n"
            "  默认带 thinking:disabled；也可用 --provider custom_openai --model ... --base-url ... 直连，\n"
            "  此时首轮正文为空会自动放大预算重试一次。--thinking 对应设置页的「思考模式」，一般不用加。\n\n"
            "Key 只从环境变量 / Windows 用户环境变量读，绝不打印。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--cases", required=True,
                        help="JSONL 用例文件；每行 {messages, actual_reply, context_note}")
    parser.add_argument("--persona-file", default=None,
                        help="人设卡文本文件（.md/.txt，UTF-8）；省略 = 空人设，只按真实样本/回复对")
    parser.add_argument("--provider", default=_DEFAULT_PROVIDER, choices=sorted(DRAFT_PROVIDERS),
                        help=f"起草来源（默认 {_DEFAULT_PROVIDER}）；cat = Cat MaaS 预设（maas-api + "
                             "deepseek-v4.1-flash-1214，默认关推理）；来源表见 core/providers.py")
    parser.add_argument("--model", default=None,
                        help="起草模型 id；自定义来源必填，其余来源省略用默认模型")
    parser.add_argument("--base-url", default=None,
                        help="起草 Base URL；自定义来源必填，其余来源省略用来源表里的地址")
    parser.add_argument("--jev-provider", default=_DEFAULT_JEV_PROVIDER,
                        choices=sorted(JEV_PROVIDERS), help="Jev 判断来源（默认 openrouter）")
    parser.add_argument("--jev-model", default=None,
                        help="Jev 模型 id；省略用该来源的默认模型")
    parser.add_argument("--context", type=int, default=_DEFAULT_CONTEXT,
                        help=f"参考最近多少条消息，3–30（默认 {_DEFAULT_CONTEXT}）")
    parser.add_argument("--limit", type=int, default=None,
                        help="只跑前 N 个用例（默认全部）")
    parser.add_argument("--out", default=None,
                        help="把每个用例的结果写成 JSONL（candidates/levels/answers/usage/guidance 等）")
    parser.add_argument("--timeout", type=float, default=45.0,
                        help="每次模型调用超时秒数（默认 45）")
    parser.add_argument("--thinking", action="store_true",
                        help="起草时开思考模式（= 设置页「思考模式」，max_tokens 4000/8000）；一般不用加，"
                             "cat 预设默认已关推理；custom_openai 直连推理模型时首轮空正文会自动重试")
    return parser


def _resolve_options(parser: argparse.ArgumentParser, args) -> tuple[str | None, str | None, str | None]:
    """校验来源/模型/地址组合；返回 (model, base_url, jev_model)。"""
    if not 3 <= args.context <= 30:
        parser.error("--context 需在 3–30 之间")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit 需为正整数")
    if args.timeout <= 0:
        parser.error("--timeout 需为正数")

    provider = args.provider
    spec = DRAFT_PROVIDERS[provider]
    model = args.model.strip() if args.model and args.model.strip() else None
    base_url = args.base_url.strip() if args.base_url and args.base_url.strip() else None
    if provider in CUSTOM:
        if not base_url:
            parser.error(f"来源 {provider}（{spec.name}）没有固定地址，必须提供 --base-url")
        if not model:
            parser.error(f"来源 {provider}（{spec.name}）没有默认模型，必须提供 --model")
    elif not (model or spec.default):
        parser.error(f"来源 {provider}（{spec.name}）没有默认模型，请用 --model 指定")
    jev_model = args.jev_model.strip() if args.jev_model and args.jev_model.strip() else None
    return model, base_url, jev_model


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        model, base_url, jev_model = _resolve_options(parser, args)
        persona = _load_persona(args.persona_file)
        cases, load_errors = _load_cases(args.cases)
    except CliError as exc:
        print(f"错误：{exc}")
        return 2
    if args.limit is not None:
        cases = cases[: args.limit]

    print("=" * 72)
    print("JevChat 人设卡评估（persona_eval）")
    # 先打印人设/用例信息（不依赖 key），再检查 key；缺 key 时前面这些信息也有助排查
    raw_persona = persona.replace("\r\n", "\n").replace("\r", "\n").strip()
    if args.persona_file:
        note = ""
        if len(raw_persona) > MAX_PERSONA_CHARS:
            note = f"（超过 {MAX_PERSONA_CHARS} 字，运行时按 {MAX_PERSONA_CHARS} 字截断）"
        elif 0 < len(raw_persona) < 800:
            note = "（偏短，建议 800–3000 字）"
        elif not raw_persona:
            note = "（文件是空的：等同空人设）"
        print(f"人设卡：{args.persona_file} · {len(raw_persona)} 字{note}")
    else:
        print("人设卡：未提供（空人设：只按真实样本/回复对起草；Stage C 的 persona 为空）")
    print(f"起草：{DRAFT_PROVIDERS[args.provider].name}（{args.provider}）· "
          f"模型 {model or DRAFT_PROVIDERS[args.provider].default} · "
          f"地址 {base_url or DRAFT_PROVIDERS[args.provider].base or '（SDK 默认）'}")
    print(f"判断：{JEV_PROVIDERS[args.jev_provider].name}（{args.jev_provider}）· "
          f"模型 {jev_model or JEV_PROVIDERS[args.jev_provider].default}")
    print(f"上下文：最近 {args.context} 条 · 思考模式：{'开' if args.thinking else '关'} · "
          f"用例：{len(cases)} 个"
          + (f"（--limit {args.limit}）" if args.limit is not None else ""))

    if load_errors:
        for err in load_errors:
            print(f"[跳过] 用例文件第 {err['source_line']} 行：{err['error']}")
    if not cases:
        print("没有可用用例，退出。")
        return 2

    missing = _ensure_keys()
    if missing:
        print("错误：缺少 API key 环境变量：" + "、".join(missing))
        print("请在环境变量里设置 JEV_API_KEY（Jev 判断）和 LLM_API_KEY（起草）后重试；"
              "key 不会写入任何文件，也不会被打印。")
        return 2
    if _clean_no_proxy():
        print("提示：已从 NO_PROXY 摘掉方括号 IPv6 项（规避 httpx 的 Invalid port），其余代理设置不变。")

    out_f = None
    if args.out:
        try:
            out_dir = os.path.dirname(os.path.abspath(args.out))
            if out_dir:
                os.makedirs(out_dir, exist_ok=True)
            out_f = open(args.out, "w", encoding="utf-8")
        except OSError as exc:
            print(f"错误：写不了结果文件 {args.out}：{exc}")
            return 2

    def write_record(record: dict) -> None:
        if out_f is None:
            return
        try:
            out_f.write(json.dumps(record, ensure_ascii=False) + "\n")
            out_f.flush()
        except OSError as exc:
            print(f"警告：写结果文件失败：{exc}")

    failures = len(load_errors)
    for err in load_errors:
        write_record({"source_line": err["source_line"], "error": err["error"]})
    ok = 0
    total_usage: dict = {}
    try:
        for index, case in enumerate(cases, 1):
            label = case["id"] or f"case-{index}"
            print()
            print(f"── [{index}/{len(cases)}] {label}（用例文件第 {case['source_line']} 行）──")
            if case["context_note"]:
                print(f"场景备注：{case['context_note']}")
            print(f"对话（旧 → 新，共 {len(case['messages'])} 条；最后一条 = 要回的那句）：")
            last = len(case["messages"]) - 1
            for j, item in enumerate(case["messages"]):
                who, text = item[0], item[1]
                name = item[2] if len(item) > 2 else None
                speaker = f"{name}(her)" if (who == "her" and name) else who
                suffix = "  ← 最新" if j == last else ""
                print(f"  {j + 1:>2}. {speaker}: {_clip(text)}{suffix}")
            if case["actual_reply"]:
                print(f"实际回复（参考）：{_clip(case['actual_reply'], 200)}")

            try:
                result = analyze(
                    case["messages"], persona,
                    context_note=case["context_note"],
                    model=model, provider=args.provider, base_url=base_url,
                    context=args.context,
                    jev_provider=args.jev_provider, jev_model=jev_model,
                    thinking=args.thinking, timeout=args.timeout,
                )
            except JevError as exc:
                message = redact_secrets(str(exc))
                print(f"  ✗ 评估失败：{message}")
                failures += 1
                write_record({"case": label, "source_line": case["source_line"],
                              "context_note": case["context_note"],
                              "actual_reply": case["actual_reply"], "error": message})
                continue
            except KeyboardInterrupt:
                raise
            except Exception as exc:  # 单个用例的意外错误不拖垮整轮
                message = redact_secrets(f"{type(exc).__name__}: {exc}")
                print(f"  ✗ 评估失败（未预期错误）：{message}")
                failures += 1
                write_record({"case": label, "source_line": case["source_line"],
                              "context_note": case["context_note"],
                              "actual_reply": case["actual_reply"], "error": message})
                continue

            ok += 1
            answers = result.get("answers") or {}
            candidates = list(result.get("candidates") or [])
            from core.rubric import LABELS
            levels = result["levels"]
            best_index = result.get("best_index", 0)
            if not isinstance(best_index, int) or not 0 <= best_index < max(len(candidates), 1):
                best_index = 0
            ranked = any(v != "unrated" for v in levels)
            guidance = guidance_text(answers)
            usage = result.get("usage") or {}
            _add_usage(total_usage, usage)

            print("候选（Jev 排序；★ = 最佳；[] 里是 情商档位）：")
            for i, candidate in enumerate(candidates):
                mark = "★" if i == best_index else " "
                print(f"  {mark} {i + 1}. {candidate}    [{LABELS[levels[i]]}]")
            if not ranked:
                print("  （暂时无法判断情商档位）")
            best = result.get("best_reply") or (candidates[best_index] if candidates else "")
            print(f"最佳：第 {best_index + 1} 条 → {_clip(best, 200)}")
            if guidance:
                print("判断参考：")
                for line in guidance.splitlines():
                    print("  " + line)
            else:
                print("判断参考：（无——Stage A 判断缺失或没返回可用答案，起草是盲起草）")
            if usage:
                print(f"usage：{_usage_text(usage)}")
            print("人工评分（1–5，像不像本人）：___")

            write_record({
                "case": label,
                "source_line": case["source_line"],
                "context_note": case["context_note"],
                "actual_reply": case["actual_reply"],
                "candidates": candidates,
                "best_index": best_index,
                "best_reply": best,
                "levels": levels,
                "answers": answers,
                "usage": usage,
                "guidance": guidance,
            })
    finally:
        if out_f is not None:
            out_f.close()

    print()
    print("=" * 72)
    summary = f"完成：{ok} 个成功，{failures} 个失败"
    if load_errors:
        summary += f"（其中无效用例 {len(load_errors)} 行）"
    print(summary)
    if total_usage:
        print(f"合计 usage：{_usage_text(total_usage)}")
    if out_f is not None or args.out:
        print(f"结果已写入：{args.out}")
    return 0 if failures == 0 and ok == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
