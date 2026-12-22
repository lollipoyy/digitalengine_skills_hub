# Firecrawl

网关前缀：`https://api-router.digitalengine.tech/firecrawl`

```bash
python3 {baseDir}/scripts/digitalengine.py firecrawl scrape --url "https://example.com"
python3 {baseDir}/scripts/digitalengine.py firecrawl search --query "..." --limit 5
python3 {baseDir}/scripts/digitalengine.py firecrawl crawl --url "https://example.com" --limit 10
python3 {baseDir}/scripts/digitalengine.py firecrawl map --url "https://example.com" --limit 100
```

核心参数：

- `/v2/scrape`：`url` 必填；`formats`、`onlyMainContent`、`includeTags`、`excludeTags`、`waitFor`、`timeout`、`actions`、`proxy` 等
- `/v2/search`：`query` 必填；`limit`、`sources`、`categories`、`includeDomains`、`excludeDomains`、`location`、`country`、`scrapeOptions`
- `/v2/crawl`：`url` 必填；`prompt`、`includePaths`、`excludePaths`、`sitemap`、`limit`
- `/v2/map`：`url` 必填；`search`、`sitemap`、`includeSubdomains`、`limit`

完整 62 个操作和参数见 `data` 目录之外的参数矩阵文件（`firecrawl-endpoints.json`）。
