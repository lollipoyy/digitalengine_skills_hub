# Seedance

端点：

- 提交：`POST /seedance/api/v3/contents/generations/tasks`
- 查询：`GET /seedance/api/v3/contents/generations/tasks/{id}`

```bash
python3 {baseDir}/scripts/digitalengine.py seedance create \
  --model doubao-seedance-2-0-260128 --prompt "..." -o digitalengine-output/video.mp4
```

已知模型 ID：

- `doubao-seedance-2-5-260628`
- `doubao-seedance-2-0-260128`
- `doubao-seedance-2-0-fast-260128`
- `doubao-seedance-2-0-mini-260615`
- `doubao-seedance-2-6-261215`

限制：

- 最大 `1080p`；默认 `480p`（2.6 没有 480p 时默认 `720p`）
- 2.0 时长 `4..15`；2.5/2.6 时长 `4..30`
- 未指定时长默认最小 `4` 秒
- 不要传 `4k`
- `omni_reference_task_type` 仅 2.5/2.6；`edit` 要求 `ratio=adaptive`、`duration=-1`

计费：

- 属于 `digitalengine-api`（API Router）积分；20 积分 = 1 元。
- 提交前脚本会按该 key 的 `/me/usage` 同端点历史记录输出 `COST_ESTIMATE`；没有历史时输出 `status=unavailable`，不得编造预估。
- 完成后按 `task_id` 读取 `/me/usage` 并输出 `COST_REPORT`，向用户报告净消耗积分与人民币，不得与 `minimax-h3-video` 独立技能积分混用。
