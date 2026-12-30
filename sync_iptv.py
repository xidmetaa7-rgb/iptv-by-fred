import re
import requests

# Исходный плейлист, который часто обновляется
SOURCE_URL = "https://raw.githubusercontent.com/slava-67/TV/IPTV/iptv.m3u"

# Твой итоговый файл в репозитории
OUTPUT_FILE = "IPTV by Farid Sadikh.m3u"

# Группы, которые мы забираем из источника целиком
ALLOWED_GROUPS = [
    "🔎 ПОЗНАВАТЕЛЬНЫЕ",
    "KINO+📺",
    "Sport",
]

# Ключевые слова в group-title (регистр не важен)
GROUP_KEYWORDS = [
    "познавательные",
    "kino+",
    "sport",
    "спорт",
]

# Новая группа для каналов со словами vpn и test
BETA_GROUP_NAME = "Novie kanali BETA (VPN ,GEO BLOCK)"
BETA_KEYWORDS = ["vpn", "test"]

# Группа с твоими каналами, которую скрипт НЕ удаляет
KEEP_GROUPS = ["Azerbaijan", "Turkey"]

def get_group_title(extinf_line: str) -> str:
    """Извлекает значение group-title="..." из строки #EXTINF"""
    marker = 'group-title="'
    start = extinf_line.find(marker)
    if start == -1:
        return ""
    start += len(marker)
    end = extinf_line.find('"', start)
    if end == -1:
        return ""
    return extinf_line[start:end].strip()

def set_group_title(extinf_line: str, new_group: str) -> str:
    """Заменяет или добавляет group-title="..." в строку #EXTINF"""
    if 'group-title="' in extinf_line:
        return re.sub(r'group-title="[^"]*"', f'group-title="{new_group}"', extinf_line, count=1)
    parts = extinf_line.split(",", 1)
    if len(parts) == 2:
        return f'{parts[0]} group-title="{new_group}",{parts[1]}'
    return extinf_line

def is_target_group(group: str) -> bool:
    if group in ALLOWED_GROUPS:
        return True
    group_lower = group.lower()
    return any(kw in group_lower for kw in GROUP_KEYWORDS)

def is_beta_group(group: str) -> bool:
    group_lower = group.lower()
    return any(kw in group_lower for kw in BETA_KEYWORDS)

def get_existing_kept_channels():
    """Забирает твои каналы из KEEP_GROUPS (Azerbaijan), чтобы они не удалялись"""
    kept = []
    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return kept

    extinf = None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            extinf = line
        elif line.startswith("http") and extinf:
            if get_group_title(extinf) in KEEP_GROUPS:
                kept.append((extinf, line))
            extinf = None
    return kept

def main():
    # 1. Сохраняем твои каналы Azerbaijan из текущего файла
    kept_az_channels = get_existing_kept_channels()

    # 2. Загружаем свежий исходник slava-67
    try:
        resp = requests.get(SOURCE_URL, timeout=25)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        lines = resp.text.splitlines()
    except Exception as e:
        print(f"Ошибка загрузки источника: {e}")
        return

    output = ["#EXTM3U"]
    seen_urls = set()
    kept_count = 0
    beta_channels = []

    extinf = None
    for line in lines:
        line = line.strip()
        if not line:
            continue

        if line.startswith("#EXTINF"):
            extinf = line
        elif line.startswith("http") and extinf:
            group = get_group_title(extinf)
            if is_beta_group(group) and line not in seen_urls:
                seen_urls.add(line)
                beta_channels.append((set_group_title(extinf, BETA_GROUP_NAME), line))
            elif is_target_group(group) and line not in seen_urls:
                seen_urls.add(line)
                output.append(extinf)
                output.append(line)
                kept_count += 1
            extinf = None

    # 3. Добавляем группу Novie kanali BETA (VPN ,GEO BLOCK)
    for b_ext, b_url in beta_channels:
        output.append(b_ext)
        output.append(b_url)

    # 4. Возвращаем на место твои каналы Azerbaijan
    for az_ext, az_url in kept_az_channels:
        if az_url not in seen_urls:
            seen_urls.add(az_url)
            output.append(az_ext)
            output.append(az_url)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(output) + "\n")

    print(
        f"Готово! Основных: {kept_count}, "
        f"BETA (vpn/test): {len(beta_channels)}, "
        f"Azerbaijan сохранено: {len(kept_az_channels)}"
    )

if __name__ == "__main__":
    main()
