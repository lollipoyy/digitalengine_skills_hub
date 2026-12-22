# RunningHub

只允许以下 11 个生成端点；其他路径会返回 403。脚本里的 `runninghub list` 会列出当前可用端点。

## 图片

### 全能图片 G-2 官方稳定版

- 文生图：`rhart-image-g-2-official/text-to-image`
  - 必填：`prompt`
  - 可选：`aspectRatio`、`resolution`、`quality`
  - 允许分辨率：`1k/2k`；默认 `1k`
- 图生图：`rhart-image-g-2-official/image-to-image`
  - 必填：`prompt`、`imageUrls`
  - 可选：`aspectRatio`、`resolution`、`quality`
  - 允许分辨率：`1k/2k`；默认 `1k`

```bash
python3 {baseDir}/scripts/digitalengine.py runninghub run \
  rhart-image-g-2-official/text-to-image \
  --prompt "产品摄影，柔和棚拍光" --param resolution=1k -o digitalengine-output/image.png
```

## 视频

- MiniMax H3 文生视频：`minimax/hailuo-h3/text-to-video`
- MiniMax H3 图生视频：`minimax/hailuo-h3/image-to-video`
- MiniMax H3 多模态参考：`minimax/hailuo-h3/multimodal-to-video`
  - 允许分辨率：`768P`；默认 `768P`
  - 时长：`5..15`；默认 `5`
- 全能视频 V3.1 Fast 文生/图生视频：
  - `rhart-video-v3.1-fast-official/text-to-video`
  - `rhart-video-v3.1-fast-official/image-to-video`
  - 允许分辨率：`720p/1080p`；默认 `720p`
  - 时长：`4/6/8`；默认 `4`

## 音乐

- Mureka v9 歌曲：`mureka-ai/mureka-v9/generate-song`
- Mureka v9 伴奏：`mureka-ai/mureka-v9/generate-bgm`
- Suno v5.5 自定义：`rhart-audio/suno-v5.5/custom`
- Suno v5.5 单曲：`rhart-audio/suno-v5.5/single`

## 查询与上传

- 查询：`POST /runninghub/query`，脚本：`runninghub query --task-id ...`
- 上传：`POST /runninghub/media/upload/binary`，脚本：`runninghub upload --file ...`

403 时查看返回的 `allowed_endpoints`，不要重试未开放端点。
