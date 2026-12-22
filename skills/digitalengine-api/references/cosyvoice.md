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
