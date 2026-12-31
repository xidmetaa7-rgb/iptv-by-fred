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


def capture_candidates(url: str = TARGET_URL, timeout_ms: int = 35000) -> tuple[list[str], dict[str, str]]:
    hash_urls: list[str] = []
    other_m3u_urls: list[str] = []

    def add_url(u: str, target: list[str]) -> None:
        if u and u not in target:
            target.append(u)

    def on_response(response):
        req_url = response.url
        ctype = (response.headers.get("content-type") or "").lower()
        if M3U_HASH_RE.search(req_url):
            add_url(req_url, hash_urls)
        elif M3U_ANY_RE.search(req_url) or "mpegurl" in ctype or "x-mpegurl" in ctype:
            add_url(req_url, other_m3u_urls)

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
                    page.wait_for_timeout(5000)
                    break
            except Exception:
                continue

        for frame in page.frames:
            try:
                html = frame.content()
                for match in M3U_HASH_RE.findall(html):
                    add_url(urljoin(url, match), hash_urls)
            except Exception:
                continue

        cookies = context.cookies()
        cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
        browser.close()

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Referer": url,
        "Origin": "https://www.canlitv.diy",
    }
    if cookie_header:
        headers["Cookie"] = cookie_header

    # Сначала проверяем URL с hash, затем остальные .m3u8; внутри — от свежих к старым
    ordered = list(reversed(hash_urls)) + list(reversed(other_m3u_urls))
    return ordered, headers


def verify_hash_stream(m3u_url: str, headers: dict[str, str], timeout: int = 12) -> bool:
    """
    Проверяет, что hash/URL реально отдаёт живой HLS-манифест (и при наличии — вариант/сегмент),
    а не 403/404/HTML-заглушку.
    """
    if not m3u_url.startswith(("http://", "https://")):
        return False

    try:
        resp = requests.get(m3u_url, headers=headers, timeout=timeout)
        if resp.status_code != 200:
            print(f"[CHECK FAIL] {resp.status_code} -> {m3u_url}")
            return False

        body = resp.text.strip()
        if "#EXTM3U" not in body and "#EXT-X-" not in body:
            print(f"[CHECK FAIL] Not an HLS manifest -> {m3u_url}")
            return False

        # Если это master-плейлист, проверим первый вложенный .m3u8
        variant_url = None
        for line in body.splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                variant_url = urljoin(m3u_url, s)
                break

        if variant_url and ".m3u8" in variant_url.lower():
            v_resp = requests.get(variant_url, headers=headers, timeout=timeout)
            if v_resp.status_code != 200:
                print(f"[CHECK FAIL] Variant {v_resp.status_code} -> {variant_url}")
                return False
            v_body = v_resp.text
            if "#EXT-X-" not in v_body and ".ts" not in v_body and ".m4s" not in v_body:
                print(f"[CHECK FAIL] Empty variant -> {variant_url}")
                return False

        print(f"[CHECK OK] {m3u_url}")
        return True
    except Exception as e:
        print(f"[CHECK ERR] {e} -> {m3u_url}")
        return False


def is_old_arb_entry(extinf: str, url: str) -> bool:
    combined = f"{extinf} {url}".lower()
    return (
        "arb.stream" in combined
        or "canlitv.fun/live/arb" in combined
        or re.search(r"(?:^|[\s,=])arb\s*tv(?=$|[\s,])", combined) is not None
    )


def replace_arb_force(playlist_path: Path, stream_url: str) -> None:
    content = playlist_path.read_text(encoding="utf-8") if playlist_path.exists() else "#EXTM3U\n"

    marker_re = re.compile(rf"\n?{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}\n?", flags=re.DOTALL)
    cleaned = marker_re.sub("\n", content)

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
    candidates, headers = capture_candidates(TARGET_URL)
    if not candidates:
        print("ОШИБКА: кандидаты .m3u8 не найдены.")
        sys.exit(1)

    verified_url = None
    for candidate in candidates:
        if verify_hash_stream(candidate, headers):
            verified_url = candidate
            break

    if not verified_url:
        print("ОШИБКА: ни один hash не прошёл проверку. Плейлист не изменён.")
        sys.exit(1)

    replace_arb_force(PLAYLIST_FILE, verified_url)
    print("ОБНОВЛЕНО (проверенный hash):", verified_url)


if __name__ == "__main__":
    main()
