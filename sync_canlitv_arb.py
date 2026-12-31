import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin
import requests
from playwright.sync_api import sync_playwright

TARGET_URL = "https://www.canlitv.diy/arb-tv"
PLAYLIST_FILE = Path("IPTV by Farid Sadikh.m3u")

CHANNEL_NAME = "ARB TV"
GROUP_NAME = "Azerbaijan"
START_MARKER = "# BEGIN CANLITV ARB TV"
END_MARKER = "# END CANLITV ARB TV"

M3U_HASH_RE = re.compile(r"https?://[^\s\"'<>]+\.m3u8\?[^\s\"'<>]*hash=[^\s\"'<>]+", re.IGNORECASE)
M3U_ANY_RE = re.compile(r"\.m3u8(?:$|\?)", re.IGNORECASE)


def check_stream_alive(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": TARGET_URL,
        "Origin": "https://www.canlitv.diy",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=10, stream=True)
        if resp.status_code != 200:
            return False
        chunk = next(resp.iter_content(chunk_size=512), b"").decode("utf-8", errors="ignore")
        return ("#EXTM3U" in chunk) or ("#EXT-X-" in chunk)
    except Exception:
        return False


def get_existing_managed_url(playlist_path: Path) -> str | None:
    if not playlist_path.exists():
        return None
    text = playlist_path.read_text(encoding="utf-8")
    m = re.search(rf"{re.escape(START_MARKER)}(.*?){re.escape(END_MARKER)}", text, flags=re.DOTALL)
    if not m:
        return None
    for line in m.group(1).splitlines():
        s = line.strip()
        if s.startswith(("http://", "https://")):
            return s
    return None


def capture_fresh_arb_url(url: str = TARGET_URL, timeout_ms: int = 35000) -> str | None:
    hash_urls: list[str] = []
    any_m3u_urls: list[str] = []

    def on_response(response):
        req_url = response.url
        ctype = (response.headers.get("content-type") or "").lower()
        if any(k in req_url.lower() for k in ("m3u8", "hash", "yayin", "canlitv", "stream")):
            print(f"[NET] {response.status} {ctype[:30]} -> {req_url}")
        if M3U_HASH_RE.search(req_url) and req_url not in hash_urls:
            hash_urls.append(req_url)
        elif (M3U_ANY_RE.search(req_url) or "mpegurl" in ctype) and req_url not in any_m3u_urls:
            any_m3u_urls.append(req_url)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="az-AZ",
        )
        page = context.new_page()
        context.on("response", on_response)

        resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        print("Page status:", resp.status if resp else None, "| Title:", page.title())
        page.wait_for_timeout(7000)

        for sel in ("video", "button", ".vjs-big-play-button", ".jw-icon-display"):
            try:
                loc = page.locator(sel).first
                if loc.is_visible(timeout=800):
                    loc.click(timeout=1200)
                    page.wait_for_timeout(4000)
                    break
            except Exception:
                continue

        # Bütün frame-lərin HTML-də hash-li m3u8 axtar
        for frame in page.frames:
            try:
                content = frame.content()
                for match in M3U_HASH_RE.findall(content):
                    full = urljoin(url, match)
                    if full not in hash_urls:
                        hash_urls.append(full)
            except Exception:
                continue

        browser.close()

    if hash_urls:
        return hash_urls[0]
    if any_m3u_urls:
        return any_m3u_urls[0]
    return None


def replace_only_managed_channel(playlist_path: Path, stream_url: str) -> None:
    content = playlist_path.read_text(encoding="utf-8") if playlist_path.exists() else "#EXTM3U\n"
    new_block = (
        f"{START_MARKER}\n"
        f'#EXTINF:-1 group-title="{GROUP_NAME}",{CHANNEL_NAME}\n'
        f"{stream_url}\n"
        f"{END_MARKER}"
    )
    marker_re = re.compile(rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}", flags=re.DOTALL)
    if marker_re.search(content):
        updated = marker_re.sub(new_block, content, count=1)
    else:
        base = content.rstrip()
        if not base.startswith("#EXTM3U"):
            base = "#EXTM3U\n" + base
        updated = base + "\n" + new_block + "\n"
    playlist_path.write_text(updated, encoding="utf-8")


def main():
    force = os.getenv("FORCE_UPDATE", "false").lower() == "true"
    existing = get_existing_managed_url(PLAYLIST_FILE)
    print("Existing URL:", existing, "| FORCE_UPDATE:", force)

    if not force and existing and check_stream_alive(existing):
        print("Mövcud link canlıdır, dəyişiklik edilmədi.")
        return

    fresh = capture_fresh_arb_url(TARGET_URL)
    if not fresh:
        print("XƏTA: m3u8 linki tutulmadı (ehtimal ki blok/CF/iframe).")
        sys.exit(1)

    replace_only_managed_channel(PLAYLIST_FILE, fresh)
    print("YENİLƏNDİ:", fresh)


if __name__ == "__main__":
    main()
