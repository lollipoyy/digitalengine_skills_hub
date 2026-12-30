---
name: digitalengine-api
description: 调用数字引擎统一 API 网关（API Router），覆盖 DeepSeek、Firecrawl、Seedance、RunningHub、RunningHub LLM、MiMo、Seed-Audio、CosyVoice、Yidev MuseTalk 和 TikHub，完成图片/视频/音频生成、LLM 对话、搜索抓取、数字人合成与社交平台数据查询。支持生产前积分预估、完成后实扣报告与 RunningHub 低价版优先、稳定版回退。用户提到这些渠道、模型或相关任务时使用。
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

## 积分口径与跨技能隔离（强制）

- 本技能产生的费用统一称为 **“`digitalengine-api`（API Router）积分”**；**20 积分 = 1 元人民币**，人民币估算 = 实扣净积分 ÷ 20。
- **任何生产任务开始前**，必须先获取并明确告诉用户预计消耗：
  - RunningHub：先运行带 `--estimate-only` 的命令（只读，不提交任务），向用户报告“预计消耗：`digitalengine-api`（API Router）约 X 积分，约 ¥Y”，再提交生产。
  - Seedance：脚本提交前会输出 `COST_ESTIMATE`；若返回 `status=unavailable`，必须明确说明“暂无同端点历史，无法可靠预估”，不得编造。
  - MiMo TTS、Seed-Audio、CosyVoice、Yidev：脚本提交前会按该 key 的近期同端点记录输出 `COST_ESTIMATE`；没有历史时必须如实说明无法可靠预估。
  - 用户已明确授权继续执行时，报告预计值后可直接继续；尚未确认时，同时请求确认。
- **生产完成时**必须报告 `COST_REPORT` 中的实扣净消耗（`charged - refunded`）及人民币估算，格式必须带技能和平台归属，例如：**“`digitalengine-api`（API Router）任务 … 净消耗 2.84 积分，约 ¥0.142”**。有退款或回退尝试时，同时说明已扣、已退和合计净消耗。
- `UPSTREAM_THIRD_PARTY_COST` 是上游原始成本字段，不是人民币，也不是 API Router 积分；不得写成 `COST:¥...`。
- **不得与本仓库的 `minimax-h3-video` 独立技能或其他平台混算积分**：不得用 API Router 的 `/me`、`/me/usage` 查询 minimax 独立平台积分，不得把 minimax 积分计入本技能费用，也不得把 `minimax-h3-video` 的 metaso 网关费用套用 20:1。
- 对用户汇报只有两类合法写法：
  - `digitalengine-api`（API Router）：X 积分，约 ¥Y；
  - `minimax-h3-video` 独立技能（metaso 网关）：单独按该平台口径报告。
  两类积分不能相加，也不能只写“积分”而不说明归属。

## 低价版优先与稳定版回退（强制）

同一模型同时存在低价渠道版和官方稳定版时，**必须优先低价版**；低价版报错、超时或任务失败时，**自动回退官方稳定版**。这是代码和提示词双重硬约束：

| 模型族 | 低价首选 | 稳定回退 |
|---|---|---|
| 全能图片 G-2 文生图 | `rhart-image-g-2/text-to-image` | `rhart-image-g-2-official/text-to-image` |
| 全能图片 G-2 图生图 | `rhart-image-g-2/image-to-image` | `rhart-image-g-2-official/image-to-image` |
| 全能视频 V3.1 Fast 文生视频 | `rhart-video-v3.1-fast/text-to-video` | `rhart-video-v3.1-fast-official/text-to-video` |
| 全能视频 V3.1 Fast 图生视频 | `rhart-video-v3.1-fast/image-to-video` | `rhart-video-v3.1-fast-official/image-to-video` |

- 选择 G-2 或 V3.1 Fast 时，不要绕过脚本手写稳定版请求；始终通过 `digitalengine.py runninghub run` 让脚本解析低价优先和回退。
- 脚本会先探测当前网关放行列表：低价版已放行则先调用低价版；低价版失败时自动重试稳定版并输出 `FALLBACK:`。若低价版当前未被网关放行，脚本输出 `ROUTE_POLICY:...reason=low_price_endpoint_not_allowed`，直接使用稳定版；必须向用户如实说明原因。
- 一旦出现 `FALLBACK:`，最终回复必须明确告知用户“低价版失败，已自动回退官方稳定版”，并报告两个任务（如有）的扣点/退款，最终以净消耗为准。
- `Nano Banana 3 Economy` 当前已是低价版，但网关没有开放同模型稳定版；低价版失败时不得跨模型回退到 G-2 等其他模型。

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
| 图片生成/编辑/分层 | RunningHub Nano Banana 3 Economy | `references/runninghub.md` |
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
  --prompt "一只在窗台上晒太阳的橘猫" --estimate-only
python3 {baseDir}/scripts/digitalengine.py runninghub run rhart-image-g-2-official/text-to-image \
  --prompt "一只在窗台上晒太阳的橘猫" -o digitalengine-output/cat.png
python3 {baseDir}/scripts/digitalengine.py runninghub run \
  google/nano-banana-3-economy/text-to-image \
  --prompt "一只在窗台上晒太阳的橘猫" -o digitalengine-output/nano.png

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
3. RunningHub 只使用网关当前放行的 14 个端点；低价版优先和稳定版回退由脚本根据实时放行列表处理，不要手工绕过路由策略或尝试其他未开放端点。
4. 生成前检查 `me` 的 `channels` 和 `models`；当前 key 没有权限的渠道/模型不要展示。
5. 不调用 `POST /me/usage` 自报扣点；网关会自动记账，只读取 `GET /me/usage`。
6. 结果里的 `OUTPUT_FILE:`、`TASK_ID:`、`COST_ESTIMATE:`、`COST_REPORT:`、`ROUTE_POLICY:`、`FALLBACK:` 可以原样告诉用户；`UPSTREAM_THIRD_PARTY_COST` 只能标明为上游字段；不输出 key。
7. 402 表示余额不足，不要重试；403 表示渠道/模型/端点未开放，按返回的 `allowed_*` 调整。
8. Seed-Audio 使用 `/unidirectional`（短文本）、`/submit` + `/query`（长文本）；`/create` 已实测不可用。
9. 向用户汇报任何积分前，先确认归属：本技能是 `digitalengine-api`（API Router）；`minimax-h3-video` 是独立技能，严禁混报或相加。

## 参考资料

- `references/restrictions.md`：统一限制和参数策略
- `references/billing.md`：积分与人民币换算、生产前后报告、RunningHub 14 端点价格估算依据
- `references/runninghub.md`：RunningHub 14 个端点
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
