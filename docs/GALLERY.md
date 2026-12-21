# Gallery extraction: what `angel/media.py` returns per platform

Entry point: `process_social_media_url_multi(url)` -> `(files, fallback_url, caption)`.
`files` are `(bytes, filename)` pairs; `bot.py` sends them in `chunk_slides()` batches of up to 10
attachments (`/fix` and the auto-fixer both send every batch). `fallback_url`, when returned, is
posted as plain text so Discord renders an embed. Offline fixtures live under
`tests/fixtures/gallery/*.case.json` and are checked by `tests/test_gallery_fixtures.py`.

## Platform behavior

| Platform | Output | Notes & fallbacks |
|---|---|---|
| TikTok video | 1 MP4 file | Resolved via TikWM with `yt-dlp` fallback and Discord MP4 compatibility check. |
| TikTok photo post | Up to 35 images | Concurrent bounded downloads with one TikWM re-quote retrying missing slides. |
| Instagram carousel | Up to 20 slides | Parallel SnapSave, embed, GraphQL, and proxy sources; MD5 dedupe plus targeted repair wave for dropped indices and `gallery-shortfall` logging when partial. |
| Instagram reel | Video slide(s) | Video slides only, validated under download size and timeout limits. |
| X / Twitter photos | All post images | Resolved via `api.fxtwitter.com` JSON (`media.all`), then `yt-dlp`, with `fxtwitter.com` link fallback. |
| X / Twitter video | 1 MP4 file | Resolved via FxEmbed / `yt-dlp` with size and stream safety checks. |
| Reddit gallery / post | `rxddit.com` link | Returns `(, None, None)` files plus `rxddit.com` embed URL so Discord renders galleries without Reddit OAuth. |
| Other URLs | None | Returns `([], None, None)` and leaves the message untouched. |

## Extraction rules

- Pasted mirror links (`fxtwitter.com`, `vxtwitter.com`, `fixupx.com`, `rxddit.com`, `vxreddit.com`)
  are normalized back to canonical `x.com` / `www.reddit.com` URLs before resolving so `/fix` never
  produces double-prefixed mirror domains.
- Every outbound HTTP request and extracted stream URL runs through `angel/net.py`
  (`SafeAsyncResolver` + per-hop redirect validation + bounded stream reading).
- Temporary download staging files are deleted right after delivery or on periodic cleanup.
