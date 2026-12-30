# RunningHub

只允许以下 14 个生成端点；其他路径会返回 403。脚本里的 `runninghub list` 会列出当前可用端点。

## 低价版优先与稳定版回退

`data/capabilities.json` 定义模型族路由，脚本会先探测当前网关放行列表：

| 模型族 | 优先低价版 | 自动回退稳定版 |
|---|---|---|
| 全能图片 G-2 文生图 | `rhart-image-g-2/text-to-image` | `rhart-image-g-2-official/text-to-image` |
| 全能图片 G-2 图生图 | `rhart-image-g-2/image-to-image` | `rhart-image-g-2-official/image-to-image` |
| 全能视频 V3.1 Fast 文生视频 | `rhart-video-v3.1-fast/text-to-video` | `rhart-video-v3.1-fast-official/text-to-video` |
| 全能视频 V3.1 Fast 图生视频 | `rhart-video-v3.1-fast/image-to-video` | `rhart-video-v3.1-fast-official/image-to-video` |

- 低价版已放行时，必须先用低价版；低价版报错、超时或任务失败时，脚本自动重试稳定版并输出 `FALLBACK:`。
- 如果网关尚未放行低价版，脚本输出 `ROUTE_POLICY:...reason=low_price_endpoint_not_allowed` 并直接使用稳定版；不要手写绕过。
- 2026-12-30 实测当前密钥的 RunningHub 放行列表只有 14 个端点，不包含上述低价版；代码保留优先/回退逻辑，待网关开放低价版即可自动启用。
- `Nano Banana 3 Economy` 本身是低价版，且当前没有放行同模型稳定版，不做跨模型回退。

## 图片

### Nano Banana 3 Economy

- 文生图：`google/nano-banana-3-economy/text-to-image`
  - 必填：`prompt`
  - 可选：`aspectRatio`、`resolution`
- 图生图：`google/nano-banana-3-economy/edit`
  - 必填：`prompt`、`imageUrls`
  - 可选：`aspectRatio`、`resolution`
- 分层：`google/nano-banana-3-economy/svg-layering`
  - 必填：`prompt`
  - 可选：`imageUrls`、`aspectRatio`、`resolution`
  - 输出 SVG + PNG 多个文件
- 分辨率只允许 `1k/2k`，默认 `1k`
- 2026-12-30 已通过统一网关实测三个端点均成功：文生图产出 JPG、图生图产出 JPG、svg-layering 产出 SVG + PNG；1k 档基础扣点均为 2.84 积分（key 倍率 100% 时约 ¥0.142）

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
- 上传：统一网关当前不接受 `/runninghub/media/upload/binary` 的 multipart 请求（实测返回 HTTP 400 `request body must be valid JSON`）。请改用公开 HTTPS URL；5MB 以内的图片可直接传本地路径，脚本会自动转 data URI。

403 时查看返回的 `allowed_endpoints`，不要重试未开放端点。

## 计费

- 积分归属：`digitalengine-api`（API Router）；20 积分 = 1 元。
- 生产前执行 `--estimate-only` 获取预计积分与人民币；生产完成后脚本会按 `task_id` 读取 `/me/usage` 并输出 `COST_REPORT` 净消耗。
- `UPSTREAM_THIRD_PARTY_COST` 是 RunningHub 上游字段，不是人民币；不要显示成 `COST:¥...`。
- 详见 `references/billing.md`。
