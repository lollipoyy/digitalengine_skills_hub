# Seed-Audio

已实测：

- 短文本同步：`POST /seed-audio/api/v3/tts/unidirectional`
- 长文本异步：`POST /seed-audio/api/v3/tts/submit` + `POST /seed-audio/api/v3/tts/query`
- `POST /seed-audio/api/v3/tts/create` 返回 403，不使用

```bash
python3 {baseDir}/scripts/digitalengine.py seed-audio tts \
  --text "你好" --speaker zh_female_vv_uranus_bigtts \
  -o digitalengine-output/voice.mp3
```

请求头会由脚本自动带：

- `X-Api-Key: <DIGITALENGINE_API_KEY>`
- `X-Api-Resource-Id: seed-tts-2.0`
- `X-Api-Request-Id: <uuid>`

参数：`req_params.text`、`req_params.speaker`、`audio_params.format`、`audio_params.sample_rate`、`audio_params.speech_rate`、`post_process.context_texts`。
