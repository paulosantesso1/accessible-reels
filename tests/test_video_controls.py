from __future__ import annotations

import pytest

from tiktok.video_controls import VideoControlError, select_current_url


def test_video_url_is_canonical_and_tracking_is_removed():
    assert select_current_url(
        "/@autor/video/123?utm_source=x&lang=pt#share",
        "https://www.tiktok.com/",
    ) == "https://www.tiktok.com/@autor/video/123"


@pytest.mark.parametrize(
    "candidate",
    [None, "", "https://www.tiktok.com/", "https://www.tiktok.com/foryou"],
)
def test_root_or_non_video_tiktok_url_is_rejected(candidate):
    with pytest.raises(VideoControlError, match="identificar o link"):
        select_current_url(candidate, "https://www.tiktok.com/")


def test_media_cdn_and_other_hosts_are_rejected():
    with pytest.raises(VideoControlError, match="identificar o link"):
        select_current_url("https://cdn.example/video/123.mp4", "https://www.tiktok.com/")


def test_live_url_is_canonical_and_tracking_is_removed():
    assert select_current_url(
        "/@autor/live?utm_source=x&lang=pt#share",
        "https://www.tiktok.com/",
    ) == "https://www.tiktok.com/@autor/live"
    assert select_current_url(
        "https://live.tiktok.com/@autor?share=1",
        "https://live.tiktok.com/",
    ) == "https://www.tiktok.com/@autor/live"


@pytest.mark.parametrize("path", ["/@autor/livestream", "/@autor/live/extra"])
def test_paths_that_only_start_with_live_are_rejected(path):
    with pytest.raises(VideoControlError):
        select_current_url(path, "https://www.tiktok.com/")
