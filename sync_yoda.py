import re
from pathlib import Path
from urllib.parse import urljoin
import requests
from playwright.sync_api import sync_playwright

TARGET_URL = "https://yoda.az/"
PLAYLIST_FILE = Path("IPTV by Farid Sadikh.m3u")
M3U_PATTERN = re.compile(r"\.m3u8?(?:$|\?)", re.IGNORECASE)
CHANNEL_KEYWORDS = ("arb24", "arb 24", "arb")

GROUP_NAME = "Azerbaijan"
START_MARKER = "# BEGIN YODA AUTO-SYNC"
END_MARKER = "# END YODA AUTO-SYNC"


def capture_arb_m3u_urls(url: str, timeout_ms: int = 30000) -> dict[str, dict]:
    captured: dict[str, dict] = {}
    current_label = "ARB"

    def handle_response(response):
        req_url = response.url
        content_type = (response.headers.get("content-type") or "").lower()
        if M3U_PATTERN.search(req_url) or "mpegurl" in content_type or "x-mpegurl" in content_type:
            if req_url not in captured:
                req_headers = response.request.headers
                captured[req_url] = {
                    "label": current_label,
                    "referer": req_headers.get("referer") or url,
                    "origin": req_headers.get("origin") or url.rstrip("/"),
                    "user_agent": req_headers.get("user-agent") or "Mozilla/5.0",
                }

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
        page.wait_for_timeout(4000)

        locators = page.locator("a, button, [role='button'], li, div, span")
        count = min(locators.count(), 400)

        for target_name, label in [("arb24", "ARB24"), ("arb", "ARB")]:
            for i in range(count):
                el = locators.nth(i)
                try:
                    txt = (el.inner_text(timeout=300) or "").strip().lower()
                except Exception:
                    continue
                if not txt or len(txt) > 60:
                    continue
                if target_name == "arb" and ("arb24" in txt or "arb 24" in txt):
                    continue
                if target_name in txt:
                    current_label = label
                    try:
                        el.scroll_into_view_if_needed(timeout=1500)
                        el.click(timeout=2000)
                        page.wait_for_timeout(5000)
                        break
                    except Exception:
                        continue

        cookies = context.cookies()
        cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
        browser.close()

    for meta in captured.values():
        meta["cookie"] = cookie_header

    return captured


def classify_channel(url: str, label: str) -> str | None:
    text = f"{label} {url}".lower()
    if "arb24" in text or "arb 24" in text:
        return "ARB24"
    if "arb" in text:
        return "ARB"
    return None


def fetch_raw_playlist(m3u_url: str, meta: dict) -> str:
    headers = {
        "User-Agent": meta.get("user_agent", "Mozilla/5.0"),
        "Referer": meta.get("referer", TARGET_URL),
        "Origin": meta.get("origin", TARGET_URL.rstrip("/")),
    }
    if meta.get("cookie"):
        headers["Cookie"] = meta["cookie"]

    resp = requests.get(m3u_url, headers=headers, timeout=25)
    resp.raise_for_status()
    return resp.text


def build_channel_blocks(raw_text: str, base_url: str, channel_name: str) -> list[str]:
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    extinf = f'#EXTINF:-1 group-title="{GROUP_NAME}",{channel_name}'
    blocks: list[str] = []

    for ln in lines:
        if ln.startswith("#EXTINF"):
            extinf = f'#EXTINF:-1 group-title="{GROUP_NAME}",{channel_name}'
        elif not ln.startswith("#"):
            full_url = urljoin(base_url, ln)
            blocks.append(f"{extinf}\n{full_url}")

    if not blocks:
        blocks.append(f"{extinf}\n{base_url}")

    return blocks


def parse_m3u_entries(text: str) -> list[tuple[str, str]]:
    """
    Fayldakı (#EXTINF, url) cütlüklərini saxlayır;
    başlıq/şərh sətirlərini ayrıca qaytarmır (yalnız blok əvəzetmə üçün istifadə olunur).
    """
    lines = text.splitlines()
    entries: list[tuple[str, str]] = []
    pending_extinf: str | None = None

    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("#EXTINF"):
            pending_extinf = s
        elif not s.startswith("#"):
            extinf = pending_extinf or '#EXTINF:-1 group-title="Azerbaijan",Channel'
            entries.append((extinf, s))
            pending_extinf = None

    return entries


def is_replaced_channel(extinf: str, url: str, target_channels: set[str]) -> bool:
    combined = f"{extinf} {url}".lower()
    for ch in target_channels:
        if ch.lower() == "arb24" and ("arb24" in combined or "arb 24" in combined):
            return True
        if ch.lower() == "arb" and "arb" in combined and "arb24" not in combined and "arb 24" not in combined:
            return True
    return False


def replace_only_target_channels(playlist_path: Path, channel_blocks: dict[str, list[str]]) -> bool:
    if not channel_blocks:
        return False

    if not playlist_path.exists():
        content = "#EXTM3U\n"
    else:
        content = playlist_path.read_text(encoding="utf-8")

    # 1. Əvvəlki marker blokunu varsa təmizlə
    marker_pattern = re.compile(
        rf"\n?{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}\n?",
        flags=re.DOTALL,
    )
    cleaned_content = marker_pattern.sub("\n", content)

    # 2. Yalnız əvəz ediləcək kanalların (məs. ARB, ARB24) köhnə qeydlərini sil, digərlərini saxla
    target_names = set(channel_blocks.keys())
    raw_lines = cleaned_content.splitlines()
    kept_lines: list[str] = []
    i = 0
    header_kept = False

    while i < len(raw_lines):
        line = raw_lines[i]
        stripped = line.strip()

        if stripped == "#EXTM3U":
            if not header_kept:
                kept_lines.append("#EXTM3U")
                header_kept = True
            i += 1
            continue

        if stripped.startswith("#EXTINF"):
            extinf_line = stripped
            url_line = raw_lines[i + 1].strip() if i + 1 < len(raw_lines) else ""
            if is_replaced_channel(extinf_line, url_line, target_names):
                i += 2 if url_line and not url_line.startswith("#") else 1
                continue
            kept_lines.append(extinf_line)
            if url_line:
                kept_lines.append(url_line)
                i += 2
            else:
                i += 1
            continue

        # Digər şərhlər/boş sətirlər (əgər kəsilmiş ARB URL-i deyilsə)
        kept_lines.append(line)
        i += 1

    if not header_kept:
        kept_lines.insert(0, "#EXTM3U")

    # 3. Yeni blokları group-title="Azerbaijan" ilə əlavə et
    new_section: list[str] = [START_MARKER]
    for ch_name in ("ARB24", "ARB"):
        if ch_name in channel_blocks:
            new_section.extend(channel_blocks[ch_name])
    new_section.append(END_MARKER)

    base_text = "\n".join(kept_lines).rstrip()
    final_text = base_text + "\n" + "\n".join(new_section) + "\n"

    if final_text != content:
        playlist_path.write_text(final_text, encoding="utf-8")
        return True
    return False


def main():
    captured = capture_arb_m3u_urls(TARGET_URL)
    if not captured:
        print("Heç bir .m3u/.m3u8 link tutulmadı.")
        return

    channel_blocks: dict[str, list[str]] = {}
    for m3u_url, meta in captured.items():
        ch_name = classify_channel(m3u_url, meta["label"])
        if not ch_name:
            continue
        try:
            raw = fetch_raw_playlist(m3u_url, meta)
            blocks = build_channel_blocks(raw, m3u_url, ch_name)
            channel_blocks.setdefault(ch_name, []).extend(blocks)
        except Exception as e:
            print(f"Xəta ({ch_name} - {m3u_url}): {e}")

    if not channel_blocks:
        print("ARB / ARB24 üçün uyğun axın tapılmadı.")
        return

    if replace_only_target_channels(PLAYLIST_FILE, channel_blocks):
        print("Yalnız ARB / ARB24 yeniləndi (group-title=\"Azerbaijan\").")
    else:
        print("Dəyişiklik olmadı.")


if __name__ == "__main__":
    main()
