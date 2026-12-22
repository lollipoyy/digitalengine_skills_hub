# TikHub

```bash
python3 {baseDir}/scripts/digitalengine.py tikhub get \
  /api/v1/douyin/app/v3/fetch_user_post_videos \
  --param sec_user_id=... --param count=20
```

支持通用 `get` / `post`，路径必须以 `/api/v1/` 开头，且不开放 `/api/v1/tikhub/user/` 账户/用量接口。

常用端点：

- 抖音用户作品：`/api/v1/douyin/app/v3/fetch_user_post_videos`
- 抖音单作品：`/api/v1/douyin/app/v3/fetch_one_video_v3`
- 小红书用户笔记：`/api/v1/xiaohongshu/app_v2/get_user_posted_notes`
- 小红书笔记详情：`/api/v1/xiaohongshu/app_v2/get_image_note_detail` / `get_video_note_detail`
- 小红书搜索：`/api/v1/xiaohongshu/app_v2/search_notes`
- 公众号搜索：`/api/v1/wechat_search/v2/fetch_search`
- 公众号文章：`/api/v1/wechat_mp/v2/fetch_account_articles` / `fetch_article_detail_h5`

完整 1093 个操作见参数矩阵的 `tikhub-endpoints.json`；不要把所有端点塞进对话。
