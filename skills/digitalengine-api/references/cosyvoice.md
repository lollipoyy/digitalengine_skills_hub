# CosyVoice

## 音色复刻

```bash
python3 {baseDir}/scripts/digitalengine.py cosyvoice clone \
  --audio-url "https://example.com/voice.wav" --prefix myvoice01
python3 {baseDir}/scripts/digitalengine.py cosyvoice voices
```

端点：`POST /cosyvoice/api/v1/services/audio/tts/customization`

参数：`model=voice-enrollment`，`input.action` 为 `create_voice`/`list_voice`/`query_voice`/`delete_voice`，以及 `target_model`、`prefix`、`url`、`voice_id`、`page_index`、`page_size`。

## 语音合成

```bash
python3 {baseDir}/scripts/digitalengine.py cosyvoice tts \
  --text "你好" --voice-id <voice_id> -o digitalengine-output/voice.mp3
```

端点：`POST /cosyvoice/api/v1/services/audio/tts/SpeechSynthesizer`，SSE 返回音频。

计费归属：`digitalengine-api`（API Router），20 积分 = 1 元；脚本会自动输出 `COST_ESTIMATE` / `COST_REPORT`（按 `/me/usage`），向用户报告时必须明确标注 API Router，不得与 `minimax-h3-video` 独立技能积分混用。
