"""Regressions for Instagram/TikTok media selection, audio muxing and URL routing."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from angel import downloader, media
from angel.media_pipeline import common as common_mod


def _format(url, *, vcodec="avc1.64001f", acodec="mp4a.40.2", ext="mp4", height=720, filesize=1_000_000, **extra):
    item = {
        "url": url,
        "ext": ext,
        "vcodec": vcodec,
        "acodec": acodec,
        "height": height,
        "filesize": filesize,
    }
    item.update(extra)
    return item


def _embed_with_context(context):
    payload = json.dumps({"contextJSON": json.dumps({"graphql": {"shortcode_media": context}})})
    return (
        '<html><head><meta property="og:image" content="https://scontent.cdninstagram.com/cover.jpg">'
        "</head><body><script>window.__additionalDataLoaded('extra', "
        + payload
        + ");</script></body></html>"
    )


class MediaAudioSelectionTest(unittest.TestCase):
    def test_muxed_h264_aac_is_preferred_over_larger_video_only(self):
        info = {
            "formats": [
                _format(
                    "https://cdn.example/video-only.mp4",
                    acodec="none",
                    height=1080,
                    filesize=9_000_000,
                ),
                _format(
                    "https://cdn.example/muxed.mp4",
                    height=720,
                    filesize=2_000_000,
                ),
            ]
        }
        out = []
        media._collect_media_candidates(info, out)
        self.assertEqual(out[0][1], "https://cdn.example/muxed.mp4")
        self.assertNotIn("audio", [c[0] for c in out])

    def test_video_only_format_is_paired_with_best_audio_only_format(self):
        info = {
            "formats": [
                _format(
                    "https://cdn.example/video-only.mp4",
                    acodec="none",
                    height=1080,
                    filesize=9_000_000,
                ),
                _format(
                    "https://cdn.example/audio-low.m4a",
                    vcodec="none",
                    acodec="mp4a.40.2",
                    ext="m4a",
                    height=None,
                    filesize=100_000,
                ),
                _format(
                    "https://cdn.example/audio-best.m4a",
                    vcodec="none",
                    acodec="mp4a.40.2",
                    ext="m4a",
                    height=None,
                    filesize=400_000,
                ),
            ]
        }
        out = []
        media._collect_media_candidates(info, out)
        self.assertEqual(out[0], ("video", "https://cdn.example/video-only.mp4", out[0][2]))
        self.assertIn(("audio", "https://cdn.example/audio-best.m4a", out[1][2]), out)

    def test_download_from_info_merges_paired_video_and_audio(self):
        info = {
            "formats": [
                _format(
                    "https://cdn.example/video-only.mp4",
                    acodec="none",
                    height=1080,
                    filesize=9_000_000,
                ),
                _format(
                    "https://cdn.example/audio.m4a",
                    vcodec="none",
                    acodec="mp4a.40.2",
                    ext="m4a",
                    height=None,
                    filesize=400_000,
                ),
            ]
        }

        async def run():
            with patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(
                     media,
                     "_download_one_video",
                     AsyncMock(return_value=(b"video", "video_1.mp4")),
                 ), \
                 patch.object(
                     media,
                     "_download_one_audio",
                     AsyncMock(return_value=b"audio"),
                     create=True,
                 ) as download_audio, \
                 patch.object(
                     media,
                     "_mux_video_audio",
                     AsyncMock(return_value=b"merged"),
                     create=True,
                 ) as mux:
                files, _caption = await media._download_from_info(
                    info,
                    "https://www.tiktok.com/@u/video/1",
                    10 * 1024 * 1024,
                )
            return files, download_audio, mux

        files, download_audio, mux = asyncio.run(run())
        self.assertEqual(files, [(b"merged", "video_1.mp4")])
        download_audio.assert_awaited_once()
        mux.assert_awaited_once()

    def test_carousel_entries_keep_original_mixed_order(self):
        info = {
            "entries": [
                {"url": "https://cdn.example/photo.jpg", "ext": "jpg"},
                {"url": "https://cdn.example/clip.mp4", "ext": "mp4", "acodec": "aac", "vcodec": "h264"},
            ]
        }

        async def run():
            with patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(
                     media,
                     "_download_one_video",
                     AsyncMock(return_value=(b"video", "video_1.mp4")),
                 ), \
                 patch.object(
                     media,
                     "_download_photo_slides",
                     AsyncMock(return_value=[(b"image", "slide_1.jpg")]),
                 ):
                return await media._download_from_info(
                    info,
                    "https://www.instagram.com/p/ABC123/",
                    10 * 1024 * 1024,
                )

        files, _caption = asyncio.run(run())
        self.assertEqual([name for _data, name in files], ["slide_1.jpg", "video_1.mp4"])

    def test_transcode_argv_maps_video_and_optional_audio(self):
        argv = common_mod._mp4_transcode_argv("/tmp/in.mp4", "/tmp/out.mp4", 1024)
        self.assertIn("0:a:0?", argv)
        self.assertIn("aac", argv)
        merged = common_mod._mp4_transcode_argv("/tmp/in.mp4", "/tmp/out.mp4", 1024, "/tmp/audio.m4a")
        self.assertIn("1:a:0?", merged)
        self.assertGreaterEqual(merged.count("-i"), 2)


class InstagramEmbedAndFallbackTest(unittest.TestCase):
    def test_reel_embed_extracts_video_instead_of_og_cover_image(self):
        body = _embed_with_context(
            {
                "__typename": "GraphVideo",
                "shortcode": "REEL123",
                "is_video": True,
                "video_url": "https://scontent.cdninstagram.com/reel.mp4",
                "display_url": "https://scontent.cdninstagram.com/cover.jpg",
            }
        )

        async def run():
            with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(
                     media,
                     "safe_fetch_response",
                     AsyncMock(
                         return_value=(
                             "https://www.instagram.com/p/REEL123/embed/captioned/?_fb_noscript=1",
                             200,
                             "text/html",
                             body.encode(),
                         )
                     ),
                 ), \
                 patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(media, "_is_instagram_cdn_url", lambda _u: True), \
                 patch.object(
                     media,
                     "_download_one_video",
                     AsyncMock(return_value=(b"video", "video_1.mp4")),
                 ) as download_video, \
                 patch.object(media, "_download_photo_slides", AsyncMock(return_value=[])) as download_photo:
                slides = await media._fallback_photo_slides(
                    "https://www.instagram.com/reel/REEL123/", 10 * 1024 * 1024
                )
            return slides, download_video, download_photo

        slides, download_video, download_photo = asyncio.run(run())
        self.assertEqual(slides, [(b"video", "video_1.mp4")])
        download_video.assert_awaited_once()
        download_photo.assert_not_awaited()

    def test_carousel_embed_keeps_mixed_order_and_picks_largest_image(self):
        body = _embed_with_context(
            {
                "__typename": "GraphSidecar",
                "shortcode": "CAR123",
                "is_video": False,
                "edge_sidecar_to_children": {
                    "edges": [
                        {
                            "node": {
                                "__typename": "GraphImage",
                                "is_video": False,
                                "display_resources": [
                                    {"src": "https://scontent.cdninstagram.com/a_640.jpg", "config_width": 640},
                                    {"src": "https://scontent.cdninstagram.com/a_1080.jpg", "config_width": 1080},
                                ],
                                "display_url": "https://scontent.cdninstagram.com/a_640.jpg",
                            }
                        },
                        {
                            "node": {
                                "__typename": "GraphVideo",
                                "is_video": True,
                                "video_url": "https://scontent.cdninstagram.com/b.mp4",
                            }
                        },
                        {
                            "node": {
                                "__typename": "GraphImage",
                                "is_video": False,
                                "display_url": "https://scontent.cdninstagram.com/c.jpg",
                            }
                        },
                    ]
                },
            }
        )

        async def run():
            with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(
                     media,
                     "safe_fetch_response",
                     AsyncMock(
                         return_value=(
                             "https://www.instagram.com/p/CAR123/embed/captioned/?_fb_noscript=1",
                             200,
                             "text/html",
                             body.encode(),
                         )
                     ),
                 ), \
                 patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(media, "_is_instagram_cdn_url", lambda _u: True), \
                 patch.object(
                     media,
                     "_download_one_video",
                     AsyncMock(return_value=(b"video", "video_1.mp4")),
                 ), \
                 patch.object(
                     media,
                     "_download_photo_slides",
                     AsyncMock(side_effect=lambda urls, *_a, **_kw: [(b"img", f"slide_{i}.jpg") for i, _ in enumerate(urls, 1)]),
                 ) as download_photo:
                slides = await media._fallback_photo_slides(
                    "https://www.instagram.com/p/CAR123/", 10 * 1024 * 1024
                )
            return slides, download_photo

        slides, download_photo = asyncio.run(run())
        self.assertEqual(len(slides), 3)
        first_urls = download_photo.await_args_list[0].args[0]
        self.assertEqual(first_urls, ["https://scontent.cdninstagram.com/a_1080.jpg"])
        self.assertEqual(slides[1], (b"video", "video_1.mp4"))
        self.assertEqual(download_photo.await_args_list[1].args[0], ["https://scontent.cdninstagram.com/c.jpg"])

    def test_embed_video_meta_prevents_og_cover_fallback_on_p_post(self):
        body = (
            '<html><head>'
            '<meta property="og:image" content="https://scontent.cdninstagram.com/cover.jpg">'
            '<meta property="og:video" content="https://scontent.cdninstagram.com/reel.mp4">'
            '</head></html>'
        )

        async def run():
            with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(
                     media,
                     "safe_fetch_response",
                     AsyncMock(
                         return_value=(
                             "https://www.instagram.com/p/POST123/embed/captioned/?_fb_noscript=1",
                             200,
                             "text/html",
                             body.encode(),
                         )
                     ),
                 ), \
                 patch.object(media, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(media, "_is_instagram_cdn_url", lambda _u: True), \
                 patch.object(
                     media,
                     "_download_one_video",
                     AsyncMock(return_value=(b"video", "video_1.mp4")),
                 ) as download_video, \
                 patch.object(media, "_download_photo_slides", AsyncMock(return_value=[])) as download_photo:
                slides = await media._fallback_photo_slides(
                    "https://www.instagram.com/p/POST123/", 10 * 1024 * 1024
                )
            return slides, download_video, download_photo

        slides, download_video, download_photo = asyncio.run(run())
        self.assertEqual(slides, [(b"video", "video_1.mp4")])
        download_video.assert_awaited_once()
        download_photo.assert_not_awaited()

    def test_tiktok_video_page_does_not_fall_back_to_og_image_cover(self):
        page = (
            '<html><head><meta property="og:image" '
            'content="https://cdn.example/cover.jpg"></head></html>'
        )

        async def run():
            with patch.object(media, "yt_dlp", object()), \
                 patch.object(media, "run_ytdlp_json", AsyncMock(return_value=None)), \
                 patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(
                     media,
                     "safe_fetch_response",
                     AsyncMock(return_value=("https://www.tiktok.com/@u/video/1", 200, "text/html", page.encode())),
                 ), \
                 patch.object(media, "_download_photo_slides", AsyncMock(return_value=[(b"img", "slide_1.jpg")])) as download:
                result = await media._extract_social_media(
                    "https://www.tiktok.com/@u/video/1", 10 * 1024 * 1024
                )
            return result, download

        (files, fixed_url, caption), download = asyncio.run(run())
        self.assertEqual(files, [])
        self.assertIsNone(fixed_url)
        self.assertIsNone(caption)
        download.assert_not_awaited()

    def test_tiktok_photo_embedded_json_lists_all_slides(self):
        payload = {
            "__DEFAULT_SCOPE__": {
                "webapp.video-detail": {
                    "itemInfo": {
                        "itemStruct": {
                            "imagePost": {
                                "images": [
                                    {"imageURL": {"urlList": ["https://p16.tiktokcdn.com/a.jpg"]}},
                                    {"imageURL": {"urlList": ["https://p16.tiktokcdn.com/b.jpg"]}},
                                ]
                            }
                        }
                    }
                }
            }
        }
        page = (
            '<html><body><script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">'
            + json.dumps(payload)
            + "</script></body></html>"
        )

        async def run():
            with patch.object(media, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(
                     media,
                     "safe_fetch_response",
                     AsyncMock(return_value=("https://www.tiktok.com/@u/photo/1", 200, "text/html", page.encode())),
                 ), \
                 patch.object(
                     media,
                     "_download_photo_slides",
                     AsyncMock(return_value=[(b"i", "slide_1.jpg"), (b"i", "slide_2.jpg")]),
                 ) as download:
                slides = await media._fallback_photo_slides(
                    "https://www.tiktok.com/@u/photo/1", 10 * 1024 * 1024
                )
            return slides, download

        slides, download = asyncio.run(run())
        self.assertEqual(len(slides), 2)
        self.assertEqual(
            download.await_args.args[0],
            ["https://p16.tiktokcdn.com/a.jpg", "https://p16.tiktokcdn.com/b.jpg"],
        )


class SocialRoutingTest(unittest.TestCase):
    def test_hostname_mention_in_query_does_not_trigger_redirect_fetch(self):
        async def run():
            with patch.object(common_mod, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(common_mod, "safe_fetch_response", AsyncMock()) as fetch:
                final = await common_mod.resolve_social_redirect_and_clean(
                    "https://www.tiktok.com/@u/video/1?ref=vm.tiktok.com"
                )
            return final, fetch

        final, fetch = asyncio.run(run())
        self.assertEqual(final, "https://www.tiktok.com/@u/video/1")
        fetch.assert_not_awaited()

    def test_short_tiktok_link_still_follows_allowed_redirect(self):
        async def run():
            with patch.object(common_mod, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(common_mod, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(
                     common_mod,
                     "safe_fetch_response",
                     AsyncMock(
                         return_value=(
                             "https://www.tiktok.com/@u/video/1?utm_source=vm",
                             200,
                             "text/html",
                             b"",
                         )
                     ),
                 ) as fetch:
                final = await common_mod.resolve_social_redirect_and_clean("https://vm.tiktok.com/ZM123/")
            return final, fetch

        final, fetch = asyncio.run(run())
        self.assertEqual(final, "https://www.tiktok.com/@u/video/1")
        fetch.assert_awaited_once()
        self.assertEqual(fetch.await_args.kwargs["allowed_domains"], common_mod._SOCIAL_ALLOWED_HOSTS)

    def test_share_r_shortcode_is_recognized(self):
        self.assertEqual(
            media._instagram_shortcode_from_url("https://www.instagram.com/share/r/ABC123/"),
            "ABC123",
        )

    def test_share_redirect_to_login_preserves_original_url(self):
        async def run():
            with patch.object(common_mod, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(common_mod, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(
                     common_mod,
                     "safe_fetch_response",
                     AsyncMock(
                         return_value=(
                             "https://www.instagram.com/accounts/login/?next=/share/abc/",
                             200,
                             "text/html",
                             b"login",
                         )
                     ),
                 ):
                return await common_mod.resolve_social_redirect_and_clean(
                    "https://www.instagram.com/share/abc/"
                )

        self.assertEqual(asyncio.run(run()), "https://www.instagram.com/share/abc/")

    def test_tiktok_t_short_link_follows_allowed_redirect(self):
        async def run():
            with patch.object(common_mod, "_is_safe_public_http_url", lambda _u: True), \
                 patch.object(common_mod, "get_shared_http_session", AsyncMock(return_value=object())), \
                 patch.object(
                     common_mod,
                     "safe_fetch_response",
                     AsyncMock(
                         return_value=(
                             "https://www.tiktok.com/@u/photo/1?utm_source=copy",
                             200,
                             "text/html",
                             b"",
                         )
                     ),
                 ) as fetch:
                final = await common_mod.resolve_social_redirect_and_clean(
                    "https://www.tiktok.com/t/ZT123/"
                )
            return final, fetch

        final, fetch = asyncio.run(run())
        self.assertEqual(final, "https://www.tiktok.com/@u/photo/1")
        fetch.assert_awaited_once()


class MediaDownloaderTest(unittest.TestCase):
    def test_ytdlp_argv_requests_merged_mp4_and_allows_carousels(self):
        argv = downloader.build_ytdlp_json_argv("https://www.instagram.com/p/ABC123/")
        self.assertIn("--ignore-no-formats-error", argv)
        self.assertNotIn("--no-playlist", argv)
        self.assertEqual(argv[argv.index("-f") + 1], "bv*+ba/b")
        self.assertEqual(argv[argv.index("--merge-output-format") + 1], "mp4")

    def test_run_ytdlp_json_preserves_playlist_entries(self):
        payload = json.dumps({
            "_type": "playlist",
            "entries": [
                {"url": "https://cdn.example/a.jpg", "ext": "jpg"},
                {"url": "https://cdn.example/b.mp4", "ext": "mp4"},
            ],
        }).encode()

        async def run():
            proc = SimpleNamespace(returncode=0, stdout=None, stderr=None)
            with patch.object(downloader, "yt_dlp", object()), \
                 patch.object(downloader.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)), \
                 patch.object(downloader, "read_bounded_subprocess_stdout", AsyncMock(return_value=payload)):
                return await downloader.run_ytdlp_json(
                    "https://www.instagram.com/p/ABC123/", timeout=5.0
                )

        info = asyncio.run(run())
        self.assertEqual(len(info["entries"]), 2)
        self.assertEqual(info["entries"][1]["url"], "https://cdn.example/b.mp4")


if __name__ == "__main__":
    unittest.main()
