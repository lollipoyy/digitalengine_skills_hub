# DeepSeek

## 模型

- `deepseek-flash`：DeepSeek-V4.1-Flash，支持文本/图像输入，思考档位 low/high/max
- `deepseek-v4-pro`：DeepSeek-V4-Pro，文本输入

模型列表：`GET /deepseek/models`。当前 key 的 `/me` 白名单优先。

## Chat

```bash
python3 {baseDir}/scripts/digitalengine.py deepseek chat \
  --model deepseek-flash --prompt "你好"
```

常用参数：`thinking`、`reasoning_effort`、`max_tokens`、`temperature`、`top_p`、`response_format`、`tools`、`tool_choice`。思考模式下 `temperature` 无效；`frequency_penalty`/`presence_penalty` 已不再生效。

## Search / Fetch

```bash
python3 {baseDir}/scripts/digitalengine.py deepseek search --query "..." --count 5
python3 {baseDir}/scripts/digitalengine.py deepseek fetch --url "https://example.com"
```

- Search：`query` 必填，`count` 1..50，`need_content`、`ori_question`、`localization` 可选
- Fetch：`url` 必填，HTTP(S)，≤8192 字符

Search/Fetch 由网关自动记账，不要调用 `POST /me/usage` 自报扣点。
