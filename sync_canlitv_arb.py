import re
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


def check_stream_alive(url: str, referer: str = TARGET_URL) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": referer,
        "Origin": "https://www.canlitv.diy",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=10, stream=True)
        if resp.status_code != 200:
            return False
        chunk = next(resp.iter_content(chunk_size=512), b"").decode("utf-8", errors="ignore")
        return ("#EXTM3U" in chunk) or ("#EXT-X-" in chunk) or (".ts" in chunk) or (".m3u8" in chunk)
    except Exception:
        return False


def get_existing_managed_url(playlist_path: Path) -> str | None:
    if not playlist_path.exists():
        return None
    text = playlist_path.read_text(encoding="utf-8")
    m = re.search(rf"{re.escape(START_MARKER)}(.*?){re.escape(END_MARKER)}", text, flags=re.DOTALL)
    if not m:
        return None
    block = m.group(1)
    for line in block.splitlines():
        s = line.strip()
        if s.startswith(("http://", "https://")):
            return s
    return None


def capture_fresh_arb_url(url: str = TARGET_URL, timeout_ms: int = 30000) -> tuple[str | None, str]:
    captured_hash_urls: list[str] = []
    captured_any_urls: list[str] = []

    def handle_response(response):
        req_url = response.url
        content_type = (response.headers.get("content-type") or "").lower()
        if M3U_HASH_RE.search(req_url):
            if req_url not in captured_hash_urls:
                captured_hash_urls.append(req_url)
        elif M3U_ANY_RE.search(req_url) or "mpegurl" in content_type or "x-mpegurl" in content_type:
            if req_url not in captured_any_urls:
                captured_any_urls.append(req_url)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        )
        page = context.new_page()
        page.on("response", handle_response)

        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        page.wait_for_timeout(5000)

        # Player düyməsi varsa klikləməyə çalış
        for sel in ("video", "button[aria-label*='play' i]", ".vjs-big-play-button", ".jw-icon-display"):
            try:
                loc = page.locator(sel).first
                if loc.is_visible(timeout=1000):
                    loc.click(timeout=1500)
                    page.wait_for_timeout(5000)
                    break
            except Exception:
                continue

        # HTML və iframe-lərdə hash-li m3u8 axtar
        html = page.content()
        for match in M3U_HASH_RE.findall(html):
            if match not in captured_hash_urls:
                captured_hash_urls.append(urljoin(url, match))

        cookies = context.cookies()
        cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
        browser.close()

    if captured_hash_urls:
        return captured_hash_urls[0], cookie_header
    if captured_any_urls:
        return captured_any_urls[0], cookie_header
    return None, cookie_header


def replace_only_managed_channel(playlist_path: Path, stream_url: str) -> None:
    if playlist_path.exists():
        content = playlist_path.read_text(encoding="utf-8")
    else:
        content = "#EXTM3U\n"

    new_block = (
        f"{START_MARKER}\n"
        f'#EXTINF:-1 group-title="{GROUP_NAME}",{CHANNEL_NAME}\n'
        f"{stream_url}\n"
        f"{END_MARKER}"
    )

    marker_re = re.compile(
        rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}",
        flags=re.DOTALL,
    )

    if marker_re.search(content):
        updated = marker_re.sub(new_block, content, count=1)
    else:
        base = content.rstrip()
        if not base.startswith("#EXTM3U"):
            base = "#EXTM3U\n" + base
        updated = base + "\n" + new_block + "\n"

    playlist_path.write_text(updated, encoding="utf-8")


def main():
    existing_url = get_existing_managed_url(PLAYLIST_FILE)
    if existing_url and check_stream_alive(existing_url):
        print("ARB TV linki hələ işləyir, dəyişiklik edilmədi:", existing_url)
        return

    print("ARB TV linki işləmir və ya yoxdur. Yeni link alınır...")
    fresh_url, cookie_header = capture_fresh_arb_url(TARGET_URL)

    if not fresh_url:
        print("canlitv.diy/arb-tv səhifəsindən m3u8 linki tutula bilmədi.")
        return

    # Cookie lazımdırsa və URL-də yoxdursa, yalnız test/uyğunluq üçün saxlanılır;
    # pleylistə təmiz m3u8?hash=... yazılır.
    _ = cookie_header
    replace_only_managed_channel(PLAYLIST_FILE, fresh_url)
    print("ARB TV yeniləndi:", fresh_url)


if __name__ == "__main__":
    main()
