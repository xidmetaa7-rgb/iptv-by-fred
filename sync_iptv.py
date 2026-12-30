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

# Необязательно: если в исходнике названия групп немного поменяются,
# можно искать по ключевым словам в group-title (регистр не важен)
GROUP_KEYWORDS = [
    "познавательные",
    "kino+",
    "sport",
    "спорт",
]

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

def is_target_group(group: str) -> bool:
    if group in ALLOWED_GROUPS:
        return True
    group_lower = group.lower()
    return any(kw in group_lower for kw in GROUP_KEYWORDS)

def main():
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

    extinf = None
    for line in lines:
        line = line.strip()
        if not line:
            continue

        if line.startswith("#EXTINF"):
            extinf = line
        elif line.startswith("http") and extinf:
            group = get_group_title(extinf)
            if is_target_group(group) and line not in seen_urls:
                seen_urls.add(line)
                output.append(extinf)
                output.append(line)
                kept_count += 1
            extinf = None

    # Перезаписываем файл: новые ссылки/токены добавляются, старые удаляются
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(output) + "\n")

    print(f"Готово! Обновлено каналов в '{OUTPUT_FILE}': {kept_count}")

if __name__ == "__main__":
    main()