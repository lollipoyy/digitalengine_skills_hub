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
