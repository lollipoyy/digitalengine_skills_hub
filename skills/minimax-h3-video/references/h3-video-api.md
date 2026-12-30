# MiniMax 视频生成 V2（H3）接口快照

来源：`https://platform.minimax.cn/docs/api-reference/video-generation-v2-*`（抓取于 2026-12-03）。
Base URL：`https://api.minimax.cn`；鉴权：`Authorization: Bearer <API_KEY>`；`Content-Type: application/json`。
接口语义冲突时以官方文档为准，改完记得同步本文件。

---

## 0. 公共约定

### 错误响应（OpenAI 风格）

```json
{
  "type": "error",
  "error": { "type": "bad_request_error", "message": "... (2013)", "http_code": "400" },
  "request_id": "021785229015510a2c883cf675b9804d"
}
```

| HTTP | error.type | 内部码 | 含义 |
|---|---|---|---|
| 401 | `authorized_error` | 1004 | API Key 无效/缺失 |
| 402 | `insufficient_balance_error` | 1008 | 余额不足 |
| 422 | `unprocessable_entity_error` | 1026 | 内容敏感 |
| 429 | `rate_limit_error` | 1002 | 限流 |
| 529 | `overloaded_error` | — | 过载 |
| 500 | `server_error` | 1000 | 内部错误 |
| 400 | `bad_request_error` | 2013 | 参数错误（常见：content 缺非空 text） |

### 任务对象（`VideoTask`，查询与列表共用）

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 任务 ID |
| `model` | string | 如 `MiniMax-H3` |
| `status` | enum | `queued` / `running` / `succeeded` / `failed` / `cancelled` |
| `error` | object | 失败时 `{code, message}` |
| `created_at` / `updated_at` | int | Unix 秒 |
| `content.url` | string | 视频产物**限时**下载链接（成功时） |
| `content.prompt` | string | H3-Context-IR 的结构化增强提示词（成功时） |
| `resolution` | string | 产物分辨率 |
| `duration` | int | 产物时长（秒） |
| `ratio` | string | 产物宽高比；不适用时为空串 |
| `task_type` | enum | `generation` / `h3_context_ir` / `regeneration` |
| `modality` | enum | 视频任务 `video`；Context-IR `text` |
| `usage` | object | 视频按秒：`total_seconds` / `input_seconds` / `output_seconds` / `input_image_count` / `input_audio_seconds`；Context-IR 按 token：`total_tokens` / `prompt_tokens` / `completion_tokens` |

> 任务记录只保留最近 **7 天**（窗口 `[T-7d, T)`），列表与查询都受此限制。

---

## 1. 创建视频生成任务

`POST /v2/video_generation`

### 请求体

| 字段 | 必填 | 取值 / 说明 |
|---|---|---|
| `model` | ✅ | `MiniMax-H3` / `MiniMax-H3-Highspeed` / `MiniMax-H3-Lite` / `MiniMax-H3-Max` |
| `content` | ✅ | 多模态数组，见下表；**必须含一个非空 `text`** |
| `resolution` | ✅ | `480P` / `768P` / `2K`，按模型：H3=`768P`/`2K`；Highspeed/Lite/Max=`480P`/`768P` |
| `duration` | ✅ | 整数秒：H3/Highspeed/Lite 4~15；Max 5~15 |
| `ratio` | 条件 | `adaptive` / `21:9` / `16:9` / `4:3` / `1:1` / `3:4` / `9:16` |
| `extra` | ❌ | 仅 Max：`{"prompt_expansion_mode": "disabled"\|"balanced"\|"quality"}`，默认 balanced |
| `generate_audio` | ❌ | bool，默认 `true` |
| `callback_url` | ❌ | 状态回调；先发 `challenge` 校验（3 秒内原样返回），之后按状态 POST（体同查询响应） |
| `aigc_watermark` | ❌ | bool，默认 `false` |
| `response_format` | ❌ | `task`（默认，`{"task":{...}}`）/ `flat`（顶层平铺，与列表 `items[]` 同形） |

`content[]` 元素：

| type | 负载 | 可用 role |
|---|---|---|
| `text` | `{"text": "..."}`，≤7000 字符 | — |
| `image_url` | `{"image_url": {"url": "..."}}` | `first_frame` / `last_frame` / `reference_image` |
| `video_url` | `{"video_url": {"url": "..."}}` | `reference_video` |
| `audio_url` | `{"audio_url": {"url": "..."}}` | `reference_audio` |

`url` 支持三种形态：公网 URL、`mm_file://{file_id}`（平台已有文件）、`data:image/png;base64,...` 之类 data URI。

**场景组合**

| 场景 | content |
|---|---|
| 文生视频 t2va | 仅 1 个 `text`；`ratio` 必填且不能 `adaptive` |
| 图生视频 i2va 首帧 | `text` + 1 张图，`role=first_frame`（单图不填 role 默认按首帧） |
| 图生视频 i2va 尾帧 | `text` + 1 张图，`role=last_frame` |
| 图生视频 i2va 首尾帧 | `text` + 2 张图，role 分别 first/last |
| 多模态参考 r2va | `text` + `reference_image`(≤9) + `reference_video`(≤3) + `reference_audio`(≤3) 的任意组合 |

- **i2va 与 r2va 互斥**：出现任一 `reference_*` 就不能出现 `first_frame`/`last_frame`，反之亦然。
- i2va 的 `ratio` 恒为 `adaptive`（由图片决定），传其他值不报错但被忽略。
- r2va 的 `ratio` 可省（默认 adaptive）也可显式指定；**`MiniMax-H3-Lite` 不支持 `adaptive`**，必须显式比例。

### 输入素材限制

| 类型 | 限制 |
|---|---|
| 请求体总大小 | ≤ 64 MB（大文件用公网 URL，别 base64） |
| 图片 | JPG/JPEG/PNG/WEBP/HEIC/HEIF，≤30 MB，边 [256, 5760] px，长宽比 [0.4, 2.5] |
| 视频 | mp4/mov，H.264/H.265 + AAC/MP3，≤50 MB，≤3 个，单段 2~15 s 且总 ≤15 s，帧率 [23.976, 60]，边 [256, 5760] px |
| 音频 | wav/mp3，≤15 MB，≤3 个，单段 2~15 s 且总 ≤15 s |

### 响应

`200`：`{"task_id": "424010985738629"}`（注意：`response_format` 文档描述与 schema 略有出入，`flat` 模式下字段直接平铺，CLI 已两种都兼容）。

---

## 2. 查询任务

`GET /v2/query/video_generation/{task_id}`

- 覆盖视频生成、H3-Context-IR、视频再生成三类任务。
- 仅最近 7 天，超窗返回 `invalid task_id`。
- 响应形态随创建时 `response_format`：`task` → `{"task": {...}}`；`flat` → 顶层任务对象。
- 成功视频任务看 `content.url`；Context-IR 看 `content.prompt`。
- 产物链接限时，过期可重新查询获取。

---

## 3. 查询任务列表

`GET /v2/query/video_generation`

| 查询参数 | 说明 |
|---|---|
| `page_num` | 页码，从 1 开始（默认 1） |
| `page_size` | 每页数量（默认 20） |
| `filter.status` | `queued` / `running` / `succeeded` / `failed` / `cancelled` |
| `filter.task_ids` | 任务 ID，可多个 |
| `filter.model` | 如 `MiniMax-H3` |
| `filter.task_type` | `generation` / `h3_context_ir` / `regeneration` |

响应：`{"items": [VideoTask...], "total": 476}`（total 只统计最近 7 天）。

---

## 4. 取消或删除任务

`DELETE /v2/video_generation/{task_id}`

| 当前状态 | 行为 |
|---|---|
| `queued` | 取消 → `action=cancelled` |
| `succeeded` / `failed` | 删除记录 → `action=deleted` |
| `running` / `cancelled` | 不可操作，返回错误 |

响应：`{"task_id": "...", "action": "cancelled"|"deleted", "status": "cancelled"|"deleted"}`

---

## 5. 创建 H3-Context-IR 任务

`POST /v2/h3_context_ir`

把文本/图片/音频/视频的多模态上下文理解并**扩写成结构化提示词**；**不生成视频**，只返回增强提示词。

| 字段 | 必填 | 说明 |
|---|---|---|
| `model` | ✅ | 仅 `MiniMax-H3` |
| `content` | ✅ | 同创建接口的 content 结构（text + 可选媒体，i2va/r2va 规则相同） |
| `duration` | ✅ | 4~15 |
| `ratio` | ❌ | 同创建接口 |

- **无 `resolution` 字段**（不产视频，没有画质档）。
- 响应 `{"task_id": ...}`；成功后 `content.prompt` 为结构化文本，形如：
  ```
  integrated_multimodal_description: [Shot 1] ...
  overall_soundscape: ...
  non_diegetic_music: ...
  ```
- 该接口属于官方复杂系统，文档说明不提供开源实现。

---

## 6. 创建视频再生成任务

`POST /v2/video_regeneration`

把符合 H3 **768P 输出规格**的源视频再生成为 **2K**（官方**只支持 2K**，无低画质档）。

| 字段 | 必填 | 说明 |
|---|---|---|
| `model` | ✅ | 仅 `MiniMax-H3` |
| `source_task_id` | 二选一 | 已有 `/v2/video_generation` 成功 768P 任务的 ID；**需开通白名单**；须属于当前账号、`succeeded`、在 7 天窗口内 |
| `content` | 二选一 | 需包含 `type=video_url`、`role=base_video` 的源视频项（**有且仅有一个**），并**原样**附上当初生成 768P 时送入模型的所有输入（text 用最终 prompt，不用 IR 前的原始 prompt） |
| `resolution` | ✅ | 仅 `2K` |
| `generate_audio` | ❌ | 默认 `true`；源任务是无声时无论如何都无声 |
| `callback_url` / `aigc_watermark` | ❌ | 同创建接口 |

`base_video` 规格门槛：必须有音轨；24 fps；宽高均能被 32 整除；面积在 768×768 ~ 768×1344 之间；总帧数 107~362（每档 +17，约 4~15 s）。
运行中若媒体校验不通过，返回 `task_id` 也可能后续失败，**必须查询到终态**。

响应：`{"task_id": ...}`，`task_type = regeneration`。

---

## 7. 状态机与轮询

```
queued ──▶ running ──▶ succeeded
   │           └────▶ failed
   └─(delete)─▶ cancelled
```

- 终态：`succeeded` / `failed` / `cancelled`。
- 建议轮询间隔 5 s，超时 10~15 min（H3 长时任务可能需要更久）。
- 失败时 `task.error = {code, message}`，错误码同第 0 节。

---

## 8. metaso 中转网关差异（实测，2026-12-03）

Base：`https://metaso.cn/api/minimax`，路径与官方完全一致（`/v2/video_generation`、`/v2/query/video_generation/{id}`、`/v2/h3_context_ir`、`/v2/video_regeneration`）。

| 项 | 官方 | metaso |
|---|---|---|
| 可用模型 | H3 / Highspeed / Lite / Max | 仅 `MiniMax-H3`（其余 `2013 视频模型尚未开放: <model>`） |
| H3 分辨率 | 768P / 2K | 额外支持 `480P` |
| 时长 | 4~15 s | 报错文案为「当前分辨率的 duration 必须为 4 到 30 的整数」→ 480P 下 4~30 s |
| `fast_mode` | 无 | 扩展布尔参数；本技能硬性固定为 `false`（不接受 true） |
| 任务对象额外字段 | — | `title`（网关自动起的中文标题）、`lecture_video`、`estimated_remaining_seconds` |
| 产物 URL | MiniMax CDN | `https://files.metaso.cn/api/minimax/v2/video_generation/{id}/content?expires=...&signature=...` |
| `request_id` | 32 位 hex | UUID |

已验证：

- `POST /v2/video_generation`：`{"model":"MiniMax-H3","resolution":"480P","duration":4,"ratio":"16:9","fast_mode":false}` → `task_id 2128377566469242880`，约 19 s 成功，产物 1.5 MB，`usage.output_seconds=4`。
- `GET /v2/query/video_generation/{id}`、`GET /v2/query/video_generation`、产物下载：均正常。
- `POST /v2/h3_context_ir`、`POST /v2/video_regeneration`：端点存在，参数校验正常（未实际生成）。

结论：换网关后**能力矩阵要以实测为准**，写进 `config.json` 的 `model_specs`（`{模型: {resolutions: [...], duration: [min, max]}}`）；该字段一旦给出即视为完整白名单。

