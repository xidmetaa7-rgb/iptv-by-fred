import re
import sys
from pathlib import Path
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright

TARGET_URL = "https://www.canlitv.diy/arb-tv"
PLAYLIST_FILE = Path("IPTV by Farid Sadikh.m3u")

CHANNEL_NAME = "ARB TV"
GROUP_NAME = "Azerbaijan"
START_MARKER = "# BEGIN CANLITV ARB TV"
END_MARKER = "# END CANLITV ARB TV"

M3U_HASH_RE = re.compile(r"https?://[^\s\"'<>]+\.m3u8\?[^\s\"'<>]*hash=[^\s\"'<>]+", re.IGNORECASE)
M3U_ANY_RE = re.compile(r"\.m3u8(?:$|\?)", re.IGNORECASE)


def capture_fresh_arb_url(url: str = TARGET_URL, timeout_ms: int = 35000) -> str | None:
    hash_urls: list[str] = []
    any_m3u_urls: list[str] = []

    def on_response(response):
        req_url = response.url
        ctype = (response.headers.get("content-type") or "").lower()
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

        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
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


def is_old_arb_entry(extinf: str, url: str) -> bool:
    combined = f"{extinf} {url}".lower()
    return (
        "arb.stream" in combined
        or "canlitv.fun/live/arb" in combined
        or re.search(r"(?:^|[\s,=])arb\s*tv(?=$|[\s,])", combined) is not None
    )


def replace_arb_force(playlist_path: Path, stream_url: str) -> None:
    content = playlist_path.read_text(encoding="utf-8") if playlist_path.exists() else "#EXTM3U\n"

    # 1. Udalyaem staryy marker-blok celikom
    marker_re = re.compile(rf"\n?{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}\n?", flags=re.DOTALL)
    cleaned = marker_re.sub("\n", content)

    # 2. Udalyaem vse starye zapisi ARB TV vne markerov, ostavlyaya ostalnye kanaly
    lines = cleaned.splitlines()
    kept: list[str] = []
    has_header = False
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped == "#EXTM3U":
            if not has_header:
                kept.append("#EXTM3U")
                has_header = True
            i += 1
            continue

        if stripped.startswith("#EXTINF"):
            next_line = lines[i + 1].strip() if i + 1 < len(lines) else ""
            if is_old_arb_entry(stripped, next_line):
                i += 2 if next_line and not next_line.startswith("#") else 1
                continue
            kept.append(line)
            if next_line:
                kept.append(lines[i + 1])
                i += 2
            else:
                i += 1
            continue

        kept.append(line)
        i += 1

    if not has_header:
        kept.insert(0, "#EXTM3U")

    new_block = (
        f"{START_MARKER}\n"
        f'#EXTINF:-1 group-title="{GROUP_NAME}",{CHANNEL_NAME}\n'
        f"{stream_url}\n"
        f"{END_MARKER}"
    )

    base = "\n".join(kept).rstrip()
    final_text = base + "\n" + new_block + "\n"
    playlist_path.write_text(final_text, encoding="utf-8")


def main():
    fresh_url = capture_fresh_arb_url(TARGET_URL)
    if not fresh_url:
        print("OSHIBKA: ne udalos poluchit novyy m3u8 s hash.")
        sys.exit(1)

    replace_arb_force(PLAYLIST_FILE, fresh_url)
    print("OBNOVLENO (staryy hash udalen):", fresh_url)


if __name__ == "__main__":
    main()
