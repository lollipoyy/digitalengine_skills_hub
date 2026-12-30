#!/usr/bin/env python3
"""DigitalEngine API Router client.

Uses only the Python standard library. The API key is read from
DIGITALENGINE_API_KEY and is never printed.
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

BASE_URL = os.environ.get(
    "DIGITALENGINE_BASE_URL", "https://api-router.digitalengine.tech"
).rstrip("/")
DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "capabilities.json"
DEFAULT_OUTPUT_DIR = "digitalengine-output"
POLL_INTERVAL = 30
SKILL_SCOPE = "digitalengine-api"
PLATFORM_SCOPE = "API Router"
_ACCOUNT_CACHE: dict | None = None


class ApiError(Exception):
    def __init__(self, status: int, body: object):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = body


class RunningHubTaskError(Exception):
    def __init__(self, message: str, task_id: str | None = None, result: object = None):
        super().__init__(message)
        self.task_id = task_id
        self.result = result


def fail(message: str, code: int = 1) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(code)


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def load_capabilities() -> dict:
    with DATA_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def api_key() -> str:
    key = (os.environ.get("DIGITALENGINE_API_KEY") or "").strip()
    if not key:
        fail("未设置 DIGITALENGINE_API_KEY")
    return key


def parse_response(raw: bytes) -> object:
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def request_json(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    headers: dict | None = None,
    timeout: int = 90,
    auth: bool = True,
) -> object:
    url = path if path.startswith(("http://", "https://")) else BASE_URL + path
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    final_headers = {"Accept": "application/json", "User-Agent": "digitalengine-skill/1.0"}
    if payload is not None:
        final_headers["Content-Type"] = "application/json"
    if auth:
        final_headers["Authorization"] = f"Bearer {api_key()}"
    if headers:
        final_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=final_headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return parse_response(resp.read())
    except urllib.error.HTTPError as exc:
        raise ApiError(exc.code, parse_response(exc.read())) from exc


def describe_error(body: object) -> str:
    if not isinstance(body, dict):
        return str(body)[:1000]
    parts = []
    if body.get("error"):
        parts.append(str(body["error"]))
    if body.get("message"):
        parts.append(str(body["message"]))
    if body.get("channel"):
        parts.append(f"channel={body['channel']}")
    for key in ("allowed_channels", "allowed_models", "allowed_endpoints"):
        if body.get(key):
            parts.append(f"{key}={json.dumps(body[key], ensure_ascii=False)}")
    if body.get("balance") is not None:
        parts.append(f"balance={body['balance']}")
    if body.get("required") is not None:
        parts.append(f"required={body['required']}")
    if not parts:
        parts.append(json.dumps(body, ensure_ascii=False))
    return "; ".join(parts)


def report_api_error(error: ApiError) -> None:
    body = error.body
    if error.status == 401:
        fail(f"鉴权失败（401）：{describe_error(body)}")
    if error.status == 402:
        fail(f"余额不足（402）：{describe_error(body)}")
    if error.status == 403:
        fail(f"权限或路径未开放（403）：{describe_error(body)}")
    fail(f"HTTP {error.status}：{describe_error(body)}")


def request_or_exit(*args, **kwargs) -> object:
    try:
        return request_json(*args, **kwargs)
    except ApiError as exc:
        report_api_error(exc)
    except urllib.error.URLError as exc:
        fail(f"网络请求失败：{exc.reason}")


def download(url: str, output: str, timeout: int = 300) -> str:
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "digitalengine-skill/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            with path.open("wb") as f:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
    except urllib.error.URLError as exc:
        fail(f"下载失败：{exc}")
    return str(path.resolve())


def output_path(value: str | None, stem: str, suffix: str) -> str:
    if value:
        return value
    return str(Path(DEFAULT_OUTPUT_DIR) / f"{stem}{suffix}")


def print_raw_if_json(value: object, as_json: bool, text: str | None = None) -> None:
    if as_json:
        print(json_text(value))
    elif text is not None:
        print(text)
    else:
        print(json_text(value))


def allowlist_from_403(path: str) -> list[str]:
    try:
        request_json("GET", path)
    except ApiError as exc:
        if exc.status == 403 and isinstance(exc.body, dict):
            return list(exc.body.get("allowed_endpoints") or [])
    except Exception:
        pass
    return []


# ---------------------------------------------------------------------------
# Billing and usage attribution
# ---------------------------------------------------------------------------

def decimal_value(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def format_number(value: Decimal | None, places: int = 6) -> str:
    if value is None:
        return "unknown"
    quantum = Decimal(1).scaleb(-places)
    text = format(value.quantize(quantum), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def points_per_cny() -> Decimal:
    billing = load_capabilities()["runninghub"].get("billing") or {}
    return decimal_value(billing.get("points_per_cny")) or Decimal("20")


def account_info() -> dict:
    global _ACCOUNT_CACHE
    if _ACCOUNT_CACHE is None:
        data = request_or_exit("GET", "/me")
        _ACCOUNT_CACHE = data if isinstance(data, dict) else {}
    return _ACCOUNT_CACHE


def account_rate_percent() -> Decimal:
    return decimal_value(account_info().get("rate_percent")) or Decimal("100")


def _rate_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).strip().lower()


def _lookup_runninghub_rate(
    spec: dict, payload: dict
) -> tuple[Decimal | None, str]:
    basis = spec.get("basis")
    if basis == "fixed":
        return decimal_value(spec.get("usd")), "fixed"
    defaults = spec.get("defaults") or {}
    key_fields = spec.get("key_fields") or []
    key_parts = [
        _rate_value(payload.get(field, defaults.get(field))) for field in key_fields
    ]
    key = "/".join(key_parts)
    rates = spec.get("rates_usd") or {}
    rate = None
    for name, amount in rates.items():
        if _rate_value(name) == key:
            rate = decimal_value(amount)
            break
    if rate is None:
        return None, key
    if basis == "per_second":
        duration = decimal_value(payload.get("duration", defaults.get("duration")))
        if duration is None:
            return None, key
        return rate * duration, f"{key}/{format_number(duration, 0)}s"
    return rate, key


def runninghub_cost_estimate(endpoint_name: str, payload: dict) -> dict | None:
    billing = load_capabilities()["runninghub"].get("billing") or {}
    spec = (billing.get("estimates") or {}).get(endpoint_name)
    if not isinstance(spec, dict):
        return None
    usd, basis = _lookup_runninghub_rate(spec, payload)
    if usd is None:
        return None
    ppc = points_per_cny()
    usd_cny = decimal_value(billing.get("usd_cny")) or Decimal("7.1")
    rate_percent = account_rate_percent()
    base_points = usd * usd_cny * ppc
    points = base_points * rate_percent / Decimal("100")
    cny = points / ppc
    return {
        "skill": SKILL_SCOPE,
        "platform": PLATFORM_SCOPE,
        "endpoint": endpoint_name,
        "basis": basis,
        "usd": usd,
        "base_points": base_points,
        "rate_percent": rate_percent,
        "points": points,
        "cny": cny,
    }


def print_runninghub_estimate(endpoint_name: str, payload: dict) -> dict | None:
    estimate = runninghub_cost_estimate(endpoint_name, payload)
    if estimate is None:
        print(
            "COST_ESTIMATE:"
            f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
            f"endpoint={endpoint_name} status=unavailable"
        )
        print(
            f"预计消耗：digitalengine-api（API Router）暂无法预估 {endpoint_name} "
            "的积分数；不得用其他技能的积分代替。"
        )
        return None
    print(
        "COST_ESTIMATE:"
        f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
        f"endpoint={endpoint_name} "
        f"base_points={format_number(estimate['base_points'])} "
        f"rate_percent={format_number(estimate['rate_percent'])} "
        f"points={format_number(estimate['points'])} "
        f"CNY={format_number(estimate['cny'])} "
        f"basis={estimate['basis']}"
    )
    print(
        f"预计消耗：digitalengine-api（API Router）{endpoint_name} "
        f"约 {format_number(estimate['points'])} 积分，"
        f"约 ¥{format_number(estimate['cny'])}"
        f"（按 {format_number(points_per_cny(), 0)} 积分 = 1 元；"
        f"当前 key 倍率 {format_number(estimate['rate_percent'])}%）"
    )
    return estimate


def fetch_usage(
    *, channel: str | None = None, limit: int = 200, before_id: int | None = None
) -> dict:
    params: dict[str, object] = {"limit": limit}
    if channel:
        params["channel"] = channel
    if before_id is not None:
        params["before_id"] = before_id
    suffix = "?" + urllib.parse.urlencode(params)
    try:
        data = request_json("GET", "/me/usage" + suffix)
    except (ApiError, urllib.error.URLError):
        return {}
    return data if isinstance(data, dict) else {}


def usage_for_task(
    task_id: str,
    endpoint_name: str,
    *,
    channel: str = "runninghub",
    attempts: int = 3,
) -> dict | None:
    path = (
        "/runninghub/" + endpoint_name
        if channel == "runninghub"
        else endpoint_name
    )
    for attempt in range(max(1, attempts)):
        before_id: int | None = None
        matched: list[dict] = []
        for _ in range(5):
            page = fetch_usage(channel=channel, limit=200, before_id=before_id)
            items = page.get("items") or []
            for item in items:
                if not isinstance(item, dict):
                    continue
                if str(item.get("task_id") or "") != str(task_id):
                    continue
                if item.get("path") != path:
                    continue
                if str(item.get("method") or "POST").upper() != "POST":
                    continue
                matched.append(item)
            next_before = page.get("next_before_id")
            if matched or next_before is None or next_before == before_id:
                break
            before_id = int(next_before)
        if matched:
            charged = sum(
                (decimal_value(item.get("charged")) or Decimal(0) for item in matched),
                Decimal(0),
            )
            refunded = sum(
                (decimal_value(item.get("refunded")) or Decimal(0) for item in matched),
                Decimal(0),
            )
            return {
                "items": matched,
                "charged": charged,
                "refunded": refunded,
                "net": max(Decimal(0), charged - refunded),
            }
        if attempt + 1 < attempts:
            time.sleep(1)
    return None


def print_runninghub_task_cost(task_id: str, endpoint_name: str) -> None:
    report = usage_for_task(task_id, endpoint_name)
    if report is None:
        print(
            "COST_REPORT:"
            f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
            f"endpoint={endpoint_name} task_id={task_id} status=unavailable"
        )
        print(
            f"实际消耗：digitalengine-api（API Router）暂未从 /me/usage 取到任务 "
            f"{task_id} 的扣点记录；不得用其他技能的积分代替。"
        )
        return
    promise = points_per_cny()
    cny = report["net"] / promise
    print(
        "COST_REPORT:"
        f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
        f"endpoint={endpoint_name} task_id={task_id} "
        f"charged={format_number(report['charged'])} "
        f"refunded={format_number(report['refunded'])} "
        f"net={format_number(report['net'])} "
        f"CNY={format_number(cny)}"
    )
    print(
        f"实际消耗：digitalengine-api（API Router）{endpoint_name} 任务 {task_id} "
        f"净消耗 {format_number(report['net'])} 积分，约 ¥{format_number(cny)}"
        f"（已扣 {format_number(report['charged'])}，"
        f"已退 {format_number(report['refunded'])}；"
        f"按 {format_number(promise, 0)} 积分 = 1 元）"
    )


def usage_history_estimate(channel: str, path: str) -> dict | None:
    page = fetch_usage(channel=channel, limit=100)
    samples: list[Decimal] = []
    for item in page.get("items") or []:
        if not isinstance(item, dict):
            continue
        if item.get("path") != path:
            continue
        if str(item.get("method") or "POST").upper() != "POST":
            continue
        if item.get("status_code") not in (None, 200):
            continue
        charged = decimal_value(item.get("charged")) or Decimal(0)
        refunded = decimal_value(item.get("refunded")) or Decimal(0)
        net = max(Decimal(0), charged - refunded)
        if charged > 0:
            samples.append(net)
    if not samples:
        return None
    samples = samples[-20:]
    samples.sort()
    middle = len(samples) // 2
    points = (
        samples[middle]
        if len(samples) % 2
        else (samples[middle - 1] + samples[middle]) / Decimal(2)
    )
    promise = points_per_cny()
    return {
        "points": points,
        "cny": points / promise,
        "samples": len(samples),
    }


def print_historical_estimate(channel: str, path: str) -> dict | None:
    estimate = usage_history_estimate(channel, path)
    if estimate is None:
        print(
            "COST_ESTIMATE:"
            f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
            f"channel={channel} path={path} status=unavailable"
        )
        print(
            f"预计消耗：digitalengine-api（API Router / {channel}）暂无同端点历史记录，"
            "无法可靠预估；不得用其他技能的积分代替。"
        )
        return None
    print(
        "COST_ESTIMATE:"
        f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
        f"channel={channel} path={path} source=recent_usage "
        f"samples={estimate['samples']} "
        f"points={format_number(estimate['points'])} "
        f"CNY={format_number(estimate['cny'])}"
    )
    print(
        f"预计消耗：digitalengine-api（API Router / {channel}）"
        f"按近期同端点任务中位数约 {format_number(estimate['points'])} 积分，"
        f"约 ¥{format_number(estimate['cny'])}"
        f"（不是固定报价；按 {format_number(points_per_cny(), 0)} 积分 = 1 元）"
    )
    return estimate


def print_generic_task_cost(channel: str, path: str, task_id: str) -> None:
    report = usage_for_task(task_id, path, channel=channel)
    if report is None:
        print(
            "COST_REPORT:"
            f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
            f"channel={channel} path={path} task_id={task_id} status=unavailable"
        )
        print(
            f"实际消耗：digitalengine-api（API Router / {channel}）暂未从 "
            f"/me/usage 取到任务 {task_id} 的扣点记录。"
        )
        return
    promise = points_per_cny()
    cny = report["net"] / promise
    print(
        "COST_REPORT:"
        f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
        f"channel={channel} path={path} task_id={task_id} "
        f"charged={format_number(report['charged'])} "
        f"refunded={format_number(report['refunded'])} "
        f"net={format_number(report['net'])} "
        f"CNY={format_number(cny)}"
    )
    print(
        f"实际消耗：digitalengine-api（API Router / {channel}）任务 {task_id} "
        f"净消耗 {format_number(report['net'])} 积分，约 ¥{format_number(cny)}"
        f"（已扣 {format_number(report['charged'])}，"
        f"已退 {format_number(report['refunded'])}；"
        f"按 {format_number(promise, 0)} 积分 = 1 元）"
    )


def latest_usage_id(channel: str, path: str) -> int:
    page = fetch_usage(channel=channel, limit=50)
    ids: list[int] = []
    for item in page.get("items") or []:
        if not isinstance(item, dict) or item.get("path") != path:
            continue
        try:
            ids.append(int(item.get("id")))
        except (TypeError, ValueError):
            continue
    return max(ids) if ids else 0


def usage_after_id(
    channel: str, path: str, before_id: int, attempts: int = 2
) -> dict | None:
    for attempt in range(max(1, attempts)):
        page = fetch_usage(channel=channel, limit=50)
        matched: list[dict] = []
        for item in page.get("items") or []:
            if not isinstance(item, dict) or item.get("path") != path:
                continue
            if str(item.get("method") or "POST").upper() != "POST":
                continue
            try:
                item_id = int(item.get("id"))
            except (TypeError, ValueError):
                continue
            if item_id > before_id:
                matched.append(item)
        if matched:
            charged = sum(
                (decimal_value(item.get("charged")) or Decimal(0) for item in matched),
                Decimal(0),
            )
            refunded = sum(
                (decimal_value(item.get("refunded")) or Decimal(0) for item in matched),
                Decimal(0),
            )
            return {
                "charged": charged,
                "refunded": refunded,
                "net": max(Decimal(0), charged - refunded),
            }
        if attempt + 1 < attempts:
            time.sleep(1)
    return None


def print_latest_usage_cost(channel: str, path: str, before_id: int) -> None:
    report = usage_after_id(channel, path, before_id)
    if report is None:
        print(
            "COST_REPORT:"
            f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
            f"channel={channel} path={path} status=unavailable"
        )
        print(
            f"实际消耗：digitalengine-api（API Router / {channel}）暂未从 /me/usage "
            "取到本次调用的扣点记录，请稍后用 `usage --channel ...` 查询。"
        )
        return
    promise = points_per_cny()
    cny = report["net"] / promise
    print(
        "COST_REPORT:"
        f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
        f"channel={channel} path={path} "
        f"charged={format_number(report['charged'])} "
        f"refunded={format_number(report['refunded'])} "
        f"net={format_number(report['net'])} "
        f"CNY={format_number(cny)}"
    )
    print(
        f"实际消耗：digitalengine-api（API Router / {channel}）"
        f"净消耗 {format_number(report['net'])} 积分，约 ¥{format_number(cny)}"
        f"（已扣 {format_number(report['charged'])}，"
        f"已退 {format_number(report['refunded'])}；"
        f"按 {format_number(promise, 0)} 积分 = 1 元）"
    )


# ---------------------------------------------------------------------------
# /me, /me/usage, /models
# ---------------------------------------------------------------------------

def cmd_me(_: argparse.Namespace) -> None:
    data = request_or_exit("GET", "/me")
    if isinstance(data, dict):
        data.pop("name", None)
    print(json_text(data))


def cmd_usage(args: argparse.Namespace) -> None:
    params = {}
    for key in ("limit", "before_id", "channel", "since"):
        value = getattr(args, key)
        if value is not None:
            params[key] = value
    suffix = "?" + urllib.parse.urlencode(params) if params else ""
    print(json_text(request_or_exit("GET", "/me/usage" + suffix)))


def cmd_models(args: argparse.Namespace) -> None:
    channels = [args.channel] if args.channel else ["deepseek", "runninghub-llm", "mimo"]
    result: dict[str, object] = {}
    for channel in channels:
        result[channel] = request_or_exit("GET", f"/{channel}/models")
    if args.include_me:
        me = request_or_exit("GET", "/me")
        if isinstance(me, dict):
            result["_allowed"] = {"channels": me.get("channels"), "models": me.get("models")}
    print(json_text(result))


# ---------------------------------------------------------------------------
# RunningHub
# ---------------------------------------------------------------------------

def runninghub_config() -> dict:
    return load_capabilities()["runninghub"]


def runninghub_endpoints() -> list[dict]:
    return runninghub_config()["endpoints"]


def _endpoint_by_exact_name(name: str) -> dict | None:
    endpoint = name.lstrip("/")
    return next((item for item in runninghub_endpoints() if item["endpoint"] == endpoint), None)


def runninghub_low_price_families() -> dict:
    policy = runninghub_config().get("low_price_policy") or {}
    if not policy.get("enabled"):
        return {}
    return policy.get("families") or {}


def runninghub_family_for(endpoint: str) -> tuple[str, dict] | None:
    name = endpoint.lstrip("/")
    for key, family in runninghub_low_price_families().items():
        if name in (family.get("preferred"), family.get("stable")):
            return key, family
    return None


def runninghub_allowed_static() -> set[str]:
    return {
        str(item).lstrip("/")
        for item in (runninghub_config().get("allowed_endpoints") or [])
    }


def runninghub_allowed_live() -> set[str]:
    probed = allowlist_from_403("/runninghub/__probe_allowed__")
    if probed:
        return {item.lstrip("/") for item in probed}
    return runninghub_allowed_static()


def runninghub_policy(endpoint: str) -> dict:
    config = runninghub_config()
    policies = config["policy"]
    name = endpoint.lstrip("/")
    if name in policies:
        return policies[name]
    family = runninghub_family_for(name)
    if family:
        return policies.get(family[1]["stable"], {})
    return {}


def find_runninghub_endpoint(name: str) -> dict:
    endpoint = name.lstrip("/")
    exact = _endpoint_by_exact_name(endpoint)
    if exact:
        return exact
    family_entry = runninghub_family_for(endpoint)
    if family_entry:
        _, family = family_entry
        stable = _endpoint_by_exact_name(family["stable"])
        if stable:
            candidate = json.loads(json.dumps(stable))
            candidate["endpoint"] = endpoint
            candidate["name_cn"] = family.get("label", stable.get("name_cn", endpoint)) + "（低价渠道版）"
            candidate["name_en"] = endpoint
            candidate["tags"] = ["low-price"]
            return candidate
    fail(f"RunningHub 未开放端点：{name}")
    raise AssertionError


def runninghub_route_candidates(requested: str, allowed: set[str]) -> tuple[list[str], dict]:
    name = requested.lstrip("/")
    family_entry = runninghub_family_for(name)
    if family_entry:
        family_key, family = family_entry
        preferred = family["preferred"]
        stable = family["stable"]
        if preferred in allowed:
            candidates = [preferred]
            if stable in allowed and stable != preferred:
                candidates.append(stable)
            return candidates, {
                "family": family_key,
                "strategy": "prefer_low_price_then_stable",
                "preferred": preferred,
                "stable": stable,
                "selected": preferred,
                "reason": "preferred_low_price",
            }
        if stable in allowed:
            return [stable], {
                "family": family_key,
                "strategy": "prefer_low_price_then_stable",
                "preferred": preferred,
                "stable": stable,
                "selected": stable,
                "reason": "low_price_endpoint_not_allowed",
            }
    if name in allowed:
        return [name], {"strategy": "direct", "selected": name}
    allowed_sorted = sorted("/" + item for item in allowed)
    fail(
        f"RunningHub 端点未放行：{name}；当前允许："
        + (", ".join(allowed_sorted) if allowed_sorted else "无")
    )
    raise AssertionError


def _endpoint_for_api(endpoint: str) -> str:
    return endpoint.lstrip("/")


def _bind_runninghub_policy(endpoint: dict) -> dict:
    payload: dict = {}
    policy = runninghub_policy(endpoint["endpoint"])
    # Fill required defaults from the endpoint definition first.
    for param in endpoint.get("params", []):
        if param.get("required") and "default" in param and param["default"] is not None:
            payload[param["key"]] = param["default"]
    for key, rule in policy.items():
        if "default" in rule:
            payload[key] = rule["default"]
    return payload


def _coerce_param(param: dict | None, value: str) -> object:
    if not param:
        return value
    kind = (param.get("type") or "").upper()
    if kind == "BOOLEAN":
        return value.lower() in ("1", "true", "yes", "on")
    if kind == "INT":
        try:
            return int(value)
        except ValueError:
            fail(f"参数 {param.get('key')} 需要整数")
    if kind == "FLOAT":
        try:
            return float(value)
        except ValueError:
            fail(f"参数 {param.get('key')} 需要数字")
    return value


def _validate_runninghub_policy(endpoint: dict, payload: dict) -> None:
    policy = runninghub_policy(endpoint["endpoint"])
    for key in ("resolution", "duration"):
        rule = policy.get(key)
        if not rule:
            continue
        value = payload.get(key)
        if value is None:
            payload[key] = rule.get("default")
            continue
        allowed = rule.get("allow")
        if allowed is not None:
            selected = next((item for item in allowed if str(item).lower() == str(value).lower()), None)
            if selected is None:
                fail(f"{endpoint['endpoint']} 的 {key} 只允许 {allowed}，收到 {value}")
            payload[key] = selected
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            fail(f"{endpoint['endpoint']} 的 {key} 需要数字")
        if rule.get("min") is not None and numeric < rule["min"]:
            fail(f"{endpoint['endpoint']} 的 {key} 最小为 {rule['min']}，收到 {value}")
        if rule.get("max") is not None and numeric > rule["max"]:
            fail(f"{endpoint['endpoint']} 的 {key} 最大为 {rule['max']}，收到 {value}")
        payload[key] = int(numeric) if numeric.is_integer() else numeric


def runninghub_upload(file_path: str) -> str:
    path = Path(file_path).expanduser()
    if not path.is_file():
        fail(f"文件不存在：{file_path}")
    boundary = "----digitalengine-" + uuid.uuid4().hex
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    ).encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        BASE_URL + "/runninghub/media/upload/binary",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key()}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
            "User-Agent": "digitalengine-skill/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            result = parse_response(resp.read())
    except urllib.error.HTTPError as exc:
        body = parse_response(exc.read())
        if exc.code == 400 and "valid JSON" in str(body):
            fail(
                "统一网关当前不接受 /runninghub/media/upload/binary 的 multipart 上传"
                "（HTTP 400: request body must be valid JSON）。"
                "请改用公开 HTTPS URL；5MB 以内的图片可直接传本地文件，脚本会转 data URI。"
            )
        raise ApiError(exc.code, body) from exc
    if not isinstance(result, dict) or result.get("code") not in (0, None):
        fail(f"上传失败：{describe_error(result)}")
    data = result.get("data") or {}
    url = data.get("download_url") if isinstance(data, dict) else None
    if not url:
        fail(f"上传失败：{describe_error(result)}")
    return str(url)


def runninghub_media(value: str, force_upload: bool = False) -> str:
    if value.startswith(("http://", "https://")):
        return value
    path = Path(value).expanduser()
    if not path.is_file():
        fail(f"文件不存在：{value}")
    if force_upload or path.stat().st_size > 5 * 1024 * 1024:
        return runninghub_upload(str(path))
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def runninghub_payload(endpoint: dict, args: argparse.Namespace) -> dict:
    payload = _bind_runninghub_policy(endpoint)
    params = {p["key"]: p for p in endpoint.get("params", [])}
    prompt_key = next(
        (
            key
            for key in ("prompt", "text_prompt", "lyrics", "description")
            if key in params
        ),
        None,
    )
    if args.prompt and prompt_key:
        payload[prompt_key] = args.prompt

    image_params = [p for p in endpoint.get("params", []) if p.get("type") == "IMAGE"]
    if args.image:
        multi = next((p for p in image_params if p.get("multiple")), None)
        if multi:
            payload[multi["key"]] = [runninghub_media(x) for x in args.image]
        else:
            for param, value in zip(image_params, args.image):
                payload[param["key"]] = runninghub_media(value, param["key"] in ("firstFrameUrl", "lastFrameUrl"))
    video_params = [p for p in endpoint.get("params", []) if p.get("type") == "VIDEO"]
    if args.video and video_params:
        multi = next((p for p in video_params if p.get("multiple")), None)
        if multi:
            payload[multi["key"]] = [runninghub_media(x, True) for x in args.video]
        else:
            payload[video_params[0]["key"]] = runninghub_media(args.video, True)
    audio_params = [p for p in endpoint.get("params", []) if p.get("type") == "AUDIO"]
    if args.audio and audio_params:
        multi = next((p for p in audio_params if p.get("multiple")), None)
        if multi:
            payload[multi["key"]] = [runninghub_media(x, True) for x in args.audio]
        else:
            payload[audio_params[0]["key"]] = runninghub_media(args.audio, True)

    for item in args.param or []:
        if "=" not in item:
            fail(f"--param 需要 key=value，收到 {item}")
        key, value = item.split("=", 1)
        payload[key] = _coerce_param(params.get(key), value)
    _validate_runninghub_policy(endpoint, payload)
    return payload


def runninghub_poll(task_id: str, interval: int = POLL_INTERVAL, timeout: int = 1800) -> dict:
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        try:
            result = request_json("POST", "/runninghub/query", {"taskId": task_id})
        except (ApiError, urllib.error.URLError) as exc:
            raise RunningHubTaskError(
                f"RunningHub 查询失败：{_runninghub_error_text(exc)}", task_id
            ) from exc
        if not isinstance(result, dict):
            raise RunningHubTaskError("RunningHub 查询返回格式异常", task_id, result)
        status = str(result.get("status") or "").upper()
        if status == "SUCCESS":
            return result
        if status == "FAILED":
            raise RunningHubTaskError(
                f"RunningHub 任务失败：{result.get('errorCode', '')} "
                f"{result.get('errorMessage', '')}".strip(),
                task_id,
                result,
            )
        time.sleep(interval)
    raise RunningHubTaskError(f"RunningHub 任务轮询超时：{task_id}", task_id)


def _runninghub_submit_and_wait(
    endpoint: str, payload: dict, poll_interval: int
) -> tuple[str, dict]:
    response = request_json("POST", "/runninghub/" + endpoint, payload)
    if not isinstance(response, dict):
        raise RunningHubTaskError("RunningHub 提交返回格式异常", None, response)
    task_id = response.get("taskId")
    if not task_id:
        raise RunningHubTaskError(
            f"RunningHub 未返回 taskId：{describe_error(response)}", None, response
        )
    task_id = str(task_id)
    if response.get("status") == "SUCCESS" and response.get("results"):
        return task_id, response
    return task_id, runninghub_poll(task_id, poll_interval)


def _runninghub_can_fallback(error: Exception) -> bool:
    if isinstance(error, RunningHubTaskError):
        return True
    if isinstance(error, ApiError):
        return error.status not in (401, 402)
    if isinstance(error, urllib.error.URLError):
        return True
    return False


def _one_line(value: object) -> str:
    return " ".join(str(value).split())


def _runninghub_error_text(error: Exception) -> str:
    if isinstance(error, ApiError):
        return f"HTTP {error.status}: {describe_error(error.body)}"
    if isinstance(error, RunningHubTaskError):
        return str(error)
    if isinstance(error, urllib.error.URLError):
        return f"网络请求失败：{error.reason}"
    return str(error)


def _result_files(result: dict, output_type: str) -> list[tuple[str, str, dict]]:
    results = result.get("results") or []
    if not isinstance(results, list) or not results:
        return []
    files = []
    for item in results:
        if not isinstance(item, dict):
            continue
        url = item.get("url") or item.get("outputUrl")
        if not url:
            continue
        ext = str(item.get("outputType") or "").strip().lstrip(".")
        if not ext:
            ext = {"image": "png", "video": "mp4", "audio": "mp3", "3d": "glb"}.get(
                output_type, "bin"
            )
        files.append((str(url), ext, item))
    return files


def cmd_runninghub_list(_: argparse.Namespace) -> None:
    data = runninghub_config()
    allowed = runninghub_allowed_static()
    for endpoint in data["endpoints"]:
        policy = data["policy"].get(endpoint["endpoint"], {})
        print(f"{endpoint['endpoint']:58} {endpoint.get('task',''):24} {endpoint.get('name_cn','')}")
        if policy:
            print("  policy:", json.dumps(policy, ensure_ascii=False))
    families = runninghub_low_price_families()
    if families:
        print("\n低价优先路由（优先低价版，失败自动回退官方稳定版）：")
        for family in families.values():
            preferred = family["preferred"]
            stable = family["stable"]
            print(
                f"  {family.get('label', family.get('stable'))}: "
                f"{preferred} -> {stable} "
                f"(preferred_allowed={'yes' if preferred in allowed else 'no'})"
            )


def cmd_runninghub_info(args: argparse.Namespace) -> None:
    endpoint = find_runninghub_endpoint(args.endpoint)
    family_entry = runninghub_family_for(endpoint["endpoint"])
    family = None
    if family_entry:
        family_key, family_data = family_entry
        family = {
            "key": family_key,
            **family_data,
            "preferred_allowed_in_catalog": family_data["preferred"]
            in runninghub_allowed_static(),
        }
    billing = (
        runninghub_config().get("billing", {}).get("estimates", {}).get(endpoint["endpoint"])
    )
    print(
        json_text(
            {
                **endpoint,
                "policy": runninghub_policy(endpoint["endpoint"]),
                "low_price_family": family,
                "billing_estimate": billing,
            }
        )
    )


def cmd_runninghub_run(args: argparse.Namespace) -> None:
    allowed = runninghub_allowed_live()
    candidates, route = runninghub_route_candidates(args.endpoint, allowed)
    if route.get("strategy") == "prefer_low_price_then_stable":
        print(
            "ROUTE_POLICY:"
            f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
            f"family={route.get('family')} "
            f"preferred={route.get('preferred')} "
            f"stable={route.get('stable')} "
            f"selected={route.get('selected')} "
            f"reason={route.get('reason')}"
        )
        if route.get("reason") == "low_price_endpoint_not_allowed":
            print(
                f"路由说明：低价版 {route.get('preferred')} 当前未被网关放行，"
                f"本次直接使用官方稳定版 {route.get('stable')}。"
            )
        else:
            print(
                f"路由说明：本次优先使用低价版 {route.get('preferred')}；"
                f"如失败将自动回退官方稳定版 {route.get('stable')}。"
            )
    else:
        print(
            "ROUTE_POLICY:"
            f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
            f"selected={route.get('selected')} reason=direct"
        )

    if args.estimate_only:
        estimate_args = argparse.Namespace(**vars(args))
        estimate_args.image = []
        estimate_args.video = []
        estimate_args.audio = []
        endpoint_def = find_runninghub_endpoint(candidates[0])
        estimate_payload = runninghub_payload(endpoint_def, estimate_args)
        print_runninghub_estimate(candidates[0], estimate_payload)
        return

    failed_attempts: list[tuple[str, str, str]] = []
    for index, candidate in enumerate(candidates):
        endpoint = find_runninghub_endpoint(candidate)
        payload = runninghub_payload(endpoint, args)
        print_runninghub_estimate(candidate, payload)
        task_id: str | None = None
        try:
            task_id, result = _runninghub_submit_and_wait(
                candidate, payload, args.poll_interval
            )
        except (ApiError, RunningHubTaskError, urllib.error.URLError) as exc:
            reason = _runninghub_error_text(exc)
            if task_id is None and isinstance(exc, RunningHubTaskError):
                task_id = exc.task_id
            if task_id:
                failed_attempts.append((task_id, candidate, reason))
            if index + 1 < len(candidates) and _runninghub_can_fallback(exc):
                print(
                    "FALLBACK:"
                    f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} "
                    f"from={candidate} to={candidates[index + 1]} "
                    f"reason={_one_line(reason)}"
                )
                continue
            for failed_task, failed_endpoint, failed_reason in failed_attempts:
                print(
                    f"FAILED_ATTEMPT:endpoint={failed_endpoint} "
                    f"task_id={failed_task} reason={_one_line(failed_reason)}"
                )
                print_runninghub_task_cost(failed_task, failed_endpoint)
            if isinstance(exc, ApiError):
                report_api_error(exc)
            if isinstance(exc, RunningHubTaskError):
                fail(str(exc))
            fail(f"网络请求失败：{exc.reason}")

        if not task_id:
            fail("RunningHub 未返回 taskId")
        print(f"ENDPOINT_USED:{candidate}")
        print(f"TASK_ID:{task_id}")
        for failed_task, failed_endpoint, failed_reason in failed_attempts:
            print(
                f"FAILED_ATTEMPT:endpoint={failed_endpoint} "
                f"task_id={failed_task} reason={_one_line(failed_reason)}"
            )
            print_runninghub_task_cost(failed_task, failed_endpoint)

        results = result.get("results") or []
        files = _result_files(result, endpoint.get("output_type") or "")
        if files:
            for file_index, (url, ext, _) in enumerate(files, 1):
                if len(files) == 1:
                    path = output_path(args.output, f"runninghub-{task_id}", f".{ext}")
                    if args.output and ext:
                        path = str(Path(path).with_suffix(f".{ext}"))
                elif args.output:
                    base = Path(args.output)
                    path = str(
                        base.with_name(f"{base.stem}_{file_index}").with_suffix(f".{ext}")
                    )
                else:
                    path = str(
                        Path(DEFAULT_OUTPUT_DIR)
                        / f"runninghub-{task_id}_{file_index}.{ext}"
                    )
                saved = download(url, path)
                print(f"OUTPUT_FILE:{saved}")
        else:
            item = results[0] if isinstance(results, list) and results else {}
            text = item.get("text") or item.get("content") or item.get("output")
            if text:
                print(text)
            else:
                print(json_text(result))
        usage = result.get("usage") or {}
        if isinstance(usage, dict) and usage.get("thirdPartyConsumeMoney") is not None:
            print(
                "UPSTREAM_THIRD_PARTY_COST:"
                f"{usage.get('thirdPartyConsumeMoney')} "
                "(上游字段，非数字引擎 API Router 积分/人民币口径)"
            )
        print_runninghub_task_cost(task_id, candidate)
        return
    fail("RunningHub 未执行任何可用端点")


def cmd_runninghub_query(args: argparse.Namespace) -> None:
    print(json_text(request_or_exit("POST", "/runninghub/query", {"taskId": args.task_id})))


def cmd_runninghub_upload(args: argparse.Namespace) -> None:
    print(json_text({"download_url": runninghub_upload(args.file)}))


# ---------------------------------------------------------------------------
# DeepSeek
# ---------------------------------------------------------------------------

def deepseek_chat(args: argparse.Namespace) -> None:
    if args.messages_json:
        messages = json.loads(args.messages_json)
    else:
        if not args.prompt:
            fail("deepseek chat 需要 --prompt 或 --messages-json")
        messages = []
        if args.system:
            messages.append({"role": "system", "content": args.system})
        messages.append({"role": "user", "content": args.prompt})
    payload: dict = {"model": args.model, "messages": messages, "stream": False}
    if args.max_tokens is not None:
        payload["max_tokens"] = args.max_tokens
    if args.temperature is not None:
        payload["temperature"] = args.temperature
    if args.thinking:
        payload["thinking"] = {"type": args.thinking}
    if args.reasoning_effort:
        payload["reasoning_effort"] = args.reasoning_effort
    if args.response_format:
        payload["response_format"] = {"type": args.response_format}
    result = request_or_exit("POST", "/deepseek/chat/completions", payload)
    if args.json:
        print(json_text(result))
        return
    if isinstance(result, dict):
        choices = result.get("choices") or []
        if choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            print(message.get("content") or "")
            return
    print(json_text(result))


def deepseek_search(args: argparse.Namespace) -> None:
    payload: dict = {"query": args.query}
    if args.count is not None:
        payload["count"] = args.count
    if args.need_content:
        payload["need_content"] = True
    if args.ori_question:
        payload["ori_question"] = args.ori_question
    if args.localization:
        payload["localization"] = args.localization
    print(json_text(request_or_exit("POST", "/deepseek/v1/tools/search", payload)))


def deepseek_fetch(args: argparse.Namespace) -> None:
    print(json_text(request_or_exit("POST", "/deepseek/v1/tools/fetch", {"url": args.url})))


# ---------------------------------------------------------------------------
# Firecrawl
# ---------------------------------------------------------------------------

def firecrawl_scrape(args: argparse.Namespace) -> None:
    payload = {
        "url": args.url,
        "formats": [{"type": args.format}],
        "onlyMainContent": args.only_main_content,
    }
    if args.wait_for is not None:
        payload["waitFor"] = args.wait_for
    if args.timeout is not None:
        payload["timeout"] = args.timeout
    if args.options_json:
        payload.update(json.loads(args.options_json))
    print(json_text(request_or_exit("POST", "/firecrawl/v2/scrape", payload, timeout=180)))


def firecrawl_search(args: argparse.Namespace) -> None:
    payload: dict = {"query": args.query, "limit": args.limit}
    if args.scrape:
        payload["scrapeOptions"] = {"formats": [{"type": "markdown"}]}
    if args.options_json:
        payload.update(json.loads(args.options_json))
    print(json_text(request_or_exit("POST", "/firecrawl/v2/search", payload, timeout=180)))


def firecrawl_crawl(args: argparse.Namespace) -> None:
    payload: dict = {"url": args.url}
    if args.prompt:
        payload["prompt"] = args.prompt
    if args.limit is not None:
        payload["limit"] = args.limit
    if args.options_json:
        payload.update(json.loads(args.options_json))
    print(json_text(request_or_exit("POST", "/firecrawl/v2/crawl", payload, timeout=180)))


def firecrawl_map(args: argparse.Namespace) -> None:
    payload: dict = {"url": args.url}
    if args.search:
        payload["search"] = args.search
    if args.limit is not None:
        payload["limit"] = args.limit
    print(json_text(request_or_exit("POST", "/firecrawl/v2/map", payload, timeout=180)))


# ---------------------------------------------------------------------------
# Seedance
# ---------------------------------------------------------------------------

def seedance_policy(model: str) -> dict:
    models = load_capabilities()["seedance"]["models"]
    return models.get(model) or models["default"]


def seedance_create(args: argparse.Namespace) -> None:
    policy = seedance_policy(args.model)
    resolution_rule = policy["resolution"]
    duration_rule = policy["duration"]
    resolution = args.resolution or resolution_rule["default"]
    selected = next(
        (v for v in resolution_rule["allow"] if v.lower() == resolution.lower()), None
    )
    if not selected:
        fail(f"{args.model} 的 resolution 只允许 {resolution_rule['allow']}，收到 {resolution}")
    duration = duration_rule["default"] if args.duration is None else args.duration
    if duration < duration_rule["min"] or duration > duration_rule["max"]:
        fail(
            f"{args.model} 的 duration 范围为 {duration_rule['min']}..{duration_rule['max']}，"
            f"收到 {duration}"
        )
    content: list[dict] = [{"type": "text", "text": args.prompt}]
    if args.first_frame:
        content.append({"type": "image_url", "image_url": {"url": args.first_frame}, "role": "first_frame"})
    if args.last_frame:
        content.append({"type": "image_url", "image_url": {"url": args.last_frame}, "role": "last_frame"})
    for url in args.image or []:
        content.append({"type": "image_url", "image_url": {"url": url}, "role": "reference_image"})
    for url in args.reference_video or []:
        content.append({"type": "video_url", "video_url": {"url": url}, "role": "reference_video"})
    for url in args.audio or []:
        content.append({"type": "audio_url", "audio_url": {"url": url}, "role": "reference_audio"})
    payload: dict = {
        "model": args.model,
        "content": content,
        "resolution": selected,
        "duration": duration,
    }
    if args.ratio:
        payload["ratio"] = args.ratio
    if args.generate_audio is not None:
        payload["generate_audio"] = args.generate_audio
    if args.watermark is not None:
        payload["watermark"] = args.watermark
    if args.callback_url:
        payload["callback_url"] = args.callback_url
    if args.omni_reference_task_type:
        payload["omni_reference_task_type"] = args.omni_reference_task_type
    seedance_path = "/seedance/api/v3/contents/generations/tasks"
    if not args.json:
        print_historical_estimate("seedance", seedance_path)
    result = request_or_exit("POST", seedance_path, payload)
    if args.json:
        print(json_text(result))
        return
    if not isinstance(result, dict):
        fail("Seedance 提交返回格式异常")
    task_id = result.get("id")
    video_url = result.get("video_url") or ((result.get("content") or {}).get("video_url"))
    if not task_id and video_url:
        path = output_path(args.output, "seedance-result", ".mp4")
        print(f"OUTPUT_FILE:{download(video_url, path)}")
        return
    if not task_id:
        fail(f"Seedance 未返回任务 ID：{describe_error(result)}")
    print(f"TASK_ID:{task_id}")
    if not args.wait:
        print(
            "COST_REPORT:"
            f"skill={SKILL_SCOPE} platform={PLATFORM_SCOPE} channel=seedance "
            f"path={seedance_path} task_id={task_id} status=pending"
        )
        print(
            "实际消耗：digitalengine-api（API Router / seedance）任务尚未完成，"
            "完成后再按 /me/usage 查询实扣积分。"
        )
        return
    started = time.monotonic()
    while time.monotonic() - started < 1800:
        current = request_or_exit("GET", f"{seedance_path}/{task_id}")
        if not isinstance(current, dict):
            fail("Seedance 查询返回格式异常")
        status = str(current.get("status") or "").lower()
        if status in ("succeeded", "success"):
            url = current.get("video_url") or ((current.get("content") or {}).get("video_url"))
            if not url:
                fail(f"Seedance 任务成功但没有 video_url：{describe_error(current)}")
            path = output_path(args.output, f"seedance-{task_id}", ".mp4")
            print(f"OUTPUT_FILE:{download(url, path)}")
            print_generic_task_cost("seedance", seedance_path, str(task_id))
            return
        if status in ("failed", "cancelled", "expired", "canceled"):
            print_generic_task_cost("seedance", seedance_path, str(task_id))
            fail(f"Seedance 任务失败：{describe_error(current)}")
        time.sleep(args.poll_interval)
    fail(f"Seedance 任务轮询超时：{task_id}")


def seedance_query(args: argparse.Namespace) -> None:
    print(
        json_text(
            request_or_exit(
                "GET", f"/seedance/api/v3/contents/generations/tasks/{args.task_id}"
            )
        )
    )


def seedance_models(_: argparse.Namespace) -> None:
    print(json_text(load_capabilities()["seedance"]))


# ---------------------------------------------------------------------------
# RunningHub LLM
# ---------------------------------------------------------------------------

def runninghub_llm_chat(args: argparse.Namespace) -> None:
    messages = []
    if args.system:
        messages.append({"role": "system", "content": args.system})
    messages.append({"role": "user", "content": args.prompt})
    payload: dict = {"model": args.model, "messages": messages, "stream": False}
    if args.max_tokens is not None:
        payload["max_tokens"] = args.max_tokens
    if args.temperature is not None:
        payload["temperature"] = args.temperature
    if args.tools_json:
        payload["tools"] = json.loads(args.tools_json)
    result = request_or_exit("POST", "/runninghub-llm/chat/completions", payload)
    if args.json:
        print(json_text(result))
        return
    if isinstance(result, dict):
        choices = result.get("choices") or []
        if choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            print(message.get("content") or "")
            return
    print(json_text(result))


def runninghub_llm_models(_: argparse.Namespace) -> None:
    data = request_or_exit("GET", "/runninghub-llm/models")
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        for model in data["data"]:
            caps = model.get("capabilities") or {}
            flags = ",".join(k for k, v in caps.items() if v is True)
            print(f"{model.get('id')}\t{model.get('context_length', '')}\t{flags}")
    else:
        print(json_text(data))


# ---------------------------------------------------------------------------
# MiMo
# ---------------------------------------------------------------------------

def mimo_chat(args: argparse.Namespace) -> None:
    messages = []
    if args.system:
        messages.append({"role": "system", "content": args.system})
    messages.append({"role": "user", "content": args.prompt})
    payload: dict = {"model": args.model, "messages": messages, "stream": False}
    if args.max_completion_tokens is not None:
        payload["max_completion_tokens"] = args.max_completion_tokens
    if args.temperature is not None:
        payload["temperature"] = args.temperature
    if args.top_p is not None:
        payload["top_p"] = args.top_p
    if args.thinking:
        payload["thinking"] = {"type": args.thinking}
    result = request_or_exit("POST", "/mimo/chat/completions", payload)
    if args.json:
        print(json_text(result))
        return
    if isinstance(result, dict):
        choices = result.get("choices") or []
        if choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            print(message.get("content") or "")
            return
    print(json_text(result))


def mimo_tts(args: argparse.Namespace) -> None:
    messages = []
    if args.style:
        messages.append({"role": "user", "content": args.style})
    messages.append({"role": "assistant", "content": args.text})
    audio: dict = {"format": args.format}
    if args.model == "mimo-v2.5-tts":
        audio["voice"] = args.voice or "mimo_default"
    elif args.model == "mimo-v2.5-tts-voiceclone":
        if not args.voice:
            fail("mimo-v2.5-tts-voiceclone 需要 --voice 传入音频样本 base64")
        audio["voice"] = args.voice
    elif args.model == "mimo-v2.5-tts-voicedesign":
        if not args.style:
            fail("mimo-v2.5-tts-voicedesign 需要 --style 描述音色")
    else:
        fail(f"不支持的 MiMo TTS 模型：{args.model}")
    payload = {"model": args.model, "messages": messages, "audio": audio, "stream": False}
    mimo_path = "/mimo/chat/completions"
    before_id = 0
    if not args.json:
        before_id = latest_usage_id("mimo", mimo_path)
        print_historical_estimate("mimo", mimo_path)
    result = request_or_exit("POST", mimo_path, payload, timeout=180)
    if args.json:
        print(json_text(result))
        return
    try:
        data = result["choices"][0]["message"]["audio"]["data"]
    except (KeyError, IndexError, TypeError):
        fail(f"MiMo TTS 未返回 audio.data：{describe_error(result)}")
    path = output_path(args.output, "mimo-tts", f".{args.format}")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(base64.b64decode(data))
    print(f"OUTPUT_FILE:{Path(path).resolve()}")
    print_latest_usage_cost("mimo", mimo_path, before_id)


def mimo_asr(args: argparse.Namespace) -> None:
    path = Path(args.file).expanduser()
    if not path.is_file():
        fail(f"文件不存在：{args.file}")
    fmt = path.suffix.lower().lstrip(".")
    if fmt == "mp3":
        mime = "audio/mp3"
    elif fmt in ("wav", "wave"):
        fmt, mime = "wav", "audio/wav"
    else:
        fail("MiMo ASR 仅支持 mp3/wav")
    data_url = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    payload = {
        "model": args.model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "input_audio", "input_audio": {"data": data_url, "format": fmt}}
                ],
            }
        ],
        "asr_options": {"language": args.language},
        "stream": False,
    }
    print(json_text(request_or_exit("POST", "/mimo/chat/completions", payload, timeout=180)))


# ---------------------------------------------------------------------------
# Seed-Audio
# ---------------------------------------------------------------------------

def _decode_json_stream(text: str) -> list[object]:
    decoder = json.JSONDecoder()
    items = []
    index = 0
    while index < len(text):
        while index < len(text) and text[index].isspace():
            index += 1
        if index >= len(text):
            break
        try:
            item, next_index = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            break
        items.append(item)
        index = next_index
    return items


def seed_audio_headers() -> dict:
    return {
        "Content-Type": "application/json",
        "X-Api-Key": api_key(),
        "X-Api-Resource-Id": "seed-tts-2.0",
        "X-Api-Request-Id": str(uuid.uuid4()),
        "Accept": "application/json",
        "User-Agent": "digitalengine-skill/1.0",
    }


def seed_audio_tts(args: argparse.Namespace) -> None:
    req_params: dict = {
        "text": args.text,
        "speaker": args.speaker,
        "audio_params": {
            "format": args.format,
            "sample_rate": args.sample_rate,
        },
    }
    if args.speech_rate is not None:
        req_params["audio_params"]["speech_rate"] = args.speech_rate
    if args.context_text:
        req_params["post_process"] = {"context_texts": args.context_text}
    payload = {"req_params": req_params}
    base = BASE_URL + "/seed-audio/api/v3/tts"
    path = output_path(args.output, "seed-audio", f".{args.format}")
    if len(args.text) <= 150:
        api_path = "/seed-audio/api/v3/tts/unidirectional"
        before_id = latest_usage_id("seed-audio", api_path)
        print_historical_estimate("seed-audio", api_path)
        req = urllib.request.Request(
            base + "/unidirectional",
            data=json.dumps(payload, ensure_ascii=False).encode(),
            headers=seed_audio_headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                text = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raise ApiError(exc.code, parse_response(exc.read())) from exc
        chunks = []
        for item in _decode_json_stream(text):
            if not isinstance(item, dict):
                continue
            code = item.get("code")
            if code not in (0, 20000000):
                fail(f"Seed-Audio 合成失败：{describe_error(item)}")
            if isinstance(item.get("data"), str) and item["data"]:
                chunks.append(base64.b64decode(item["data"]))
        if not chunks:
            fail("Seed-Audio 未返回音频数据")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"".join(chunks))
        print(f"OUTPUT_FILE:{Path(path).resolve()}")
        print_latest_usage_cost("seed-audio", api_path, before_id)
        return
    submit_path = "/seed-audio/api/v3/tts/submit"
    print_historical_estimate("seed-audio", submit_path)
    submit = request_json("POST", submit_path, payload, auth=False, headers=seed_audio_headers())
    if not isinstance(submit, dict) or submit.get("code") != 20000000:
        fail(f"Seed-Audio 提交失败：{describe_error(submit)}")
    task_id = (submit.get("data") or {}).get("task_id")
    if not task_id:
        fail(f"Seed-Audio 未返回 task_id：{describe_error(submit)}")
    print(f"TASK_ID:{task_id}")
    started = time.monotonic()
    while time.monotonic() - started < 900:
        query = request_json(
            "POST",
            "/seed-audio/api/v3/tts/query",
            {"task_id": task_id},
            auth=False,
            headers=seed_audio_headers(),
        )
        if not isinstance(query, dict) or query.get("code") != 20000000:
            fail(f"Seed-Audio 查询失败：{describe_error(query)}")
        data = query.get("data") or {}
        status = data.get("task_status")
        if status == 2:
            audio_url = data.get("audio_url")
            if not audio_url:
                fail("Seed-Audio 成功但没有 audio_url")
            print(f"OUTPUT_FILE:{download(audio_url, path)}")
            print_generic_task_cost("seed-audio", submit_path, str(task_id))
            return
        if status == 3:
            print_generic_task_cost("seed-audio", submit_path, str(task_id))
            fail(f"Seed-Audio 任务失败：{describe_error(data)}")
        time.sleep(10)
    fail(f"Seed-Audio 查询超时：{task_id}")


# ---------------------------------------------------------------------------
# CosyVoice
# ---------------------------------------------------------------------------

def cosyvoice_customization(action: str, **fields) -> dict:
    payload = {"model": "voice-enrollment", "input": {"action": action, **fields}}
    result = request_or_exit(
        "POST", "/cosyvoice/api/v1/services/audio/tts/customization", payload, timeout=120
    )
    if not isinstance(result, dict):
        fail("CosyVoice 返回格式异常")
    return result


def cosyvoice_clone(args: argparse.Namespace) -> None:
    api_path = "/cosyvoice/api/v1/services/audio/tts/customization"
    before_id = latest_usage_id("cosyvoice", api_path)
    print_historical_estimate("cosyvoice", api_path)
    result = cosyvoice_customization(
        "create_voice",
        target_model=args.target_model,
        prefix=args.prefix,
        url=args.audio_url,
    )
    print(json_text(result))
    print_latest_usage_cost("cosyvoice", api_path, before_id)


def cosyvoice_voices(args: argparse.Namespace) -> None:
    result = cosyvoice_customization(
        "list_voice",
        target_model=args.target_model,
        page_index=args.page_index,
        page_size=args.page_size,
    )
    print(json_text(result))


def cosyvoice_tts(args: argparse.Namespace) -> None:
    input_data: dict = {
        "text": args.text,
        "voice": args.voice_id,
        "format": args.format,
        "sample_rate": args.sample_rate,
    }
    if args.rate != 1.0:
        input_data["rate"] = args.rate
    payload = {"model": args.model, "input": input_data}
    api_path = "/cosyvoice/api/v1/services/audio/tts/SpeechSynthesizer"
    before_id = latest_usage_id("cosyvoice", api_path)
    print_historical_estimate("cosyvoice", api_path)
    req = urllib.request.Request(
        BASE_URL + api_path,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={
            "Authorization": f"Bearer {api_key()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-DashScope-SSE": "enable",
            "User-Agent": "digitalengine-skill/1.0",
        },
        method="POST",
    )
    audio = bytearray()
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            for raw in resp:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if not data:
                    continue
                try:
                    item = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if not isinstance(item, dict):
                    continue
                if item.get("code"):
                    fail(f"CosyVoice 合成失败：{describe_error(item)}")
                output = item.get("output") or {}
                audio_obj = output.get("audio") if isinstance(output, dict) else None
                if isinstance(audio_obj, dict) and isinstance(audio_obj.get("data"), str):
                    audio.extend(base64.b64decode(audio_obj["data"]))
    except urllib.error.HTTPError as exc:
        raise ApiError(exc.code, parse_response(exc.read())) from exc
    if not audio:
        fail("CosyVoice 未返回音频数据")
    path = output_path(args.output, "cosyvoice", f".{args.format}")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(bytes(audio))
    print(f"OUTPUT_FILE:{Path(path).resolve()}")
    print_latest_usage_cost("cosyvoice", api_path, before_id)


# ---------------------------------------------------------------------------
# Yidev MuseTalk
# ---------------------------------------------------------------------------

def yidev_submit(args: argparse.Namespace) -> None:
    payload = {
        "callback_url": args.callback_url,
        "video_url": args.video_url,
        "audio_url": args.audio_url,
    }
    api_path = "/yidev/app/human/human/Musetalk/direct"
    before_id = latest_usage_id("yidev", api_path)
    print_historical_estimate("yidev", api_path)
    result = request_or_exit("POST", api_path, payload)
    print(json_text(result))
    print_latest_usage_cost("yidev", api_path, before_id)


def yidev_query(args: argparse.Namespace) -> None:
    query = urllib.parse.urlencode({"task_id": args.task_id})
    print(json_text(request_or_exit("GET", f"/yidev/app/human/human/Musetalk/task?{query}")))


# ---------------------------------------------------------------------------
# TikHub
# ---------------------------------------------------------------------------

def tikhub_path(path: str) -> str:
    if not path.startswith("/api/v1/"):
        fail("TikHub path 必须以 /api/v1/ 开头")
    if path.startswith("/api/v1/tikhub/user/"):
        fail("TikHub 账户/用量接口不开放")
    return "/tikhub" + path


def tikhub_get(args: argparse.Namespace) -> None:
    params = []
    for item in args.param or []:
        if "=" not in item:
            fail(f"--param 需要 key=value，收到 {item}")
        key, value = item.split("=", 1)
        params.append((key, value))
    suffix = "?" + urllib.parse.urlencode(params) if params else ""
    print(
        json_text(
            request_or_exit(
                "GET",
                tikhub_path(args.path) + suffix,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            )
        )
    )


def tikhub_post(args: argparse.Namespace) -> None:
    payload = json.loads(args.json) if args.json else {}
    for item in args.param or []:
        if "=" not in item:
            fail(f"--param 需要 key=value，收到 {item}")
        key, value = item.split("=", 1)
        payload[key] = value
    print(
        json_text(
            request_or_exit(
                "POST",
                tikhub_path(args.path),
                payload,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            )
        )
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="输出原始 JSON")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DigitalEngine API Router client")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("me", help="查看 key 的渠道、模型和余额").set_defaults(func=cmd_me)
    p_usage = sub.add_parser("usage", help="查看用量与退款")
    p_usage.add_argument("--limit", type=int)
    p_usage.add_argument("--before-id", type=int)
    p_usage.add_argument("--channel")
    p_usage.add_argument("--since")
    p_usage.set_defaults(func=cmd_usage)
    p_models = sub.add_parser("models", help="查看模型列表")
    p_models.add_argument("--channel", choices=["deepseek", "runninghub-llm", "mimo"])
    p_models.add_argument("--include-me", action="store_true")
    p_models.set_defaults(func=cmd_models)

    # DeepSeek
    p_ds = sub.add_parser("deepseek", help="DeepSeek 对话、搜索、抓取")
    ds = p_ds.add_subparsers(dest="subcommand", required=True)
    p = ds.add_parser("chat")
    p.add_argument("--model", default="deepseek-flash")
    p.add_argument("--prompt")
    p.add_argument("--system")
    p.add_argument("--messages-json")
    p.add_argument("--max-tokens", type=int)
    p.add_argument("--temperature", type=float)
    p.add_argument("--thinking", choices=["enabled", "disabled"])
    p.add_argument("--reasoning-effort", choices=["none", "low", "high", "max"])
    p.add_argument("--response-format", choices=["text", "json_object"])
    add_common(p)
    p.set_defaults(func=deepseek_chat)
    p = ds.add_parser("search")
    p.add_argument("--query", required=True)
    p.add_argument("--count", type=int, default=5)
    p.add_argument("--need-content", action="store_true")
    p.add_argument("--ori-question")
    p.add_argument("--localization")
    p.set_defaults(func=deepseek_search)
    p = ds.add_parser("fetch")
    p.add_argument("--url", required=True)
    p.set_defaults(func=deepseek_fetch)

    # Firecrawl
    p_fc = sub.add_parser("firecrawl", help="Firecrawl 抓取和搜索")
    fc = p_fc.add_subparsers(dest="subcommand", required=True)
    p = fc.add_parser("scrape")
    p.add_argument("--url", required=True)
    p.add_argument("--format", default="markdown")
    p.add_argument("--only-main-content", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--wait-for", type=int)
    p.add_argument("--timeout", type=int)
    p.add_argument("--options-json")
    p.set_defaults(func=firecrawl_scrape)
    p = fc.add_parser("search")
    p.add_argument("--query", required=True)
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--scrape", action="store_true")
    p.add_argument("--options-json")
    p.set_defaults(func=firecrawl_search)
    p = fc.add_parser("crawl")
    p.add_argument("--url", required=True)
    p.add_argument("--prompt")
    p.add_argument("--limit", type=int)
    p.add_argument("--options-json")
    p.set_defaults(func=firecrawl_crawl)
    p = fc.add_parser("map")
    p.add_argument("--url", required=True)
    p.add_argument("--search")
    p.add_argument("--limit", type=int)
    p.set_defaults(func=firecrawl_map)

    # Seedance
    p_sd = sub.add_parser("seedance", help="Seedance 视频生成")
    sd = p_sd.add_subparsers(dest="subcommand", required=True)
    p = sd.add_parser("create")
    p.add_argument("--model", required=True)
    p.add_argument("--prompt", required=True)
    p.add_argument("--image", action="append")
    p.add_argument("--first-frame")
    p.add_argument("--last-frame")
    p.add_argument("--reference-video", action="append")
    p.add_argument("--audio", action="append")
    p.add_argument("--resolution")
    p.add_argument("--ratio")
    p.add_argument("--duration", type=int)
    p.add_argument("--generate-audio", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--watermark", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--callback-url")
    p.add_argument("--omni-reference-task-type", choices=["auto", "reference", "edit", "extend"])
    p.add_argument("--poll-interval", type=int, default=POLL_INTERVAL)
    p.add_argument("--output", "-o")
    p.add_argument("--wait", action=argparse.BooleanOptionalAction, default=True)
    add_common(p)
    p.set_defaults(func=seedance_create)
    p = sd.add_parser("query")
    p.add_argument("--task-id", required=True)
    p.set_defaults(func=seedance_query)
    p = sd.add_parser("models")
    p.set_defaults(func=seedance_models)

    # RunningHub
    p_rh = sub.add_parser("runninghub", help="RunningHub 14 个放行端点")
    rh = p_rh.add_subparsers(dest="subcommand", required=True)
    rh.add_parser("list").set_defaults(func=cmd_runninghub_list)
    p = rh.add_parser("info")
    p.add_argument("endpoint")
    p.set_defaults(func=cmd_runninghub_info)
    p = rh.add_parser("run")
    p.add_argument("endpoint")
    p.add_argument("--prompt")
    p.add_argument("--image", action="append")
    p.add_argument("--video", action="append")
    p.add_argument("--audio", action="append")
    p.add_argument("--param", action="append")
    p.add_argument("--poll-interval", type=int, default=POLL_INTERVAL)
    p.add_argument("--output", "-o")
    p.add_argument(
        "--estimate-only",
        action="store_true",
        help="只输出数字引擎 API Router 的预计积分与人民币，不提交生成任务",
    )
    p.set_defaults(func=cmd_runninghub_run)
    p = rh.add_parser("query")
    p.add_argument("--task-id", required=True)
    p.set_defaults(func=cmd_runninghub_query)
    p = rh.add_parser("upload")
    p.add_argument("--file", required=True)
    p.set_defaults(func=cmd_runninghub_upload)

    # RunningHub LLM
    p_rl = sub.add_parser("runninghub-llm", help="RunningHub LLM")
    rl = p_rl.add_subparsers(dest="subcommand", required=True)
    p = rl.add_parser("chat")
    p.add_argument("--model", default="google/gemini-3.7-flash")
    p.add_argument("--prompt", required=True)
    p.add_argument("--system")
    p.add_argument("--max-tokens", type=int)
    p.add_argument("--temperature", type=float)
    p.add_argument("--tools-json")
    add_common(p)
    p.set_defaults(func=runninghub_llm_chat)
    p = rl.add_parser("models")
    p.set_defaults(func=runninghub_llm_models)

    # MiMo
    p_mm = sub.add_parser("mimo", help="MiMo 对话、TTS、ASR")
    mm = p_mm.add_subparsers(dest="subcommand", required=True)
    p = mm.add_parser("chat")
    p.add_argument("--model", default="mimo-v2.6-flash")
    p.add_argument("--prompt", required=True)
    p.add_argument("--system")
    p.add_argument("--max-completion-tokens", type=int)
    p.add_argument("--temperature", type=float)
    p.add_argument("--top-p", type=float)
    p.add_argument("--thinking", choices=["enabled", "disabled"])
    add_common(p)
    p.set_defaults(func=mimo_chat)
    p = mm.add_parser("tts")
    p.add_argument("--model", default="mimo-v2.5-tts")
    p.add_argument("--text", required=True)
    p.add_argument("--voice")
    p.add_argument("--style")
    p.add_argument("--format", default="mp3", choices=["wav", "mp3", "pcm", "pcm16"])
    p.add_argument("--output", "-o")
    add_common(p)
    p.set_defaults(func=mimo_tts)
    p = mm.add_parser("asr")
    p.add_argument("--file", required=True)
    p.add_argument("--model", default="mimo-v2.5-asr")
    p.add_argument("--language", default="auto", choices=["auto", "zh", "en"])
    p.set_defaults(func=mimo_asr)

    # Seed-Audio
    p_sa = sub.add_parser("seed-audio", help="Seed-Audio TTS")
    sa = p_sa.add_subparsers(dest="subcommand", required=True)
    p = sa.add_parser("tts")
    p.add_argument("--text", required=True)
    p.add_argument("--speaker", default="zh_female_vv_uranus_bigtts")
    p.add_argument("--format", default="mp3")
    p.add_argument("--sample-rate", type=int, default=24000)
    p.add_argument("--speech-rate", type=int, default=0)
    p.add_argument("--context-text", action="append")
    p.add_argument("--output", "-o")
    p.set_defaults(func=seed_audio_tts)

    # CosyVoice
    p_cv = sub.add_parser("cosyvoice", help="CosyVoice 声音复刻与合成")
    cv = p_cv.add_subparsers(dest="subcommand", required=True)
    p = cv.add_parser("clone")
    p.add_argument("--audio-url", required=True)
    p.add_argument("--prefix", required=True)
    p.add_argument("--target-model", default="cosyvoice-v3-plus")
    p.set_defaults(func=cosyvoice_clone)
    p = cv.add_parser("voices")
    p.add_argument("--target-model", default="cosyvoice-v3-plus")
    p.add_argument("--page-index", type=int, default=0)
    p.add_argument("--page-size", type=int, default=100)
    p.set_defaults(func=cosyvoice_voices)
    p = cv.add_parser("tts")
    p.add_argument("--text", required=True)
    p.add_argument("--voice-id", required=True)
    p.add_argument("--model", default="cosyvoice-v3-plus")
    p.add_argument("--format", default="mp3")
    p.add_argument("--sample-rate", type=int, default=24000)
    p.add_argument("--rate", type=float, default=1.0)
    p.add_argument("--output", "-o")
    p.set_defaults(func=cosyvoice_tts)

    # Yidev
    p_yv = sub.add_parser("yidev", help="Yidev MuseTalk")
    yv = p_yv.add_subparsers(dest="subcommand", required=True)
    p = yv.add_parser("submit")
    p.add_argument("--video-url", required=True)
    p.add_argument("--audio-url", required=True)
    p.add_argument("--callback-url", default="https://www.baidu.com")
    p.set_defaults(func=yidev_submit)
    p = yv.add_parser("query")
    p.add_argument("--task-id", required=True)
    p.set_defaults(func=yidev_query)

    # TikHub
    p_th = sub.add_parser("tikhub", help="TikHub 数据接口")
    th = p_th.add_subparsers(dest="subcommand", required=True)
    p = th.add_parser("get")
    p.add_argument("path")
    p.add_argument("--param", action="append")
    p.set_defaults(func=tikhub_get)
    p = th.add_parser("post")
    p.add_argument("path")
    p.add_argument("--json")
    p.add_argument("--param", action="append")
    p.set_defaults(func=tikhub_post)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except ApiError as exc:
        report_api_error(exc)
    except urllib.error.URLError as exc:
        fail(f"网络请求失败：{exc.reason}")


if __name__ == "__main__":
    main()
