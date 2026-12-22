# RunningHub LLM

模型列表：`GET /runninghub-llm/models`（当前探测到 90 个模型）。

```bash
python3 {baseDir}/scripts/digitalengine.py runninghub-llm models
python3 {baseDir}/scripts/digitalengine.py runninghub-llm chat \
  --model google/gemini-3.7-flash --prompt "你好"
```

当前 key 的 `/me` 白名单只有 `google/gemini-3.7-flash`。模型能力字段包括 `tools`、`vision`、`reasoning`、`streaming`、`audioInput`、`structuredOutputs`、`webSearch`；只向用户展示当前 key 可用且模型支持的参数。
