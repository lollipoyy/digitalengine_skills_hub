# MiMo

模型列表：`GET /mimo/models`（7 个）。当前 key 白名单：`mimo-v2.6-flash`、`mimo-v2.6-pro`。

## Chat

```bash
python3 {baseDir}/scripts/digitalengine.py mimo chat \
  --model mimo-v2.6-flash --prompt "你好"
```

参数：`messages`、`model`、`frequency_penalty`、`max_completion_tokens`（1..131072）、`presence_penalty`、`response_format`、`stop`、`stream`、`thinking`、`temperature`（0..1.5）、`top_p`（0.01..1.0）、`tools`、`tool_choice`。

思考模式下 `temperature`/`top_p` 会被强制为 `1.0`/`0.95`。

## TTS / ASR

```bash
python3 {baseDir}/scripts/digitalengine.py mimo tts \
  --model mimo-v2.5-tts --text "你好" --voice mimo_default -o digitalengine-output/voice.mp3
python3 {baseDir}/scripts/digitalengine.py mimo asr --file input.mp3
```

TTS 模型：`mimo-v2.5-tts`、`mimo-v2.5-tts-voicedesign`、`mimo-v2.5-tts-voiceclone`。ASR 模型：`mimo-v2.5-asr`。当前 key 白名单不含这些模型，调用前用 `me` 确认。

计费归属：`digitalengine-api`（API Router），20 积分 = 1 元；TTS 脚本会自动输出 `COST_ESTIMATE` / `COST_REPORT`（按 `/me/usage`），向用户报告时必须明确标注 API Router，不得与 `minimax-h3-video` 独立技能积分混用。
