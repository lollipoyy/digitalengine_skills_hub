# Yidev MuseTalk

```bash
python3 {baseDir}/scripts/digitalengine.py yidev submit \
  --video-url "https://example.com/person.mp4" \
  --audio-url "https://example.com/voice.mp3"
python3 {baseDir}/scripts/digitalengine.py yidev query --task-id <task_id>
```

- 提交：`POST /yidev/app/human/human/Musetalk/direct`
- 查询：`GET /yidev/app/human/human/Musetalk/task?task_id=...`
- 参数：`video_url`、`audio_url`、`callback_url`
- 查询成功状态：`state=20`
