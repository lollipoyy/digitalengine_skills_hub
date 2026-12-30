# 积分、人民币与费用报告

## 口径

- 技能归属：`digitalengine-api`
- 平台归属：数字引擎 API Router（`https://api-router.digitalengine.tech`）
- 换算：**20 积分 = 1 元人民币**
- API Router 的余额单位是 `point`。每把 key 有独立倍率 `rate_percent`（通过 `GET /me` 读取）：
  - 预计实扣积分 = 基础积分 × `rate_percent / 100`
  - 预计人民币 = 预计实扣积分 ÷ 20
- 异步任务提交时会预扣，任务成功后按实际用量结算并退回差额；失败任务一般自动退款。最终以 `GET /me/usage` 的 `charged`、`refunded` 和 `net = charged - refunded` 为准。

## 生产前报告

### RunningHub

运行 `--estimate-only`，脚本只读 `/me` 和本地定价表，不提交任务：

```bash
python3 {baseDir}/scripts/digitalengine.py runninghub run \
  <endpoint> --prompt "..." --estimate-only
```

输出示例：

```text
COST_ESTIMATE:skill=digitalengine-api platform=API Router endpoint=... points=2.84 CNY=0.142 ...
预计消耗：digitalengine-api（API Router）... 约 2.84 积分，约 ¥0.142（按 20 积分 = 1 元；当前 key 倍率 100%）
```

向用户汇报时必须保留 `digitalengine-api（API Router）` 归属，不得只写“约 2.84 积分”。

### Seedance、MiMo TTS、Seed-Audio、CosyVoice、Yidev 等其他渠道

脚本在提交前会读取该 key 的 `/me/usage` 同端点历史记录，取近期样本中位数并输出 `COST_ESTIMATE:... source=recent_usage`。这是估算，不是固定报价；没有历史样本时输出 `status=unavailable`，必须如实说明无法可靠预估，不得拿其他技能或 API Router 其他模型的积分代替。

## 生产后报告

- RunningHub、Seedance 等异步任务按任务号查询 `/me/usage`；MiMo TTS、Seed-Audio、CosyVoice、Yidev 等按调用前后的 usage id 查询 `/me/usage`，输出 `COST_REPORT`：
  - `charged`：已扣积分
  - `refunded`：已退积分
  - `net`：净消耗积分
  - `CNY`：净消耗 ÷ 20
- 向用户汇报示例：**“`digitalengine-api`（API Router）任务 … 净消耗 2.84 积分，约 ¥0.142（已扣 2.84，已退 0）。”**
- 如果 `COST_REPORT` 暂时取不到记录，如实报告暂未查询到，不要估算成“已消耗”。
- `UPSTREAM_THIRD_PARTY_COST` 是 RunningHub 上游字段，不是 API Router 积分，也不是人民币；不要把旧式的 `COST:¥0.02` 当成人民币花费。

## RunningHub 基础积分估算表

以下为 `rate_percent=100` 时的基础积分，实际需乘当前 key 的 `rate_percent / 100`。本表来自 API Router 2026-12-30 的 RunningHub 定价，适用于本技能限制内的参数档位。

| 端点 | 档位 | 基础积分 |
|---|---|---:|
| G-2 低价渠道版 文生图/图生图 | 每次 | 2.13 |
| G-2 官方稳定版 文生图 | `low/1k` | 1.278 |
| G-2 官方稳定版 文生图 | `low/2k` | 2.556 |
| G-2 官方稳定版 文生图 | `medium/1k`（默认） | 7.668 |
| G-2 官方稳定版 文生图 | `medium/2k` | 15.336 |
| G-2 官方稳定版 文生图 | `high/1k` | 28.116 |
| G-2 官方稳定版 文生图 | `high/2k` | 56.232 |
| G-2 官方稳定版 图生图 | `low/1k` | 3.834 |
| G-2 官方稳定版 图生图 | `low/2k` | 7.668 |
| G-2 官方稳定版 图生图 | `medium/1k`（默认） | 7.668 |
| G-2 官方稳定版 图生图 | `medium/2k` | 15.336 |
| G-2 官方稳定版 图生图 | `high/1k` | 28.116 |
| G-2 官方稳定版 图生图 | `high/2k` | 56.232 |
| MiniMax H3 文生/图生/多模态 | `768P`（默认） | 10.934 / 秒 |
| 全能视频 V3.1 Fast 官方稳定版 | `4s / 无音频` | 48.28 |
| 全能视频 V3.1 Fast 官方稳定版 | `4s / 有音频` | 72.42（文生默认） |
| 全能视频 V3.1 Fast 官方稳定版 | `6s / 无音频` | 72.42 |
| 全能视频 V3.1 Fast 官方稳定版 | `6s / 有音频` | 109.34 |
| 全能视频 V3.1 Fast 官方稳定版 | `8s / 无音频` | 96.56 |
| 全能视频 V3.1 Fast 官方稳定版 | `8s / 有音频` | 144.84 |
| 全能视频 V3.1 Fast 低价渠道版 | `720p/1080p` | 28.40 |
| Suno v5.5 single/custom | 每次 | 17.04 |
| Mureka v9 歌曲/伴奏 | 每次 | 7.10 |
| Nano Banana 3 Economy 文生图/编辑/分层 | `1k`（默认） | 2.84 |
| Nano Banana 3 Economy 文生图/编辑/分层 | `2k` | 3.266 |

说明：

- MiniMax H3 按秒估算，未指定时长时默认模型最小 5 秒（`768P × 5s = 54.67` 基础积分）。
- G-2 的 `quality` 默认 `medium`，分辨率默认 `1k`；`4k` 已被本技能策略禁止。
- 全能视频 V3.1 Fast 的 `duration` 默认最小值 4 秒；文生视频默认带音频，图生视频默认不带音频。
- 表中的价格快照可随网关调整；完成后的真实扣点始终以 `COST_REPORT` 为准。

## 低价版优先与稳定版回退

- 同一模型族有低价渠道版和官方稳定版时，脚本先检查当前网关放行列表。低价版已放行则先走低价版；低价版报错、超时或任务失败时，自动重试官方稳定版并打印 `FALLBACK:`。
- 当前 API Router 放行列表可能尚未包含低价渠道版；此时 `ROUTE_POLICY` 会标明 `reason=low_price_endpoint_not_allowed` 并直接使用稳定版。不要把这种情况误报成“低价版调用成功”。
- `Nano Banana 3 Economy` 已是低价版；同模型稳定版未开放时，不做跨模型回退。

## 与其他技能的积分隔离

- 本文件只适用于 `digitalengine-api`（API Router）。
- `minimax-h3-video` 是独立技能，当前经 metaso 独立网关；它有自己的 `billing_scope`，不得调用 API Router 的 `/me` 或 `/me/usage` 查询，也不得与本技能的积分合并或套用 20:1。
