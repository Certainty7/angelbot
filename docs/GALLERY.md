# Gallery extraction: what `angel/media.py` returns per platform

Entry point: `process_social_media_url_multi(url)` -> `(files, fallback_url, caption)`.
`files` are `(bytes, filename)` pairs; `chunk_slides()` batches them in groups of up to 10
attachments. `fallback_url`, when returned, is posted as plain text so Discord renders an embed.

## Platform behavior

| Platform | Output | Notes & fallbacks |
|---|---|---|
| TikTok video | 1 MP4 file | `yt-dlp` JSON metadata with H.264/AAC format preference and MP4 merging; separate audio streams are muxed with FFmpeg and H.264 video is copied when possible. Short links are resolved through parsed host allowlists. `/video/` links never fall back to an `og:image` cover. |
| TikTok photo post | Up to 10 images | Ordered `imagePost.images[].imageURL.urlList` entries from the page hydration JSON, downloaded concurrently under a shared byte budget; works for slideshows linked as `/photo/` or `/video/`. |
| Instagram carousel | Ordered mixed slides | Structured embed data (`contextJSON` / `GraphSidecar`) keeps photo and video order, picks the largest `display_resources` image, downloads up to 4 videos, and batches images under a shared byte budget. Photos from mixed `yt-dlp` carousel entries are retained. |
| Instagram reel / video | Video slide(s) | Reels, `/reels/`, `/tv/`, and `GraphVideo` posts return video media and never degrade to a cover image; H.264/AAC output is Discord-compatible. |
| Instagram photo | Up to 10 images | Embed page images (`EmbeddedMediaImage` and validated `og:image` meta) downloaded concurrently under a shared byte budget. |
| X / Twitter | Media from `yt-dlp` | Photos and videos are extracted through `yt-dlp` with bounded downloads; page `og:image` metadata is used only as a fallback. Mirror links are rewritten to canonical `x.com`. |
| Reddit | Extracted media or `rxddit.com` embed | Video/gallery media is attempted through `yt-dlp`; when unavailable, returns `([], "https://rxddit.com/...", None)` so Discord renders the post without Reddit OAuth. `redd.it` and `v.redd.it` links are resolved through allowed redirects. |
| Other URLs | None | Returns `([], None, None)` and leaves the message untouched. |

## Extraction rules

- Pasted mirror links (`fxtwitter.com`, `vxtwitter.com`, `fixupx.com`, `rxddit.com`, `vxreddit.com`, `ddinstagram.com`, `vxinstagram.com`, etc.) are normalized to canonical platform hosts before resolving so `/fix` never produces double-prefixed mirror domains.
- URL routing and short-link redirects compare parsed hostnames against explicit allowlists in `angel/net.py`; redirect targets stay on allowed hosts, and login/challenge pages are never accepted unless a safe redirect target can be recovered.
- Every outbound HTTP request and extracted stream URL runs through `angel/net.py` (`SafeAsyncResolver` + per-hop redirect validation + bounded stream reading); Instagram media is limited to its CDN hosts and formats are restricted to direct HTTP(S) streams.
- Temporary download staging files are deleted right after delivery or on periodic cleanup.
