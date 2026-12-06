"""Scraped download pages link to app stores; those links are skipped by host, never by substring."""
import unittest

from angel.media_pipeline.instagram import _is_app_store_link


class AppStoreLinkTest(unittest.TestCase):
    def test_store_hosts_are_skipped(self):
        for url in (
            "https://play.google.com/store/apps/details?id=x",
            "https://apps.apple.com/app/id1",
            "https://PLAY.google.com./store",
        ):
            with self.subTest(url=url):
                self.assertTrue(_is_app_store_link(url))

    def test_a_media_link_that_mentions_a_store_is_kept(self):
        for url in (
            "https://cdn.example.com/video.mp4?ref=play.google.com",
            "https://scontent.cdninstagram.com/apps.apple.com/1.jpg",
            "https://play.google.com.evil.example/video.mp4",
        ):
            with self.subTest(url=url):
                self.assertFalse(_is_app_store_link(url))


if __name__ == "__main__":
    unittest.main()
