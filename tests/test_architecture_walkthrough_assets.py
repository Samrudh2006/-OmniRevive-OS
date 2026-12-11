from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from backend.app.main import app


class WalkthroughVideo(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_playbook = False
        self.poster = None
        self.source = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id") == "view-docs":
            self.in_playbook = True
        if self.in_playbook and tag == "video" and self.poster is None:
            self.poster = attrs["poster"]
        if self.in_playbook and tag == "source" and self.poster and self.source is None:
            self.source = attrs["src"]


def test_walkthrough_serves_original_recording_and_accepts_byte_ranges():
    web = WalkthroughVideo()
    with TestClient(app) as client:
        page = client.get("/")
        assert page.is_success
        web.feed(page.text)
        poster = client.get(web.poster)
        assert poster.status_code == 200
        assert poster.headers["content-type"] == "image/jpeg"
        assert poster.content.startswith(b"\xff\xd8\xff")

        video = client.get(web.source, headers={"Range": "bytes=0-1023"})
        assert video.status_code == 206
        assert video.headers["content-type"] == "video/mp4"
        assert video.headers["content-range"].startswith("bytes 0-1023/")
        assert len(video.content) == 1024
        assert video.content[4:8] == b"ftyp"

    root = Path(__file__).resolve().parents[1]
    mobile = WalkthroughVideo()
    mobile.feed((root / "mobile/app/src/main/assets/www/index.html").read_text(encoding="utf-8"))
    for mobile_asset, web_asset in ((mobile.poster, web.poster), (mobile.source, web.source)):
        url = urlsplit(mobile_asset)
        assert url.scheme == "https"
        assert url.netloc == "razorrevive-os.onrender.com"
        assert url.path == web_asset
