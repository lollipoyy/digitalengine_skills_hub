# DigitalEngine Skills Hub

DigitalEngine 公开技能分发仓库。它不是一个 Maico 专属插件市场，而是一套由 `bootstrap.md` 驱动的、Agent 可自己读取和安装的公开技能目录。

- GitHub（正本）：<https://github.com/lollipoyy/digitalengine_skills_hub>
- Gitee（镜像）：<https://gitee.com/lollipoy/digitalengine_skills_hub>

仓库不保存任何 API Key。安装技能后，由调用方按技能分别向用户索要 Key，并按独立命名空间保存；即使两个技能使用同一把 Key，也不能合并存储。

## 当前技能

| 技能 ID | 说明 | 平台 / 积分口径 | Key |
|---|---|---|---|
| `digitalengine-api` | 数字引擎统一 API 网关：RunningHub、DeepSeek、Firecrawl、Seedance、RunningHub LLM、MiMo、Seed-Audio、CosyVoice、Yidev MuseTalk、TikHub | **API Router**；20 积分 = 1 元；生产前报告预估，完成后按 `/me/usage` 报告净消耗 | `DIGITALENGINE_API_KEY` |
| `minimax-h3-video` | MiniMax H3 视频生成 V2 独立技能：文生视频、图生/首尾帧视频、多模态参考、查询/取消、Context-IR、再生成 | **metaso 独立网关**（当前配置）；积分与本技能平台绑定，不与 API Router 混用 | `MINIMAX_API_KEY` |

### 积分必须分开报告

- `digitalengine-api` 只报告 **`digitalengine-api`（API Router）积分**，按 **20 积分 = 1 元人民币**换算。
- `minimax-h3-video` 只报告 **`minimax-h3-video` 独立技能（当前 metaso 网关）** 的用量或平台费用；接口没有返回积分字段时不得猜测，也不得借用 API Router 的积分或 20:1 规则。
- 两类积分不能相加，不能互相查询，也不能在回复里只写含糊的“消耗 X 积分”。

## 目录结构

```text
digitalengine_skills_hub/
├── bootstrap.md                  # Agent 入口：目录、安装协议、digest、Key 需求
├── README.md
└── skills/
    ├── digitalengine-api/
    │   ├── SKILL.md
    │   ├── data/capabilities.json
    │   ├── references/
    │   │   ├── billing.md
    │   │   ├── runninghub.md
    │   │   └── ...
    │   ├── scripts/digitalengine.py
    │   └── LICENSE
    └── minimax-h3-video/
        ├── SKILL.md
        ├── config.example.json
        ├── config.json
        ├── references/h3-video-api.md
        └── scripts/
            ├── mmh3.py
            └── mmh3.sh
```

## Agent 安装方式

1. 读取 `bootstrap.md`，解析其中的 `digitalengine-bootstrap` JSON 块。
2. 向用户展示可选技能、版本、依赖和所需 Key，让用户选择要安装的技能。
3. 按 `path` 从 Gitee 或 GitHub 下载技能目录，并按 `bootstrap.md` 的规则校验 `digest`。
4. 所有选中技能下载并校验完成后，统一向用户索要缺失的静态 Key。
5. 按 `storage` 分别保存 Key，例如：
   - `skill:digitalengine-api:api_key`
   - `skill:minimax-h3-video:api_key`
6. 运行技能时只注入该技能对应的 Key，不把其他技能 Key 混入进程。

详细安装和安全规则见 [`bootstrap.md`](bootstrap.md)。

## `digitalengine-api` 使用要点

- 默认 Base URL：`https://api-router.digitalengine.tech`
- 必需环境变量：`DIGITALENGINE_API_KEY`
- 入口：`skills/digitalengine-api/SKILL.md`
- 脚本：`skills/digitalengine-api/scripts/digitalengine.py`
- RunningHub 当前放行 14 个端点，其中包含：
  - `google/nano-banana-3-economy/text-to-image`
  - `google/nano-banana-3-economy/edit`
  - `google/nano-banana-3-economy/svg-layering`
- 统一参数限制：
  - 生图最高 `2k`，默认 `1k`
  - 视频最高 `1080p`，默认 `480p`；模型没有 `480p` 时使用其允许的最小档
  - 视频未指定时长时使用模型最小允许秒数
- 低价版优先：
  - G-2 文生图/图生图、V3.1 Fast 文生/图生视频若有低价渠道版，代码会先尝试低价版，失败后自动回退官方稳定版。
  - 当前网关若未放行低价版，脚本会在 `ROUTE_POLICY` 中说明，并选择稳定版。
- 生产前先运行 `--estimate-only` 或查看脚本输出的 `COST_ESTIMATE`，向用户明确报告 `digitalengine-api`（API Router）预计积分与人民币。
- 生产完成后读取 `COST_REPORT`，向用户明确报告实扣、退款和净消耗。

示例：

```bash
export DIGITALENGINE_API_KEY="sk-..."

python3 skills/digitalengine-api/scripts/digitalengine.py me

python3 skills/digitalengine-api/scripts/digitalengine.py runninghub run \
  google/nano-banana-3-economy/text-to-image \
  --prompt "一只在窗台上晒太阳的橘猫" \
  --param resolution=1k \
  --estimate-only

python3 skills/digitalengine-api/scripts/digitalengine.py runninghub run \
  google/nano-banana-3-economy/text-to-image \
  --prompt "一只在窗台上晒太阳的橘猫" \
  --param resolution=1k \
  -o digitalengine-output/cat.jpg
```

更多 RunningHub、Seedance 和其他渠道的接口说明见 `skills/digitalengine-api/references/`。

## `minimax-h3-video` 使用要点

- 这是一个独立技能，不依赖 `digitalengine-api`，也不通过 API Router 计费。
- 当前 `config.json` 指向 `https://metaso.cn/api/minimax`；可在本机改为官方 `https://api.minimax.cn` 或其他兼容网关。
- 必需环境变量：`MINIMAX_API_KEY`（或本机配置 `config.json` / `api_key_file`）。
- 入口：`skills/minimax-h3-video/SKILL.md`
- 默认策略：画质锁最低档、`fast_mode=false`；再生成固定 2K，需显式 `--allow-2k`。
- 所有 CLI 输出都带 `billing_scope`，用于标明当前技能和平台。

示例：

```bash
export MINIMAX_API_KEY="..."

bash skills/minimax-h3-video/scripts/mmh3.sh config
bash skills/minimax-h3-video/scripts/mmh3.sh generate \
  -p "一只橘猫跳上窗台，阳光斜射，镜头轻微前推" \
  --wait --download ./outputs
```

## 维护与发布

1. 在 `skills/` 中新增或修改技能文件。
2. 重新计算每个技能目录的 `digest`（算法见 `bootstrap.md`）。
3. 更新 `bootstrap.md` 的条目表、`entries`、版本和日期。
4. 检查仓库中不含 API Key、token、密码、私有地址或个人路径。
5. 推送到 GitHub 正本，Gitee 仓库镜像自动同步（也可手动同步）。
6. 分别从 GitHub 和 Gitee 验证 `bootstrap.md` 可达且 `digest` 一致。

## 许可与来源

- `skills/digitalengine-api` 的 RunningHub 端点定义和交互结构参考 `HM-RunningHub/OpenClaw_RH_Skills`（Apache-2.0），具体许可见技能目录内 `LICENSE`。
- `minimax-h3-video` 为独立技能包，随本仓库分发；技能内配置不含密钥。
