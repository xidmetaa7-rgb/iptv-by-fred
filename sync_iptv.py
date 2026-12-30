import re
import requests

# Исходный плейлист, который часто обновляется
SOURCE_URL = "https://raw.githubusercontent.com/slava-67/TV/IPTV/iptv.m3u"

# Твой итоговый файл в репозитории
MY_FILE = "IPTV by Farid Sadikh.m3u"

def parse_m3u(text: str):
    """Разбирает M3U на список (extinf, url)"""
    items = []
    extinf = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            extinf = line
        elif line.startswith("http") and extinf:
            items.append((extinf, line))
            extinf = None
    return items

def get_channel_key(extinf: str) -> str:
    """Достаёт чистое название канала после последней запятой для сравнения"""
    name = extinf.split(",")[-1].strip().lower()
    return re.sub(r"\s+", " ", name)

def get_stream_id(url: str) -> str:
    """Если ссылка от live.uspeh.my/8088/..., возвращает ID канала (8088)"""
    m = re.search(r"live\.uspeh\.my/(\d+)/", url)
    return m.group(1) if m else ""

def main():
    # 1. Читаем ТВОЙ текущий плейлист — НИЧЕГО из него не удаляется
    try:
        with open(MY_FILE, "r", encoding="utf-8") as f:
            my_items = parse_m3u(f.read())
    except FileNotFoundError:
        print(f"Файл {MY_FILE} не найден!")
        return

    # 2. Скачиваем свежий исходник
    try:
        resp = requests.get(SOURCE_URL, timeout=25)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        source_items = parse_m3u(resp.text)
    except Exception as e:
        print(f"Ошибка загрузки источника: {e}")
        return

    # 3. Собираем словарь свежих ссылок из источника
    fresh_by_id = {}
    fresh_by_name = {}

    for src_ext, src_url in source_items:
        sid = get_stream_id(src_url)
        if sid:
            fresh_by_id[sid] = (src_ext, src_url)
        key = get_channel_key(src_ext)
        if key:
            fresh_by_name[key] = (src_ext, src_url)

    # 4. Обновляем только ссылки/токены в ТВОЁМ списке, ничего не удаляя
    updated_count = 0
    output = ["#EXTM3U"]

    for my_ext, my_url in my_items:
        sid = get_stream_id(my_url)
        key = get_channel_key(my_ext)

        new_url = my_url

        if sid and sid in fresh_by_id:
            candidate_url = fresh_by_id[sid][1]
            if candidate_url != my_url:
                new_url = candidate_url
                updated_count += 1
        elif key and key in fresh_by_name:
            candidate_url = fresh_by_name[key][1]
            if candidate_url != my_url:
                new_url = candidate_url
                updated_count += 1

        output.append(my_ext)
        output.append(new_url)

    with open(MY_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(output) + "\n")

    print(f"Готово! Сохранено твоих каналов: {len(my_items)}, обновлено ссылок: {updated_count}")

if __name__ == "__main__":
    main()
