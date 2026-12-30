---
name: minimax-h3-video
description: "独立调用 MiniMax H3（视频生成 V2）六个接口：创建视频生成任务、查询任务、查询任务列表、取消/删除任务、H3-Context-IR 增强提示词、视频再生成（768P→2K）。支持文生视频、图生视频（首帧/尾帧/首尾帧）、多模态参考（参考图/视频/音频）。画质锁定模型最低档，当前走 metaso 独立网关，fast_mode 硬性固定为 false；积分与本技能平台绑定，不与 digitalengine-api / API Router 混用。"
---

# MiniMax H3 视频生成 V2（独立技能）

一个自包含的 Python CLI（仅标准库），把 MiniMax 视频 V2 的 **6 个接口**逐个映射为子命令，并附带轮询、下载、配置自检。

| 项 | 值 |
|---|---|
| 技能入口 | `{baseDir}/scripts/mmh3.sh` |
| 等价调用 | `python3 {baseDir}/scripts/mmh3.py <子命令>` |
| 配置文件 | `{baseDir}/config.json` |
| 当前 endpoint | `https://metaso.cn/api/minimax`（metaso 中转；官方直连是 `https://api.minimax.cn`） |
| 鉴权 | `Authorization: Bearer <API_KEY>`（通过 `MINIMAX_API_KEY` 或本机配置注入；仓库不保存 key） |
| 画质 | **锁最低档**：当前 H3 用 480P，**永不发 2K** |
| fast_mode | **硬锁 `false`**：不接受 true，flags/config/`--set` 一律被覆盖 |
| 文档快照 | `references/h3-video-api.md` |

## 积分口径（必须遵守）

- 本技能是 **`minimax-h3-video` 独立技能**，当前走 **metaso 独立网关**，积分、余额和任务账本都属于该独立平台，**不是数字引擎 API Router / `digitalengine-api` 的积分**。
- 不得调用 `digitalengine-api` 的 `/me` 或 `/me/usage` 来估算本技能成本，也不得把本技能与 API Router 的积分相加；API Router 的 `20 积分 = 1 元` 规则只适用于 `digitalengine-api`，不套用到本技能。
- 生成前，必须向用户说明：**“将使用 `minimax-h3-video` 独立技能（当前 metaso 网关）生成，预计参数为模型/分辨率和时长；该独立平台接口未返回可核验的积分单价，无法可靠预估积分，不会引用 API Router 积分。”** 如用户已配置该平台单价或明确询问，只能按该平台已知规则说明并标注来源。
- 生成后，若任务响应包含积分/费用字段，必须按 **`minimax-h3-video / metaso`** 明确标注后报告；若接口未返回积分字段，明确说明“本次 `minimax-h3-video` 任务未返回积分字段”，可报告 `usage.output_seconds` 等实际用量，不得猜测积分。
- 每次输出都会带 `billing_scope`，其中 `skill` 必须是 `minimax-h3-video`，`platform` 是当前网关平台；向用户汇报时也要保留这个归属，禁止简写成“API Router 积分”“数字引擎积分”。
- 不要声称“已查询本技能积分”；当前接口没有积分/余额查询命令。需要查平台余额时，应到对应 metaso/MiniMax 平台控制台查询，且不得与 `digitalengine-api` 混报。

## 一、先自检（每次开工第一条）

```bash
bash {baseDir}/scripts/mmh3.sh config
```

看 `api_key_present`、`base_url`、`model_specs`、`quality_lock`、`lowest_resolution_by_model`。
`api_key_present: false` 时不要硬调，先按下一节配 key。

## 二、凭证与 endpoint（用户以后会换 endpoint）

读取顺序（前面的覆盖后面的）：

| 项 | 1. 命令行 | 2. 环境变量 | 3. `config.json` | 4. 内置默认 |
|---|---|---|---|---|
| endpoint | `--base-url` | `MINIMAX_API_BASE` | `base_url` | `https://api.minimax.cn` |
| 密钥 | — | `MINIMAX_API_KEY` | `api_key` / `api_key_file` | 无 |
| 代理 | `--proxy` | `MINIMAX_API_PROXY` | `proxy` | 直连 |

换 endpoint 的四种方式：

1. **换根地址**：改 `base_url`（当前 `https://metaso.cn/api/minimax`，拼出 `.../v2/video_generation`）。
2. **只换某一条接口**：改 `paths.<接口>`，可写相对路径，也可写**完整 URL**（整条覆盖，不再拼 base_url）。
3. **临时换一次**：`--base-url https://xxx` 加在任意子命令后面。
4. **网关改鉴权头**：`auth_header`（默认 `Authorization`）、`auth_scheme`（默认 `Bearer`）、`headers`（静态附加头）。

换网关时**同时核对 `model_specs`**（见第三节）：它是一份"该 endpoint 上真实可用的模型 × 分辨率 × 时长"白名单，写进去就以此为准。

配置模板：`config.example.json`；首次生成：`mmh3.sh config --init`（已存在加 `--force` 覆盖）。仓库里的 `config.json` 已去掉密钥；密钥只放环境变量或本机 `config.json`，不要写进命令行（会进 shell 历史）。

> 本机 Clash/TUN 下访问一般直连可用；若报域名解析/连接失败，加 `--proxy http://127.0.0.1:7897` 或设 `MINIMAX_API_PROXY`。

## 三、画质策略（硬约束）

`config.json` 的 `model_specs` 决定"哪些模型能用、最低档是多少"；CLI 永远只发**最低档**。

| 模型 | 当前网关可用 | 最低档（实际下发） |
|---|---|---|
| `MiniMax-H3` | ✅ | **480P** |
| `MiniMax-H3-Highspeed` | ❌（返回"视频模型尚未开放"） | — |
| `MiniMax-H3-Lite` | ❌ | — |
| `MiniMax-H3-Max` | ❌ | — |

- 传了更高档（含 `--set resolution=2K`、`--resolution 2K`）只会打一行 `[mmh3] 画质锁定...` 到 stderr，然后**压回最低档**，不报错。
- 默认时长取该模型下限 4s、默认 `ratio 16:9` —— 都是最省的一档。
- **`fast_mode` 硬性固定为 `false`**：每个创建请求（`generate` 与 `regenerate`）都显式带 `"fast_mode": false`；`--fast-mode`、`config.default_fast_mode=true`、`--set fast_mode=true` 都会被覆盖，只在 stderr 打一行提示。这是用户的强制要求，不要绕过。
- **唯一例外**：`/v2/video_regeneration` 官方只支持 2K（没有低画质档），`regenerate` 默认拒绝执行，必须显式 `--allow-2k`，且要先跟用户确认成本。
- 换到官方直连（`api.minimax.cn`）时，把 `model_specs` 清空（`{}`）即回到官方四模型矩阵：H3 最低 768P、时长 4~15。

## 四、metaso 网关差异（重要）

该中转与官方文档不完全一致，**以实测为准**：

| 项 | 官方 | metaso 网关实测 |
|---|---|---|
| 可用模型 | H3 / Highspeed / Lite / Max | **仅 `MiniMax-H3`**，其余报 `2013 视频模型尚未开放` |
| H3 分辨率 | 768P / 2K | 额外支持 **480P**（本技能就用它） |
| 时长 | 4~15 s | 480P 下 **4~30 s**（`当前分辨率的 duration 必须为 4 到 30 的整数`） |
| `fast_mode` | **无此参数** | 网关扩展布尔参数；本技能**硬锁为 `false`**，不允许 true |
| 任务对象 | 官方字段 | 多返回 `title`、`lecture_video`、`estimated_remaining_seconds` |
| 产物地址 | MiniMax CDN | `https://files.metaso.cn/.../content?expires=...&signature=...`（带签名，仍会过期） |
| 错误 `request_id` | 32 位十六进制 | UUID 形式 |

`context-ir` 与 `video_regeneration` 在该网关上均已验证存在（参数校验正常返回）。

## 五、接口 ↔ 子命令

| 接口 | 方法 & 路径 | 子命令 |
|---|---|---|
| 创建视频生成任务 | `POST /v2/video_generation` | `generate` |
| 查询任务 | `GET /v2/query/video_generation/{task_id}` | `query` |
| 查询任务列表 | `GET /v2/query/video_generation` | `list` |
| 取消或删除任务 | `DELETE /v2/video_generation/{task_id}` | `delete` |
| 创建 H3-Context-IR 任务 | `POST /v2/h3_context_ir` | `context-ir` |
| 创建视频再生成任务 | `POST /v2/video_regeneration` | `regenerate` |
| （辅助）轮询到终态 | 循环 `GET .../video_generation/{task_id}` | `wait` |
| （辅助）下载产物 | 产物 `content.url` | `download` |
| （辅助）查看/初始化配置 | — | `config` |

全部子命令支持 `-h`；写请求支持 `--dry-run`（只打印最终 payload 和 URL，不发请求）。

## 六、常用流程

```bash
MMH3="bash {baseDir}/scripts/mmh3.sh"

# 1) 文生视频：提交并等到终态，产物存到 ./outputs（默认 480P / 4s / 16:9，最省）
$MMH3 generate -p "一只橘猫跳上窗台，阳光斜射，浅景深，镜头轻微前推" --wait --download ./outputs

# 2) fast_mode 恒为 false（硬性要求，无需也不能改；--no-fast-mode 只是显式写法）
$MMH3 generate -p "..." --wait

# 3) 图生视频（首帧）。图片可给公网 URL、mm_file://{file_id}，或本地文件（自动 base64）
$MMH3 generate -p "镜头缓慢推近，人物眨眼" --first-frame ./assets/a.png --wait

# 4) 首尾帧
$MMH3 generate -p "从白天过渡到夜晚" --first-frame https://cdn/a.png --last-frame https://cdn/b.png --wait

# 5) 多模态参考（参考图 + 参考视频 + 参考音频；与首尾帧互斥）
$MMH3 generate -p "角色说话：Follow the wind" \
  --ref-image https://cdn/a.png --ref-video https://cdn/v.mp4 --ref-audio https://cdn/a.mp3 --wait

# 6) 只查 / 只等 / 只下载
$MMH3 query 2128377566469242880
$MMH3 wait 2128377566469242880 --poll 5 --timeout 600 --download ./outputs
$MMH3 download --task-id 2128377566469242880 --out ./outputs

# 7) 列表（最近 7 天）与取消/删除（queued 取消，succeeded/failed 删除）
$MMH3 list --status succeeded --task-type generation --page-size 10
$MMH3 delete 2128377566469242880

# 8) 先出结构化增强提示词，再拿它去生成（两步工作流）
$MMH3 context-ir -p "五秒太空歌剧预告：女舰长独自站在观景窗前" --duration 5 --wait
#   -> 返回 prompt 字段，把它作为下一步 generate -p 的输入

# 9) 再生成（768P -> 2K，唯一 2K 场景，需显式放行）
$MMH3 regenerate --source-task-id 2128377566469242880 --allow-2k --wait --download ./outputs
```

## 七、参数要点

- `--prompt` / `--prompt-file`：必填，非空；单条 `text` ≤ **7000 字符**。
- 素材：`--first-frame`、`--last-frame`、`--ref-image`(≤9)、`--ref-video`(≤3)、`--ref-audio`(≤3)；图片 ≤30MB、视频 ≤50MB、音频 ≤15MB，**请求体总大小 ≤64MB**，大文件一律用公网 URL，不要 base64。
- 互斥：`first_frame`/`last_frame` 与 `reference_*` 不能同时出现。
- `--ratio`：`adaptive` / `21:9` / `16:9` / `4:3` / `1:1` / `3:4` / `9:16`。文生视频必填且不能 `adaptive`；图生视频恒为 `adaptive`；`MiniMax-H3-Lite` 不支持 `adaptive`。
- `--duration`：本网关 480P 下 4~30 秒（上限读 `model_specs`）。
- `--no-fast-mode`：显式写法，结果与默认一致；`--fast-mode` 已废弃，传了会被覆盖成 false 并提示。
- `--generate-audio` / `--no-audio`：默认有声。
- `--aigc-watermark`、`--callback-url`、`--response-format task|flat`、`--prompt-expansion`（仅 Max，当前网关无 Max）。
- `--content-file payload.json`：直接给 `content` 数组，绕过其它 content 参数（再生成要求"原样重放输入"时用它）。
- `--set key=value`：任意追加/覆盖请求字段，支持点号嵌套与 JSON 值。**`resolution` 仍会被画质锁压回最低档。**

## 八、输出与错误

成功时 stdout 是 JSON，含 `ok: true`、`billing_scope` 与 `response`（原始响应）；`generate/regenerate/context-ir` 额外给 `task_id`，`--wait` 时给 `task`，`--download` 时给 `file` 路径。
任务状态：`queued` / `running` / `succeeded` / `failed` / `cancelled`，只有后三个是终态。

失败时 stdout 是 `{"ok": false, "error": ...}`，退出码 `1`（接口/网络）或 `2`（参数）：

| HTTP / 码 | 含义 | 处理 |
|---|---|---|
| 401 / `1004` | API Key 无效或缺失 | 配 `MINIMAX_API_KEY` 或 `config.json` |
| 402 / `1008` | 余额不足 | 去网关充值 |
| 422 / `1026` | 提示词/素材敏感 | 改写提示词，勿原样重试 |
| 429 / `1002` | 限流 | 已自动退避重试 2 次，仍失败则稍后再试 |
| 400 / `2013` | 参数错误 | 看 message：常见是模型未开放、分辨率/时长组合不支持、content 缺非空 `text` |
| 500 / `1000` | 服务端错误 | 可重试一次，持续失败带 `request_id` 反馈 |

产物 URL 是限时签名链接（任务仅可查最近 7 天），拿到 `succeeded` 就立刻 `--download` 落盘。

## 九、已验证记录

2026-12-03 实测（走 metaso 网关，最低画质档）：

```json
{"model":"MiniMax-H3","resolution":"480P","duration":4,"ratio":"16:9","fast_mode":false}
→ task_id 2128377566469242880，queued→running→succeeded 约 19s，1.5MB mp4，usage.output_seconds=4
```

`query`、`list`、`download`、`config` 均已实测通过；`delete` 与 `regenerate` 只做了参数校验探测，未实际消耗额度。

## 十、不要做的事

- 不要把 API Key 打印、回显或写进命令行参数。
- 不要把本技能报告成 `digitalengine-api` / API Router，也不要把两个平台的积分合并或套用 API Router 的 20:1 换算。
- 不要为"效果更好"去改 `quality_lock` 或请求 2K；要改先跟用户确认成本。
- 不要在没有 `--allow-2k` 的情况下跑 `regenerate`。
- 不要用 base64 传大视频（64MB 上限会炸，且体积放大 33%）。
- 不要一次性并发猛刷创建接口（限流 429 会拖慢整批）。

## 十一、文件

```
minimax-h3-video/
├── SKILL.md                 本文件
├── config.json              工作配置（仓库中 api_key 为空，勿提交本机 key）
├── config.example.json      配置模板
├── references/h3-video-api.md   六接口字段/枚举/限制快照 + 网关差异
└── scripts/
    ├── mmh3.py              主 CLI（仅标准库，Python 3.9+）
    └── mmh3.sh              bash 包装器（自动找 python）
```
