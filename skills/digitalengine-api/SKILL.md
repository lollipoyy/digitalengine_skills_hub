---
name: digitalengine-api
description: 调用数字引擎统一 API 网关，覆盖 DeepSeek、Firecrawl、Seedance、RunningHub、RunningHub LLM、MiMo、Seed-Audio、CosyVoice、Yidev MuseTalk 和 TikHub，完成图片/视频/音频生成、LLM 对话、搜索抓取、数字人合成与社交平台数据查询。用户提到这些渠道、模型或相关任务时使用。
---

# DigitalEngine API

统一调用数字引擎 API 网关。用户可以直接看到渠道名、模型名和功能名，但不要输出 API key。

## 使用前

- API key 从环境变量 `DIGITALENGINE_API_KEY` 读取。
- 默认 Base URL：`https://api-router.digitalengine.tech`。
- 始终使用本技能目录下的 `scripts/digitalengine.py`，不要手写 `curl` 或把 key 放进命令输出。
- 第一次执行先运行：

```bash
python3 {baseDir}/scripts/digitalengine.py me
```

查看当前 key 的余额、可用渠道和模型限制。

## 统一参数限制

这些限制对所有相关模型生效，调用前必须遵守：

### 图片生成

- 最大分辨率只允许到 `2k`。
- 用户未指定分辨率时，默认 `1k`。
- 枚举型分辨率只保留 `1k/2k`，不要展示或提交 `4k`。
- 只接受像素尺寸的模型，按 2k 对应上限换算；当前模型都是枚举档位。

### 视频生成

- 最大分辨率只允许到 `1080p`。
- 用户未指定分辨率时，默认 `480p`。
- 模型没有 `480p` 时，使用该模型可用且不超过 `1080p` 的最小分辨率：
  - MiniMax H3：`768P`
  - 全能视频 V3.1 Fast：`720p`
  - Seedance 2.0/2.5：`480p`
- 时长不设统一上限，使用模型自身允许范围。
- 用户未指定时长时，默认模型最小允许秒数：
  - MiniMax H3：`5`
  - 全能视频 V3.1 Fast：`4`
  - Seedance 2.0/2.5：`4`

## 渠道路由

| 用户需求 | 使用渠道 | 参考 |
|---|---|---|
| 图片生成/编辑 | RunningHub 全能图片 G-2 | `references/runninghub.md` |
| 视频生成 | RunningHub MiniMax H3 / V3.1 Fast，或 Seedance | `references/runninghub.md`、`references/seedance.md` |
| 音乐生成 | RunningHub Mureka v9 / Suno v5.5 | `references/runninghub.md` |
| 对话、搜索、网页抓取 | DeepSeek | `references/deepseek.md` |
| 网页抓取/搜索/爬取 | Firecrawl | `references/firecrawl.md` |
| 多模型对话 | RunningHub LLM | `references/runninghub-llm.md` |
| 多模态对话、TTS、ASR | MiMo | `references/mimo.md` |
| 豆包语音合成 | Seed-Audio | `references/seed-audio.md` |
| 声音复刻/合成 | CosyVoice | `references/cosyvoice.md` |
| 数字人口播 | Yidev MuseTalk | `references/yidev.md` |
| 社交平台数据 | TikHub | `references/tikhub.md` |

## 常用命令

```bash
# 账户与模型
python3 {baseDir}/scripts/digitalengine.py me
python3 {baseDir}/scripts/digitalengine.py usage --limit 20
python3 {baseDir}/scripts/digitalengine.py models

# RunningHub
python3 {baseDir}/scripts/digitalengine.py runninghub list
python3 {baseDir}/scripts/digitalengine.py runninghub info rhart-image-g-2-official/text-to-image
python3 {baseDir}/scripts/digitalengine.py runninghub run rhart-image-g-2-official/text-to-image \
  --prompt "一只在窗台上晒太阳的橘猫" -o digitalengine-output/cat.png

# DeepSeek
python3 {baseDir}/scripts/digitalengine.py deepseek chat --prompt "你好"
python3 {baseDir}/scripts/digitalengine.py deepseek search --query "DeepSeek V4" --count 5

# Firecrawl
python3 {baseDir}/scripts/digitalengine.py firecrawl scrape --url "https://example.com"
python3 {baseDir}/scripts/digitalengine.py firecrawl search --query "example" --limit 5

# Seedance
python3 {baseDir}/scripts/digitalengine.py seedance create \
  --model doubao-seedance-2-0-260128 --prompt "城市夜景延时摄影" -o digitalengine-output/city.mp4

# Seed-Audio
python3 {baseDir}/scripts/digitalengine.py seed-audio tts \
  --text "你好，这是测试语音。" --speaker zh_female_vv_uranus_bigtts -o digitalengine-output/voice.mp3
```

## 运行规则

1. 生成类任务使用 `-o digitalengine-output/<name>.<ext>` 保存结果；不要把文件路径当成链接发给用户。
2. 慢任务（视频、音乐、3D、AI 应用）先告知用户「开始生成，预计需要几分钟」。
3. RunningHub 只使用 `data/capabilities.json` 里的 11 个放行端点；遇到 403 读取 `allowed_endpoints`，不要尝试未开放端点。
4. 生成前检查 `me` 的 `channels` 和 `models`；当前 key 没有权限的渠道/模型不要展示。
5. 不调用 `POST /me/usage` 自报扣点；网关会自动记账，只读取 `GET /me/usage`。
6. 结果里的 `OUTPUT_FILE:`、`COST:`、`TASK_ID:` 可以原样告诉用户；不输出 key。
7. 402 表示余额不足，不要重试；403 表示渠道/模型/端点未开放，按返回的 `allowed_*` 调整。
8. Seed-Audio 使用 `/unidirectional`（短文本）、`/submit` + `/query`（长文本）；`/create` 已实测不可用。

## 参考资料

- `references/restrictions.md`：统一限制和参数策略
- `references/runninghub.md`：RunningHub 11 个端点
- `references/deepseek.md`
- `references/firecrawl.md`
- `references/seedance.md`
- `references/runninghub-llm.md`
- `references/mimo.md`
- `references/seed-audio.md`
- `references/cosyvoice.md`
- `references/yidev.md`
- `references/tikhub.md`

## 来源与许可

RunningHub 端点定义和交互结构参考 `HM-RunningHub/OpenClaw_RH_Skills`（Apache-2.0）；本技能已改为数字引擎统一网关版本，并加入统一参数限制。
