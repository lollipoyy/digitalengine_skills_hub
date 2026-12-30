#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MiniMax H3 视频生成 V2 —— 六个接口的统一命令行封装。

子命令 -> 接口
  generate     POST   /v2/video_generation              创建视频生成任务
  query        GET    /v2/query/video_generation/{id}   查询单个任务
  list         GET    /v2/query/video_generation        查询任务列表
  delete       DELETE /v2/video_generation/{id}         取消 / 删除任务
  context-ir   POST   /v2/h3_context_ir                 创建 H3-Context-IR 任务（只出增强提示词）
  regenerate   POST   /v2/video_regeneration            创建视频再生成任务（768P -> 2K）
  wait         轮询 query 直到终态
  download     下载任务产物（或任意 URL）
  config       查看 / 初始化配置（endpoint、密钥、画质策略）

画质锁定：除 regenerate（官方仅支持 2K，需 --allow-2k 显式放行）外，
resolution 一律压到该模型允许的最低档（480P 优先，其次 768P），永不发 2K。

endpoint 可换：config.json 的 base_url / paths 可整体或单条替换，也可用
--base-url 或 MINIMAX_API_BASE 临时覆盖。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

SKILL_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = SKILL_DIR / "config.json"
EXAMPLE_CONFIG = SKILL_DIR / "config.example.json"

DEFAULT_BASE_URL = "https://api.minimax.cn"

DEFAULT_PATHS: Dict[str, str] = {
    "create": "/v2/video_generation",
    "query": "/v2/query/video_generation/{task_id}",
    "list": "/v2/query/video_generation",
    "delete": "/v2/video_generation/{task_id}",
    "context_ir": "/v2/h3_context_ir",
    "regenerate": "/v2/video_regeneration",
}

# 分辨率档位：数值越小画质越低、越便宜
RESOLUTION_RANK = {"480P": 0, "768P": 1, "2K": 2}

MODELS: Dict[str, Dict[str, Any]] = {
    "MiniMax-H3": {"resolutions": ["768P", "2K"], "duration": (4, 15), "adaptive": True},
    "MiniMax-H3-Highspeed": {"resolutions": ["480P", "768P"], "duration": (4, 15), "adaptive": True},
    "MiniMax-H3-Lite": {"resolutions": ["480P", "768P"], "duration": (4, 15), "adaptive": False},
    "MiniMax-H3-Max": {"resolutions": ["480P", "768P"], "duration": (5, 15), "adaptive": True},
}
DEFAULT_MODEL = "MiniMax-H3-Highspeed"

RATIOS = ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
TERMINAL_STATUSES = {"succeeded", "failed", "cancelled"}

ROLE_LIMITS = {"first_frame": 1, "last_frame": 1, "base_video": 1,
               "reference_image": 9, "reference_video": 3, "reference_audio": 3}
MEDIA_LIMIT_MB = {"image": 30, "video": 50, "audio": 15}
I2V_ROLES = {"first_frame", "last_frame"}
REF_ROLES = {"reference_image", "reference_video", "reference_audio"}

MIME_BY_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
}

ERROR_HINTS = {
    "1004": "API Key 无效或没带上：检查 MINIMAX_API_KEY / config.json 的 api_key。",
    "1008": "账户余额不足：需要先在平台按量购买 H3 的 API 额度。",
    "1002": "触发限流：稍后重试，或降低并发。",
    "1026": "提示词或素材被判定为敏感内容：改写提示词后重试。",
    "1000": "服务端内部错误：可重试一次；持续失败请携带 request_id 反馈。",
    "2013": "参数错误：常见于 content 缺非空 text、模型/分辨率/时长组合不受支持（网关会返回“视频模型尚未开放”）。",
}


class UsageError(Exception):
    """调用方参数问题（退出码 2）。"""


class ApiError(Exception):
    """服务端返回错误（退出码 1）。"""

    def __init__(self, status: Optional[int], message: str, payload: Any = None,
                 request_id: Optional[str] = None, hint: Optional[str] = None):
        self.status = status
        self.message = message
        self.payload = payload
        self.request_id = request_id
        self.hint = hint
        super().__init__(message)


def log(msg: str) -> None:
    print(f"[mmh3] {msg}", file=sys.stderr, flush=True)


def billing_scope_for(base_url: str) -> Dict[str, Any]:
    url = (base_url or "").lower()
    if "metaso.cn" in url:
        platform = "metaso 独立网关"
    elif "api.minimax.cn" in url:
        platform = "MiniMax 官方平台"
    else:
        platform = "自定义 MiniMax 网关"
    return {
        "skill": "minimax-h3-video",
        "platform": platform,
        "namespace": "minimax-h3-video",
        "separate_from": ["digitalengine-api", "API Router"],
        "points_reported": False,
        "note": "本技能独立计费，不查询或引用 digitalengine-api / API Router 积分，也不套用其 20:1 换算。",
    }


_CURRENT_BILLING_SCOPE: Dict[str, Any] = billing_scope_for("")


def emit(data: Dict[str, Any], code: int = 0) -> int:
    payload = dict(data)
    payload.setdefault("billing_scope", dict(_CURRENT_BILLING_SCOPE))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def fail(message: str, code: int = 1, **extra: Any) -> int:
    payload: Dict[str, Any] = {"ok": False, "error": message}
    payload.update(extra)
    payload.setdefault("billing_scope", dict(_CURRENT_BILLING_SCOPE))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


# --------------------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------------------- #

def _read_config_file(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise UsageError(f"配置文件读取失败：{path} ({exc})")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UsageError(f"配置文件不是合法 JSON：{path} ({exc})")
    if not isinstance(data, dict):
        raise UsageError(f"配置文件顶层必须是对象：{path}")
    return data


def _clean_secret(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    value = value.strip()
    if not value or value.startswith("<") or value.lower() in {"your_api_key", "none", "changeme"}:
        return None
    return value


def load_settings(args: argparse.Namespace) -> Dict[str, Any]:
    global _CURRENT_BILLING_SCOPE
    cfg_path = Path(os.environ.get("MINIMAX_H3_CONFIG") or CONFIG_PATH)
    cfg = _read_config_file(cfg_path)

    paths = dict(DEFAULT_PATHS)
    if isinstance(cfg.get("paths"), dict):
        for key, val in cfg["paths"].items():
            if isinstance(val, str) and val.strip():
                paths[key] = val.strip()

    api_key = _clean_secret(os.environ.get("MINIMAX_API_KEY")) or _clean_secret(cfg.get("api_key"))
    if not api_key and cfg.get("api_key_file"):
        key_file = Path(os.path.expanduser(str(cfg["api_key_file"])))
        if key_file.is_file():
            api_key = _clean_secret(key_file.read_text(encoding="utf-8").strip())

    base_url = (
        getattr(args, "base_url", None)
        or os.environ.get("MINIMAX_API_BASE")
        or cfg.get("base_url")
        or DEFAULT_BASE_URL
    )
    _CURRENT_BILLING_SCOPE = billing_scope_for(str(base_url).rstrip("/"))

    proxy = (
        getattr(args, "proxy", None)
        or os.environ.get("MINIMAX_API_PROXY")
        or cfg.get("proxy")
        or None
    )

    specs: Dict[str, Dict[str, Any]] = {name: dict(spec) for name, spec in MODELS.items()}
    raw_specs = cfg.get("model_specs")
    if isinstance(raw_specs, dict) and raw_specs:
        # config 里给了 model_specs 就视为完整清单：未列出的模型不可用
        specs = {}
        for name, patch in raw_specs.items():
            if not isinstance(patch, dict):
                continue
            base = dict(MODELS.get(str(name), {"resolutions": ["480P"], "duration": (4, 15), "adaptive": True}))
            if isinstance(patch.get("resolutions"), list) and patch["resolutions"]:
                base["resolutions"] = [str(r).upper() for r in patch["resolutions"]]
            duration = patch.get("duration")
            if isinstance(duration, list) and len(duration) == 2:
                base["duration"] = (int(duration[0]), int(duration[1]))
            if isinstance(patch.get("adaptive"), bool):
                base["adaptive"] = patch["adaptive"]
            specs[str(name)] = base

    return {
        "config_path": str(cfg_path),
        "base_url": str(base_url).rstrip("/"),
        "billing_scope": dict(_CURRENT_BILLING_SCOPE),
        "api_key": api_key,
        "proxy": proxy,
        "auth_header": cfg.get("auth_header") or "Authorization",
        "auth_scheme": cfg.get("auth_scheme", "Bearer"),
        "headers": cfg.get("headers") if isinstance(cfg.get("headers"), dict) else {},
        "paths": paths,
        "model_specs": specs,
        "quality_lock": bool(cfg.get("quality_lock", True)),
        "default_model": cfg.get("default_model") or DEFAULT_MODEL,
        "default_ratio": cfg.get("default_ratio") or "16:9",
        "default_fast_mode": (cfg.get("default_fast_mode")
                              if isinstance(cfg.get("default_fast_mode"), bool) else None),
        "http_timeout": float(cfg.get("http_timeout", 60)),
        "retries": int(cfg.get("retries", 2)),
        "allow_2k": bool(cfg.get("allow_2k", False)),
    }


def build_url(settings: Dict[str, Any], op: str, **kwargs: Any) -> str:
    template = settings["paths"].get(op) or DEFAULT_PATHS[op]
    if template.startswith(("http://", "https://")):
        url = template
    else:
        url = settings["base_url"] + "/" + template.lstrip("/")
    try:
        return url.format(**kwargs)
    except KeyError as exc:
        raise UsageError(f"paths.{op} 缺少占位符：{exc}")


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #

RETRY_STATUS = {429, 500, 502, 503, 504, 529}


def _opener(proxy: Optional[str]):
    handlers: List[Any] = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def _error_from_payload(payload: Any) -> tuple[str, Optional[str], Optional[str]]:
    message = ""
    request_id = None
    hint = None
    if isinstance(payload, dict):
        err = payload.get("error")
        request_id = payload.get("request_id")
        if isinstance(err, dict):
            message = str(err.get("message") or "")
            code = str(err.get("code") or "")
            if not code:
                match = re.search(r"\((\d{3,5})\)\s*$", message)
                if match:
                    code = match.group(1)
            hint = ERROR_HINTS.get(code)
        elif isinstance(err, str):
            message = err
        if not message:
            message = str(payload.get("message") or payload.get("msg") or "").strip()
    if not message:
        message = str(payload)
    return message, request_id, hint


def http_json(settings: Dict[str, Any], method: str, url: str,
              query: Optional[List[tuple]] = None, body: Optional[Dict[str, Any]] = None,
              timeout: Optional[float] = None) -> Dict[str, Any]:
    if not settings["api_key"]:
        raise UsageError(
            "缺少 API Key：设置环境变量 MINIMAX_API_KEY，或在 "
            f"{settings['config_path']} 里写 api_key / api_key_file。"
        )

    if query:
        sep = "&" if urllib.parse.urlparse(url).query else "?"
        url = url + sep + urllib.parse.urlencode(query, doseq=True)

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        settings["auth_header"]: f"{settings['auth_scheme']} {settings['api_key']}".strip(),
    }
    for key, val in (settings["headers"] or {}).items():
        headers[str(key)] = str(val)

    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    timeout = timeout or settings["http_timeout"]
    attempts = max(0, int(settings["retries"])) + 1
    last_exc: Optional[Exception] = None

    for attempt in range(attempts):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with _opener(settings["proxy"]).open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                status = resp.status
            if not raw.strip():
                return {}
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                raise ApiError(status, f"返回内容不是 JSON：{raw[:500]}", raw)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                payload: Any = json.loads(raw)
            except json.JSONDecodeError:
                payload = raw
            message, request_id, hint = _error_from_payload(payload)
            if exc.code in RETRY_STATUS and attempt < attempts - 1:
                delay = 2 ** (attempt + 1)
                log(f"HTTP {exc.code}，{delay}s 后重试（{attempt + 2}/{attempts}）：{message}")
                time.sleep(delay)
                continue
            raise ApiError(exc.code, message, payload, request_id, hint)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt < attempts - 1:
                delay = 2 ** (attempt + 1)
                log(f"网络错误，{delay}s 后重试（{attempt + 2}/{attempts}）：{exc}")
                time.sleep(delay)
                continue
            raise ApiError(None, f"网络请求失败：{exc}（如本机走 Clash，可设 MINIMAX_API_PROXY=http://127.0.0.1:7897）")

    raise ApiError(None, f"网络请求失败：{last_exc}")


def download_url(settings: Dict[str, Any], url: str, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, method="GET")
    with _opener(settings["proxy"]).open(req, timeout=300) as resp:
        tmp = out_path.with_suffix(out_path.suffix + ".part")
        with open(tmp, "wb") as fh:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
    tmp.replace(out_path)
    return out_path


# --------------------------------------------------------------------------- #
# 素材 / content
# --------------------------------------------------------------------------- #

def resolve_media(value: str, kind: str, where: str) -> str:
    value = value.strip()
    if not value:
        raise UsageError(f"{where} 为空。")
    if value.startswith(("http://", "https://", "mm_file://", "data:")):
        return value

    path = Path(os.path.expanduser(value))
    if not path.is_file():
        raise UsageError(f"{where} 既不是公网 URL / mm_file:// / data URI，也不是存在的文件：{value}")

    ext = path.suffix.lower()
    mime = MIME_BY_EXT.get(ext)
    if not mime:
        raise UsageError(f"{where} 不支持的扩展名 {ext}（图片 jpg/jpeg/png/webp/heic/heif；视频 mp4/mov；音频 wav/mp3）")
    if not mime.startswith(kind + "/"):
        raise UsageError(f"{where} 需要 {kind}，但 {path.name} 是 {mime}")

    size_mb = path.stat().st_size / (1024 * 1024)
    limit = MEDIA_LIMIT_MB[kind]
    if size_mb > limit:
        raise UsageError(f"{where} 文件 {size_mb:.1f} MB 超过上限 {limit} MB，请先上传到公网 URL 或 mm_file://")
    if size_mb > 6:
        log(f"注意：{path.name} 有 {size_mb:.1f} MB，base64 会放大约 33%，建议改用公网 URL")
    blob = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{blob}"


def make_item(kind: str, url: str, role: Optional[str]) -> Dict[str, Any]:
    item: Dict[str, Any] = {"type": kind + "_url", kind + "_url": {"url": url}}
    if role:
        item["role"] = role
    return item


def read_text_input(args: argparse.Namespace) -> str:
    text = None
    if getattr(args, "prompt_file", None):
        p = Path(os.path.expanduser(args.prompt_file))
        if not p.is_file():
            raise UsageError(f"--prompt-file 不存在：{p}")
        text = p.read_text(encoding="utf-8-sig")
    elif getattr(args, "prompt", None):
        text = args.prompt
    if text is None or not text.strip():
        raise UsageError("缺少提示词：用 --prompt 或 --prompt-file 传入（必填，且不能为空）。")
    text = text.strip()
    if len(text) > 7000:
        raise UsageError(f"单个 text 最多 7000 字符，当前 {len(text)}。")
    return text


def build_content(args: argparse.Namespace) -> List[Dict[str, Any]]:
    if getattr(args, "content_file", None):
        p = Path(os.path.expanduser(args.content_file))
        if not p.is_file():
            raise UsageError(f"--content-file 不存在：{p}")
        try:
            content = json.loads(p.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise UsageError(f"--content-file 不是合法 JSON：{exc}")
        if not isinstance(content, list) or not content:
            raise UsageError("--content-file 必须是非空数组。")
        return content

    content: List[Dict[str, Any]] = [{"type": "text", "text": read_text_input(args)}]

    if getattr(args, "first_frame", None):
        content.append(make_item("image", resolve_media(args.first_frame, "image", "--first-frame"), "first_frame"))
    if getattr(args, "last_frame", None):
        content.append(make_item("image", resolve_media(args.last_frame, "image", "--last-frame"), "last_frame"))
    for value in getattr(args, "ref_image", None) or []:
        content.append(make_item("image", resolve_media(value, "image", "--ref-image"), "reference_image"))
    for value in getattr(args, "ref_video", None) or []:
        content.append(make_item("video", resolve_media(value, "video", "--ref-video"), "reference_video"))
    for value in getattr(args, "ref_audio", None) or []:
        content.append(make_item("audio", resolve_media(value, "audio", "--ref-audio"), "reference_audio"))
    return content


def validate_content(content: List[Dict[str, Any]]) -> str:
    texts = [c for c in content if c.get("type") == "text" and str(c.get("text") or "").strip()]
    if not texts:
        raise UsageError("content 里必须有一个非空 text（prompt 必填）。")

    roles = [c.get("role") for c in content if c.get("type") != "text"]
    counts: Dict[str, int] = {}
    for role in roles:
        if role:
            counts[role] = counts.get(role, 0) + 1
    for role, limit in ROLE_LIMITS.items():
        if counts.get(role, 0) > limit:
            raise UsageError(f"role={role} 最多 {limit} 个，当前 {counts[role]} 个。")

    has_i2v = any(r in I2V_ROLES for r in roles)
    has_ref = any(r in REF_ROLES for r in roles)
    has_base = "base_video" in roles
    if has_i2v and has_ref:
        raise UsageError("图生视频（first_frame/last_frame）与多模态参考（reference_*）互斥，不能混用。")
    if counts.get("last_frame") and not counts.get("first_frame") and has_i2v:
        log("提示：只给了尾帧（last_frame），按文档这是合法的尾帧模式。")
    for item in content:
        kind = item.get("type")
        if kind in {"video_url", "audio_url"} and not has_ref and not has_base:
            raise UsageError(f"{kind} 只能用于多模态参考场景（role=reference_video / reference_audio）或再生成的 base_video。")

    size_mb = len(json.dumps(content, ensure_ascii=False).encode("utf-8")) / (1024 * 1024)
    if size_mb > 64:
        raise UsageError(f"请求体约 {size_mb:.1f} MB，超过 64 MB 上限；大文件请用公网 URL。")

    if not has_i2v and not has_ref:
        return "t2va"
    return "i2va" if has_i2v else "r2va"


def set_dotted(obj: Dict[str, Any], dotted: str, raw_value: str) -> None:
    parts = dotted.split(".")
    cur = obj
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = coerce_value(raw_value)


def coerce_value(text: str) -> Any:
    low = text.lower()
    if low in {"true", "false"}:
        return low == "true"
    if low in {"null", "none"}:
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    if text[:1] in {"[", "{"}:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    return text


def apply_overrides(payload: Dict[str, Any], pairs: Optional[List[str]]) -> None:
    for pair in pairs or []:
        if "=" not in pair:
            raise UsageError(f"--set 需要 key=value 形式，收到：{pair}")
        key, value = pair.split("=", 1)
        set_dotted(payload, key.strip(), value.strip())


# --------------------------------------------------------------------------- #
# 画质策略
# --------------------------------------------------------------------------- #

def model_spec(model: str, settings: Dict[str, Any]) -> Dict[str, Any]:
    specs = settings["model_specs"]
    spec = specs.get(model)
    if not spec:
        raise UsageError(
            f"不支持的模型 {model}；可选：{', '.join(specs)}（可在 config.json 的 model_specs 里扩展）"
        )
    return spec


def lowest_resolution(model: str, settings: Dict[str, Any]) -> str:
    allowed = model_spec(model, settings)["resolutions"]
    return min(allowed, key=lambda r: RESOLUTION_RANK.get(r, 99))


def enforce_resolution(model: str, requested: Optional[str], settings: Dict[str, Any]) -> str:
    allowed = model_spec(model, settings)["resolutions"]
    lowest = lowest_resolution(model, settings)
    quality_lock = settings["quality_lock"]
    if requested:
        requested = requested.upper()
        if requested not in RESOLUTION_RANK:
            raise UsageError(f"resolution 只能是 {', '.join(RESOLUTION_RANK)}，收到：{requested}")
    if not quality_lock:
        chosen = requested or lowest
        if chosen not in allowed:
            raise UsageError(f"{model} 只支持 {'/'.join(allowed)}，收到：{chosen}")
        return chosen
    if requested and requested != lowest:
        log(f"画质锁定：{model} 请求 {requested}，已压到最低档 {lowest}。")
    return lowest


# --------------------------------------------------------------------------- #
# 输出整形
# --------------------------------------------------------------------------- #

def task_from_response(resp: Dict[str, Any]) -> Dict[str, Any]:
    if isinstance(resp.get("task"), dict):
        return resp["task"]
    return resp


def task_id_from_response(resp: Dict[str, Any]) -> Optional[str]:
    if resp.get("task_id"):
        return str(resp["task_id"])
    if isinstance(resp.get("task"), dict) and resp["task"].get("id"):
        return str(resp["task"]["id"])
    if resp.get("id"):
        return str(resp["id"])
    return None


def poll_task(settings: Dict[str, Any], task_id: str, interval: float, timeout: float,
              verbose: bool = False) -> Dict[str, Any]:
    deadline = time.time() + timeout
    url = build_url(settings, "query", task_id=urllib.parse.quote(task_id, safe=""))
    last: Dict[str, Any] = {}
    while True:
        resp = http_json(settings, "GET", url)
        last = task_from_response(resp)
        status = last.get("status")
        if verbose:
            log(f"{task_id} -> {status}")
        if status in TERMINAL_STATUSES:
            return last
        if time.time() >= deadline:
            raise ApiError(None, f"等待超时（{timeout:.0f}s），任务 {task_id} 仍在 {status}", last)
        time.sleep(interval)


def maybe_download(settings: Dict[str, Any], task: Dict[str, Any], target: Optional[str]) -> Optional[str]:
    if not target:
        return None
    url = (task.get("content") or {}).get("url") if isinstance(task.get("content"), dict) else None
    if not url:
        log("任务没有 content.url，跳过下载。")
        return None
    out = Path(os.path.expanduser(target))
    if out.is_dir():
        suffix = Path(urllib.parse.urlparse(url).path).suffix or ".mp4"
        out = out / f"{task.get('id') or 'output'}{suffix}"
    path = download_url(settings, url, out)
    return str(path)


# --------------------------------------------------------------------------- #
# 命令
# --------------------------------------------------------------------------- #

def add_content_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--prompt", "-p", help="提示词（必填，与 --prompt-file 二选一）")
    parser.add_argument("--prompt-file", help="从 UTF-8 文件读提示词")
    parser.add_argument("--first-frame", help="首帧图片：URL / mm_file:// / data URI / 本地文件")
    parser.add_argument("--last-frame", help="尾帧图片（需与 --first-frame 成对）")
    parser.add_argument("--ref-image", action="append", help="参考图，可重复（≤9）")
    parser.add_argument("--ref-video", action="append", help="参考视频，可重复（≤3，mp4/mov）")
    parser.add_argument("--ref-audio", action="append", help="参考音频，可重复（≤3，wav/mp3）")
    parser.add_argument("--content-file", help="高级用法：直接给 content 数组 JSON 文件（忽略其它 content 参数）")


def add_common_output_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--wait", action="store_true", help="提交后轮询到终态")
    parser.add_argument("--poll", type=float, default=5.0, help="轮询间隔秒，默认 5")
    parser.add_argument("--timeout", type=float, default=900.0, help="轮询总超时秒，默认 900")
    parser.add_argument("--download", metavar="DIR|FILE", help="成功后下载产物（目录或文件路径）")
    parser.add_argument("--verbose", "-v", action="store_true", help="把状态变化打到 stderr")


def add_network_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--base-url", help="临时覆盖 endpoint（如 https://my-gateway.example.com/minimax）")
    parser.add_argument("--proxy", help="仅为本次请求设置代理，如 http://127.0.0.1:7897")


def log_billing_scope(settings: Dict[str, Any]) -> None:
    scope = settings["billing_scope"]
    log(
        "billing_scope=minimax-h3-video/"
        f"{scope['platform']}；独立平台计费，不与 digitalengine-api / API Router 积分混用。"
    )


def cmd_generate(args: argparse.Namespace) -> int:
    settings = load_settings(args)
    model = args.model or settings["default_model"]
    spec = model_spec(model, settings)
    content = build_content(args)
    scene = validate_content(content)

    if scene == "i2va":
        ratio = "adaptive"
        if args.ratio and args.ratio != "adaptive":
            log(f"图生视频的 ratio 由首/尾帧决定，忽略 --ratio {args.ratio}")
    elif scene == "r2va":
        ratio = args.ratio or "adaptive"
        if ratio == "adaptive" and not spec["adaptive"]:
            ratio = settings["default_ratio"]
            log(f"{model} 不支持 adaptive，改用 {ratio}")
    else:
        ratio = args.ratio or settings["default_ratio"]
        if ratio == "adaptive":
            raise UsageError("文生视频 ratio 必填且不能为 adaptive，例如 --ratio 16:9")

    if ratio not in RATIOS:
        raise UsageError(f"ratio 只能是 {', '.join(RATIOS)}，收到：{ratio}")

    lo, hi = spec["duration"]
    duration = args.duration if args.duration is not None else lo
    if not lo <= duration <= hi:
        raise UsageError(f"{model} 的 duration 取值范围 {lo}~{hi}，收到：{duration}")

    resolution = enforce_resolution(model, args.resolution, settings)

    payload: Dict[str, Any] = {
        "model": model,
        "content": content,
        "resolution": resolution,
        "duration": duration,
        "ratio": ratio,
    }
    if args.generate_audio is not None:
        payload["generate_audio"] = bool(args.generate_audio)
    if args.callback_url:
        payload["callback_url"] = args.callback_url
    if args.aigc_watermark:
        payload["aigc_watermark"] = True
    if args.response_format:
        payload["response_format"] = args.response_format
    fast_mode = args.fast_mode if args.fast_mode is not None else settings["default_fast_mode"]
    if fast_mode is not None:
        payload["fast_mode"] = bool(fast_mode)
    if args.prompt_expansion:
        payload["extra"] = {"prompt_expansion_mode": args.prompt_expansion}
    apply_overrides(payload, args.set)

    if model != "MiniMax-H3-Max" and isinstance(payload.get("extra"), dict):
        log(f"extra 仅 MiniMax-H3-Max 支持，已移除（{model}）")
        payload.pop("extra", None)
    # 锁定画质：--set 也可能改到 resolution，这里再压一次
    payload["resolution"] = enforce_resolution(model, payload.get("resolution"), settings)
    # 硬性要求：fast_mode 恒为 false（--fast-mode / config.default_fast_mode / --set 一律覆盖）
    if payload.get("fast_mode") is not False:
        log("fast_mode 已强制为 false（硬性要求），忽略传入值。")
    payload["fast_mode"] = False

    if args.dry_run:
        return emit({"ok": True, "dry_run": True, "endpoint": build_url(settings, "create"),
                     "base_url": settings["base_url"], "payload": payload})

    log_billing_scope(settings)
    resp = http_json(settings, "POST", build_url(settings, "create"), body=payload)
    task_id = task_id_from_response(resp)
    result: Dict[str, Any] = {
        "ok": True,
        "command": "generate",
        "model": model,
        "resolution": resolution,
        "duration": duration,
        "ratio": ratio,
        "scene": scene,
        "task_id": task_id,
        "response": resp,
    }
    if args.wait and task_id:
        task = poll_task(settings, task_id, args.poll, args.timeout, args.verbose)
        result["task"] = task
        downloaded = maybe_download(settings, task, args.download)
        if downloaded:
            result["file"] = downloaded
    elif args.download:
        log("未加 --wait，先不下载；拿到终态任务后再执行 download。")
    return emit(result)


def cmd_query(args: argparse.Namespace) -> int:
    settings = load_settings(args)
    url = build_url(settings, "query", task_id=urllib.parse.quote(args.task_id, safe=""))
    if args.dry_run:
        return emit({"ok": True, "dry_run": True, "endpoint": url, "base_url": settings["base_url"]})

    if args.wait:
        task = poll_task(settings, args.task_id, args.poll, args.timeout, args.verbose)
        result: Dict[str, Any] = {"ok": True, "command": "query", "task_id": args.task_id, "task": task}
        downloaded = maybe_download(settings, task, args.download)
        if downloaded:
            result["file"] = downloaded
        return emit(result)

    resp = http_json(settings, "GET", url)
    task = task_from_response(resp)
    result = {"ok": True, "command": "query", "task_id": args.task_id, "task": task, "response": resp}
    if task.get("status") == "succeeded":
        downloaded = maybe_download(settings, task, args.download)
        if downloaded:
            result["file"] = downloaded
    return emit(result)


def cmd_list(args: argparse.Namespace) -> int:
    settings = load_settings(args)
    query: List[tuple] = []
    if args.page_num is not None:
        query.append(("page_num", args.page_num))
    if args.page_size is not None:
        query.append(("page_size", args.page_size))
    if args.status:
        query.append(("filter.status", args.status))
    if args.task_type:
        query.append(("filter.task_type", args.task_type))
    if args.model:
        query.append(("filter.model", args.model))
    for task_id in args.task_ids or []:
        query.append(("filter.task_ids", task_id))

    url = build_url(settings, "list")
    if args.dry_run:
        preview = url + ("&" if urllib.parse.urlparse(url).query else "?") + urllib.parse.urlencode(query, doseq=True) if query else url
        return emit({"ok": True, "dry_run": True, "endpoint": preview, "base_url": settings["base_url"]})

    resp = http_json(settings, "GET", url, query=query)
    return emit({"ok": True, "command": "list", "total": resp.get("total"),
                 "items": resp.get("items", []), "response": resp})


def cmd_delete(args: argparse.Namespace) -> int:
    settings = load_settings(args)
    url = build_url(settings, "delete", task_id=urllib.parse.quote(args.task_id, safe=""))
    if args.dry_run:
        return emit({"ok": True, "dry_run": True, "endpoint": url, "base_url": settings["base_url"]})
    resp = http_json(settings, "DELETE", url)
    return emit({"ok": True, "command": "delete", "task_id": args.task_id,
                 "action": resp.get("action"), "status": resp.get("status"), "response": resp})


def cmd_context_ir(args: argparse.Namespace) -> int:
    settings = load_settings(args)
    model = args.model or "MiniMax-H3"
    if model != "MiniMax-H3":
        raise UsageError("H3-Context-IR 目前只支持 MiniMax-H3。")
    spec = model_spec(model, settings)
    content = build_content(args)
    scene = validate_content(content)

    lo, hi = spec["duration"]
    duration = args.duration if args.duration is not None else lo
    if not lo <= duration <= hi:
        raise UsageError(f"duration 取值范围 {lo}~{hi}，收到：{duration}")

    payload: Dict[str, Any] = {"model": model, "content": content, "duration": duration}
    if args.ratio:
        if args.ratio not in RATIOS:
            raise UsageError(f"ratio 只能是 {', '.join(RATIOS)}，收到：{args.ratio}")
        payload["ratio"] = args.ratio
    elif scene == "i2va":
        payload["ratio"] = "adaptive"
    else:
        payload["ratio"] = settings["default_ratio"]
    apply_overrides(payload, args.set)

    if args.dry_run:
        return emit({"ok": True, "dry_run": True, "endpoint": build_url(settings, "context_ir"),
                     "base_url": settings["base_url"], "payload": payload})

    log_billing_scope(settings)
    resp = http_json(settings, "POST", build_url(settings, "context_ir"), body=payload)
    task_id = task_id_from_response(resp)
    result: Dict[str, Any] = {"ok": True, "command": "context-ir", "scene": scene,
                              "task_id": task_id, "response": resp}
    if args.wait and task_id:
        task = poll_task(settings, task_id, args.poll, args.timeout, args.verbose)
        result["task"] = task
        prompt = (task.get("content") or {}).get("prompt") if isinstance(task.get("content"), dict) else None
        if prompt:
            result["prompt"] = prompt
    return emit(result)


def cmd_regenerate(args: argparse.Namespace) -> int:
    settings = load_settings(args)
    model = "MiniMax-H3"

    allow = args.allow_2k or settings["allow_2k"]
    if not allow:
        raise UsageError(
            "视频再生成接口官方只支持 2K（不支持低画质）。本技能默认锁最低画质，因此拒绝执行；"
            "确认要按 2K 计费请加 --allow-2k。"
        )

    if args.source_task_id and (args.base_video or args.content_file):
        raise UsageError("--source-task-id 不能与 --base-video / --content-file 同时使用。")
    if not (args.source_task_id or args.base_video or args.content_file):
        raise UsageError("给 --source-task-id，或 --base-video / --content-file。")

    payload: Dict[str, Any] = {"model": model, "resolution": "2K"}
    if args.source_task_id:
        payload["source_task_id"] = args.source_task_id
    else:
        if args.content_file:
            content = build_content(args)
            if not any(c.get("role") == "base_video" for c in content):
                raise UsageError("--content-file 里必须有一个 role=base_video 的 video_url 项。")
        else:
            if not args.base_video:
                raise UsageError("给 --base-video（或 --content-file），或改用 --source-task-id。")
            content = build_content(args)
            content.append(make_item("video", resolve_media(args.base_video, "video", "--base-video"), "base_video"))
        validate_content(content)
        payload["content"] = content

    if args.generate_audio is not None:
        payload["generate_audio"] = bool(args.generate_audio)
    if args.callback_url:
        payload["callback_url"] = args.callback_url
    if args.aigc_watermark:
        payload["aigc_watermark"] = True
    apply_overrides(payload, args.set)
    payload["resolution"] = "2K"
    if payload.get("fast_mode") is not False:
        log("fast_mode 已强制为 false（硬性要求），忽略传入值。")
    payload["fast_mode"] = False

    if args.dry_run:
        return emit({"ok": True, "dry_run": True, "endpoint": build_url(settings, "regenerate"),
                     "base_url": settings["base_url"], "payload": payload,
                     "warning": "再生成固定 2K，成本高于低画质生成。"})

    log_billing_scope(settings)
    resp = http_json(settings, "POST", build_url(settings, "regenerate"), body=payload)
    task_id = task_id_from_response(resp)
    result: Dict[str, Any] = {"ok": True, "command": "regenerate", "model": model,
                              "resolution": "2K", "task_id": task_id, "response": resp}
    if args.wait and task_id:
        task = poll_task(settings, task_id, args.poll, args.timeout, args.verbose)
        result["task"] = task
        downloaded = maybe_download(settings, task, args.download)
        if downloaded:
            result["file"] = downloaded
    return emit(result)


def cmd_wait(args: argparse.Namespace) -> int:
    settings = load_settings(args)
    task = poll_task(settings, args.task_id, args.poll, args.timeout, args.verbose)
    result: Dict[str, Any] = {"ok": True, "command": "wait", "task_id": args.task_id, "task": task}
    downloaded = maybe_download(settings, task, args.download)
    if downloaded:
        result["file"] = downloaded
    return emit(result)


def cmd_download(args: argparse.Namespace) -> int:
    settings = load_settings(args)
    url = args.url
    task_id = args.task_id
    if not url:
        if not task_id:
            raise UsageError("给 --task-id 或 --url。")
        resp = http_json(settings, "GET", build_url(settings, "query", task_id=urllib.parse.quote(task_id, safe="")))
        task = task_from_response(resp)
        if task.get("status") != "succeeded":
            raise UsageError(f"任务 {task_id} 当前状态 {task.get('status')}，没有可下载的产物。")
        url = (task.get("content") or {}).get("url")
        if not url:
            raise UsageError(f"任务 {task_id} 未返回 content.url。")
    if not args.out:
        raise UsageError("给 --out 指定保存路径（目录或文件）。")
    out = Path(os.path.expanduser(args.out))
    if out.is_dir():
        suffix = Path(urllib.parse.urlparse(url).path).suffix or ".mp4"
        out = out / f"{task_id or 'output'}{suffix}"
    path = download_url(settings, url, out)
    return emit({"ok": True, "command": "download", "file": str(path), "url": url})


def cmd_config(args: argparse.Namespace) -> int:
    if args.init:
        if CONFIG_PATH.exists() and not args.force:
            raise UsageError(f"{CONFIG_PATH} 已存在；要覆盖请加 --force。")
        if EXAMPLE_CONFIG.is_file():
            CONFIG_PATH.write_text(EXAMPLE_CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            CONFIG_PATH.write_text(json.dumps({
                "base_url": DEFAULT_BASE_URL,
                "api_key": "",
                "quality_lock": True,
                "default_model": DEFAULT_MODEL,
                "default_ratio": "16:9",
                "encoding": "utf-8",
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        return emit({"ok": True, "created": str(CONFIG_PATH)})

    settings = load_settings(args)
    return emit({
        "ok": True,
        "command": "config",
        "config_path": settings["config_path"],
        "base_url": settings["base_url"],
        "api_key_present": bool(settings["api_key"]),
        "proxy": settings["proxy"],
        "quality_lock": settings["quality_lock"],
        "allow_2k": settings["allow_2k"],
        "default_model": settings["default_model"],
        "default_ratio": settings["default_ratio"],
        "paths": settings["paths"],
        "model_specs": settings["model_specs"],
        "lowest_resolution_by_model": {
            model: lowest_resolution(model, settings) for model in settings["model_specs"]
        },
    })


# --------------------------------------------------------------------------- #
# 参数
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mmh3",
        description="MiniMax H3 视频生成 V2：创建 / 查询 / 列表 / 取消删除 / Context-IR / 再生成",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="画质锁定：默认把 resolution 压到最低档（480P 优先），永不发 2K；"
               "再生成接口官方只支持 2K，需 --allow-2k。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("generate", help="POST /v2/video_generation 创建视频生成任务")
    add_content_args(p)
    p.add_argument("--model", help=f"默认取 config.default_model（当前 {DEFAULT_MODEL}）")
    p.add_argument("--resolution", help="480P / 768P / 2K；开启画质锁时会被压到最低档")
    p.add_argument("--duration", type=int, help="秒，H3 系 4~15（Max 为 5~15）")
    p.add_argument("--ratio", help="adaptive / 21:9 / 16:9 / 4:3 / 1:1 / 3:4 / 9:16")
    p.add_argument("--generate-audio", dest="generate_audio", action="store_true", default=None, help="输出有声视频（默认有声）")
    p.add_argument("--no-audio", dest="generate_audio", action="store_false", help="输出无声视频")
    p.add_argument("--callback-url", help="任务状态回调地址")
    p.add_argument("--aigc-watermark", action="store_true", help="加 AIGC 水印")
    p.add_argument("--response-format", choices=["task", "flat"], help="响应格式，默认 task")
    p.add_argument("--fast-mode", dest="fast_mode", action="store_true", default=None,
                   help="已废弃：fast_mode 被硬性锁定为 false，传 true 会被覆盖")
    p.add_argument("--no-fast-mode", dest="fast_mode", action="store_false",
                   help="显式写 fast_mode=false（默认即如此，恒为 false）")
    p.add_argument("--prompt-expansion", choices=["disabled", "balanced", "quality"], help="仅 MiniMax-H3-Max 支持")
    p.add_argument("--set", action="append", metavar="KEY=VALUE", help="追加/覆盖请求字段，如 extra.prompt_expansion_mode=disabled")
    p.add_argument("--dry-run", action="store_true", help="只打印最终 payload，不调用接口")
    add_common_output_args(p)
    add_network_args(p)
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("query", help="GET /v2/query/video_generation/{task_id} 查询单个任务")
    p.add_argument("task_id")
    p.add_argument("--wait", action="store_true", help="轮询到终态")
    p.add_argument("--poll", type=float, default=5.0)
    p.add_argument("--timeout", type=float, default=900.0)
    p.add_argument("--download", metavar="DIR|FILE")
    p.add_argument("--verbose", "-v", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    add_network_args(p)
    p.set_defaults(func=cmd_query)

    p = sub.add_parser("list", help="GET /v2/query/video_generation 查询任务列表")
    p.add_argument("--page-num", type=int, default=1)
    p.add_argument("--page-size", type=int, default=20)
    p.add_argument("--status", choices=["queued", "running", "succeeded", "failed", "cancelled"])
    p.add_argument("--task-type", choices=["generation", "h3_context_ir", "regeneration"])
    p.add_argument("--model", help="按模型过滤，如 MiniMax-H3-Highspeed")
    p.add_argument("--task-id", dest="task_ids", action="append", help="按任务 ID 过滤，可重复")
    p.add_argument("--dry-run", action="store_true")
    add_network_args(p)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("delete", help="DELETE /v2/video_generation/{task_id} 取消(queued)或删除(succeeded/failed)")
    p.add_argument("task_id")
    p.add_argument("--dry-run", action="store_true")
    add_network_args(p)
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("context-ir", help="POST /v2/h3_context_ir 只生成结构化增强提示词")
    add_content_args(p)
    p.add_argument("--model", choices=["MiniMax-H3"], default="MiniMax-H3")
    p.add_argument("--duration", type=int)
    p.add_argument("--ratio")
    p.add_argument("--set", action="append", metavar="KEY=VALUE")
    p.add_argument("--wait", action="store_true")
    p.add_argument("--poll", type=float, default=5.0)
    p.add_argument("--timeout", type=float, default=900.0)
    p.add_argument("--download", metavar="DIR|FILE")
    p.add_argument("--verbose", "-v", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    add_network_args(p)
    p.set_defaults(func=cmd_context_ir)

    p = sub.add_parser("regenerate", help="POST /v2/video_regeneration 768P 源视频再生成 2K")
    p.add_argument("--source-task-id", help="已有成功的 768P 任务 ID（需白名单）")
    p.add_argument("--base-video", help="768P 源视频 URL（公网 / mm_file:// / 本地文件）")
    p.add_argument("--prompt", "-p")
    p.add_argument("--prompt-file")
    p.add_argument("--first-frame")
    p.add_argument("--last-frame")
    p.add_argument("--ref-image", action="append")
    p.add_argument("--ref-video", action="append")
    p.add_argument("--ref-audio", action="append")
    p.add_argument("--content-file")
    p.add_argument("--generate-audio", dest="generate_audio", action="store_true", default=None)
    p.add_argument("--no-audio", dest="generate_audio", action="store_false")
    p.add_argument("--callback-url")
    p.add_argument("--aigc-watermark", action="store_true")
    p.add_argument("--allow-2k", action="store_true", help="确认接受 2K 计费（本接口唯一档位）")
    p.add_argument("--set", action="append", metavar="KEY=VALUE")
    p.add_argument("--dry-run", action="store_true")
    add_common_output_args(p)
    add_network_args(p)
    p.set_defaults(func=cmd_regenerate)

    p = sub.add_parser("wait", help="轮询某个任务到终态")
    p.add_argument("task_id")
    p.add_argument("--poll", type=float, default=5.0)
    p.add_argument("--timeout", type=float, default=900.0)
    p.add_argument("--download", metavar="DIR|FILE")
    p.add_argument("--verbose", "-v", action="store_true")
    add_network_args(p)
    p.set_defaults(func=cmd_wait)

    p = sub.add_parser("download", help="下载产物")
    p.add_argument("--task-id")
    p.add_argument("--url")
    p.add_argument("--out", required=True, help="保存目录或文件路径")
    add_network_args(p)
    p.set_defaults(func=cmd_download)

    p = sub.add_parser("config", help="查看配置 / 生成模板")
    p.add_argument("--init", action="store_true", help="把 config.example.json 复制成 config.json")
    p.add_argument("--force", action="store_true")
    add_network_args(p)
    p.set_defaults(func=cmd_config)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UsageError as exc:
        return fail(str(exc), 2, hint="用法见 SKILL.md 或 python scripts/mmh3.py <command> -h")
    except ApiError as exc:
        extra: Dict[str, Any] = {"http_status": exc.status}
        if exc.request_id:
            extra["request_id"] = exc.request_id
        if exc.hint:
            extra["hint"] = exc.hint
        if exc.payload is not None:
            extra["response"] = exc.payload
        return fail(exc.message, 1, **extra)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
