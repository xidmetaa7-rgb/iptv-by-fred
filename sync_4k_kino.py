import os
import re
import urllib.request

SOURCE_URL = "https://raw.githubusercontent.com/slava-67/TV/IPTV/avto-full.m3u"
TARGET_FILE = "IPTV by Farid Sadikh.m3u"
TARGET_GROUP = "4K KINO ZAL(VPN)"


def fetch_source_playlist(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.read().decode("utf-8", errors="ignore")


def parse_m3u_entries(content: str):
    """Разбивает m3u на заголовок и список блоков (extinf + дополнительные строки + url)."""
    lines = content.splitlines()
    header = []
    entries = []
    current_entry = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        if stripped.startswith("#EXTM3U"):
            header.append(line)
            continue

        if stripped.startswith("#EXTINF"):
            if current_entry:
                entries.append("\n".join(current_entry))
            current_entry = [line]
        elif current_entry:
            current_entry.append(line)
            # Если строка не начинается с #, это ссылка на поток — блок завершён
            if not stripped.startswith("#"):
                entries.append("\n".join(current_entry))
                current_entry = []
        else:
            # Строки до первого EXTINF (комментарии и т.д.)
            header.append(line)

    if current_entry:
        entries.append("\n".join(current_entry))

    return "\n".join(header), entries


def get_group_title(entry: str) -> str:
    """Достаёт название категории из group-title="..." или #EXTGRP:..."""
    match_attr = re.search(r'group-title="([^"]*)"', entry, flags=re.IGNORECASE)
    if match_attr:
        return match_attr.group(1).strip()

    match_grp = re.search(r'^#EXTGRP:(.*)$', entry, flags=re.MULTILINE | re.IGNORECASE)
    if match_grp:
        return match_grp.group(1).strip()

    return ""


def main():
    print(f"Скачиваю {SOURCE_URL}...")
    source_content = fetch_source_playlist(SOURCE_URL)
    _, source_entries = parse_m3u_entries(source_content)

    # Забираем только категорию 4K KINO ZAL(VPN)
    target_norm = TARGET_GROUP.strip().lower()
    extracted_entries = [
        e for e in source_entries if get_group_title(e).lower() == target_norm
    ]

    if not extracted_entries:
        print(f"Внимание: категория '{TARGET_GROUP}' не найдена в исходнике. Мой файл не изменён.")
        return

    print(f"Найдено каналов в '{TARGET_GROUP}': {len(extracted_entries)}")

    # Читаем твой текущий плейлист (если он уже существует)
    if os.path.exists(TARGET_FILE):
        with open(TARGET_FILE, "r", encoding="utf-8") as f:
            my_content = f.read()
        my_header, my_entries = parse_m3u_entries(my_content)
    else:
        my_header = "#EXTM3U"
        my_entries = []

    if not my_header.strip():
        my_header = "#EXTM3U"

    # Удаляем ТОЛЬКО старую версию категории 4K KINO ZAL(VPN), остальные не трогаем
    kept_entries = [
        e for e in my_entries if get_group_title(e).lower() != target_norm
    ]

    # Собираем обновлённый файл: все твои старые каналы + свежий блок 4K KINO ZAL(VPN)
    final_entries = kept_entries + extracted_entries
    final_content = my_header.strip() + "\n" + "\n".join(final_entries) + "\n"

    with open(TARGET_FILE, "w", encoding="utf-8") as f:
        f.write(final_content)

    print(f"Готово! '{TARGET_FILE}' обновлён. Всего каналов: {len(final_entries)}")


if __name__ == "__main__":
    main()