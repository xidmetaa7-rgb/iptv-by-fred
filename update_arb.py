import re
import sys
import time
from pathlib import Path

PAGE = "https://www.canlitv.diy/arb-tv"
PLAYLIST = Path("playlist.m3u")   # имя твоего плейлиста
CHANNEL = "ARB TV"                # название канала в плейлисте
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


def find_stream():
    """Открывает сайт в браузере и ловит m3u8 вместе с hash/token."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        context = browser.new_context(user_agent=UA)
        page = context.new_page()
        found = []
        context.on("request", lambda r: found.append((r.url, r.headers.get("referer", PAGE)))
                   if ".m3u8" in r.url.split("?")[0] else None)

        page.goto(PAGE, wait_until="domcontentloaded", timeout=60000)
        for _ in range(3):                      # пробуем нажать Play
            time.sleep(5)
            for frame in page.frames:
                try:
                    frame.click("video, .jw-icon-display, .vjs-big-play-button, [class*=play]",
                                timeout=1000)
                except Exception:
                    pass
        time.sleep(5)

        best = None
        for url, ref in found:
            try:
                res = context.request.get(url, headers={"Referer": ref}, timeout=15000)
                body = res.text() if res.ok else ""
            except Exception:
                continue
            print("найдено:", res.status, url)
            if body.startswith("#EXTM3U"):
                if "#EXT-X-STREAM-INF" in body:  # главный плейлист
                    best = (url, ref)
                    break
                best = best or (url, ref)
        browser.close()
        return best


def is_arb(name):
    """ARB, ARB TV, AZ: Arb TV HD, ARB TV (720p). Но не ARB 24 / ARB Güneş."""
    name = re.sub(r"\(.*?\)|\[.*?\]", " ", name.casefold())
    name = re.sub(r"^\s*az\s*[:|\-]", " ", name)
    words = [w for w in re.findall(r"\w+", name) if w not in ("hd", "fhd", "sd", "az", "tv")]
    return words == ["arb"]


def update_playlist(text, url, referer):
    """Меняет только блок канала ARB TV, остальное не трогает."""
    lines = text.splitlines()
    block = [f"#EXTVLCOPT:http-referrer={referer}", url]

    for i, line in enumerate(lines):
        if not line.startswith("#EXTINF"):
            continue
        if not is_arb(line.rsplit(",", 1)[-1]):
            continue
        print("канал в плейлисте:", line)
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or lines[j].startswith("#")) \
                and not lines[j].startswith("#EXTINF"):
            j += 1
        if j < len(lines) and not lines[j].startswith("#"):
            print("старая ссылка:", lines[j])
            keep = [x for x in lines[i + 1:j] if not x.startswith("#EXTVLCOPT:http-referrer")]
            lines[i + 1:j + 1] = keep + block
        else:
            lines[i + 1:i + 1] = block
        break
    else:
        print("ARB TV не найден, добавляю в конец")
        lines = lines or ["#EXTM3U"]
        lines += [f"#EXTINF:-1,{CHANNEL}"] + block

    return "\n".join(lines) + "\n"


def main():
    stream = find_stream()
    if not stream:
        sys.exit("Поток не найден, плейлист не изменён")
    old = PLAYLIST.read_text(encoding="utf-8-sig") if PLAYLIST.exists() else "#EXTM3U\n"
    PLAYLIST.write_text(update_playlist(old, *stream), encoding="utf-8")
    print("новая ссылка:", stream[0])


if __name__ == "__main__":
    main()
