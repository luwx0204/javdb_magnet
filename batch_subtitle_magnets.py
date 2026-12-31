"""
批次查詢番號磁力（字幕優先）

讀取每行一個番號的純清單，逐一查詢 JavDB，每部影片挑選一個最佳磁力：
  1. 有「字幕/中字/Subtitle/中文」標籤（且優先高清）
  2. 無字幕時選高清
  3. 都沒有時選第一個可用磁力

輸出：
  - 純磁力清單 txt（每行一個 magnet，順序與輸入番號一致）
  - TSV 對照表（番號、是否字幕、標籤、標題、大小、磁力）
  - JSON 詳細結果（可斷點續傳）
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup
from urllib.parse import urljoin

from javdb_magnet_crawler import JavDBMagnetCrawler, MagnetLink
from utils import parse_size

SUBTITLE_KEYWORDS = ("字幕", "中字", "subtitle", "chinese", "中文", "简中", "繁中", "简日", "繁日")
HD_KEYWORDS = ("高清", "hd", "4k", "1080p", "720p")


def is_subtitle_magnet(m: MagnetLink) -> bool:
    haystack = " ".join([",".join(m.tags or []), m.title or "", m.copy_url or ""]).lower()
    return any(k.lower() in haystack for k in SUBTITLE_KEYWORDS)


def is_hd_magnet(m: MagnetLink) -> bool:
    haystack = " ".join([",".join(m.tags or []), m.title or ""]).lower()
    return any(k.lower() in haystack for k in HD_KEYWORDS)


def valid_magnet_url(m: MagnetLink) -> str:
    url = (m.copy_url or m.magnet_url or "").strip()
    if url.startswith("magnet:?xt=urn:btih:"):
        return url
    return ""


def pick_best_magnet(magnets: List[MagnetLink]) -> Optional[MagnetLink]:
    """字幕優先；同為字幕時高清優先；保留原始頁面順序。"""
    usable = [m for m in magnets if valid_magnet_url(m)]
    if not usable:
        return None

    subtitle = [m for m in usable if is_subtitle_magnet(m)]
    subtitle_hd = [m for m in subtitle if is_hd_magnet(m)]
    hd = [m for m in usable if is_hd_magnet(m)]

    if subtitle_hd:
        return subtitle_hd[0]
    if subtitle:
        return subtitle[0]
    if hd:
        return hd[0]
    return usable[0]


def find_detail_url(crawler: JavDBMagnetCrawler, movie_code: str) -> Optional[str]:
    """搜尋番號並要求搜尋結果的精確番號匹配。"""
    search_url = f"{crawler.base_url}/search"
    response = crawler._make_request(search_url, {"q": movie_code})
    if not response:
        return None

    soup = BeautifulSoup(response.text, "html.parser")
    items = soup.find_all("div", class_="item")
    wanted = movie_code.strip().upper()

    for item in items:
        link = item.find("a", href=True)
        if not link:
            continue
        strong = item.select_one(".video-title strong")
        if strong:
            found_code = strong.get_text(strip=True).upper()
        else:
            title_elem = item.select_one(".video-title")
            found_code = title_elem.get_text(" ", strip=True).split(" ")[0].upper() if title_elem else ""
        if found_code == wanted:
            return urljoin(crawler.base_url, link["href"])

    # 寬鬆後備：比對視頻標題開頭或完整詞
    for item in items:
        link = item.find("a", href=True)
        title_elem = item.select_one(".video-title")
        if not link or not title_elem:
            continue
        if re.search(rf"(?<![A-Z0-9]){re.escape(wanted)}(?![A-Z0-9])", title_elem.get_text(" ", strip=True).upper()):
            return urljoin(crawler.base_url, link["href"])

    return None


def load_codes(path: str) -> List[str]:
    codes = []
    seen = set()
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            code = line.strip()
            if not code or code.startswith("#"):
                continue
            code = code.upper()
            if code not in seen:
                seen.add(code)
                codes.append(code)
    return codes


def load_id_map(path: str) -> Dict[str, Dict[str, Any]]:
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"讀取 ID 映射失敗: {e}")
    return {}


def resolve_ids_with_cli(codes: List[str], cli_path: str, id_map: Dict[str, Dict[str, Any]],
                         out_path: str, workers: int = 3) -> Dict[str, Dict[str, Any]]:
    """用 javdb-cli 的公開番號前綴列表補齊 code -> JavDB ID（無需登入）。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    groups = defaultdict(list)
    for c in codes:
        groups[c.split("-")[0]].append(c)

    todo = {p: cs for p, cs in groups.items()
            if any(c.upper() not in id_map for c in cs)}
    if not todo:
        return id_map

    def fetch(prefix: str):
        last_err = ""
        for attempt in range(3):
            try:
                proc = subprocess.run(
                    [cli_path, "--host", "mirror", "code", prefix, "--all", "--limit", "100", "--json"],
                    capture_output=True, timeout=180,
                )
                if proc.returncode == 0:
                    return prefix, json.loads(proc.stdout.decode("utf-8")), ""
                last_err = proc.stderr.decode("utf-8", "replace")[-300:]
            except Exception as e:
                last_err = str(e)
            time.sleep(1 + attempt * 2)
        return prefix, None, last_err

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [ex.submit(fetch, p) for p in sorted(todo)]
        for fut in as_completed(futs):
            prefix, data, err = fut.result()
            if data is None:
                print(f"  [ID] {prefix} 查詢失敗: {err}")
                continue
            wanted = {c.upper() for c in todo[prefix]}
            found = 0
            for movie in data.get("movies", []):
                number = str(movie.get("number", "")).upper()
                if number in wanted:
                    id_map[number] = {
                        "id": movie.get("id"),
                        "number": movie.get("number"),
                        "release_date": movie.get("release_date"),
                        "title": movie.get("title"),
                        "magnets_count": movie.get("magnets_count"),
                        "has_cnsub": movie.get("has_cnsub"),
                    }
                    found += 1
            print(f"  [ID] {prefix}: {found}/{len(wanted)}")

    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(id_map, f, ensure_ascii=False, indent=2)
    return id_map


def save_outputs(results: Dict[str, Dict[str, Any]], codes: List[str], out_dir: str, stem: str):
    os.makedirs(out_dir, exist_ok=True)

    json_path = os.path.join(out_dir, f"{stem}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    txt_path = os.path.join(out_dir, f"{stem}_纯磁力.txt")
    tsv_path = os.path.join(out_dir, f"{stem}_对照表.tsv")
    with open(txt_path, "w", encoding="utf-8") as ftxt, open(tsv_path, "w", encoding="utf-8") as ftsv:
        ftsv.write("番號\t字幕\t標籤\t標題\t大小\t磁力\n")
        for code in codes:
            r = results.get(code)
            if not r:
                continue
            url = r.get("magnet") or ""
            if url:
                ftxt.write(url + "\n")
                ftsv.write("\t".join([
                    code,
                    "是" if r.get("subtitle") else "否",
                    ",".join(r.get("tags") or []),
                    r.get("title") or "",
                    r.get("size") or "",
                    url,
                ]) + "\n")
            else:
                ftsv.write("\t".join([code, "否", "", "", "", f"未找到({r.get('status', '')})"]) + "\n")
    return json_path, txt_path, tsv_path


def main():
    parser = argparse.ArgumentParser(description="批次查詢番號磁力（字幕優先）")
    parser.add_argument("input", help="番號清單 txt，每行一個番號")
    parser.add_argument("--output-dir", default="magnet", help="輸出目錄（默認 magnet）")
    parser.add_argument("--stem", default="", help="輸出檔名前綴（默認取輸入檔名）")
    parser.add_argument("--force", action="store_true", help="忽略既有 JSON 進度，重新查詢全部")
    parser.add_argument("--limit", type=int, default=0, help="只查前 N 個（0=全部）")
    parser.add_argument("--id-map", default="code_id_map.json", help="番號->JavDB ID 的 JSON 映射檔")
    parser.add_argument("--javdb-cli", default="", help="javdb-cli 執行檔路徑（可選，用於自動解析番號->ID）")
    parser.add_argument("--workers", type=int, default=3, help="javdb-cli 解析 ID 的並發數")
    args = parser.parse_args()

    codes = load_codes(args.input)
    if args.limit:
        codes = codes[:args.limit]
    if not codes:
        print("清單為空")
        return

    if not args.stem:
        base = os.path.splitext(os.path.basename(args.input))[0]
        args.stem = re.sub(r'[\\/:*?"<>|]+', '_', base).strip() or "subtitle_first"

    os.makedirs(args.output_dir, exist_ok=True)
    id_map = load_id_map(args.id_map)
    if args.javdb_cli:
        id_map = resolve_ids_with_cli(codes, args.javdb_cli, id_map, args.id_map, args.workers)
    json_path = os.path.join(args.output_dir, f"{args.stem}.json")
    results: Dict[str, Dict[str, Any]] = {}
    if os.path.exists(json_path) and not args.force:
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                results = json.load(f)
            print(f"讀取既有進度: {len(results)} 筆")
        except Exception:
            results = {}

    crawler = JavDBMagnetCrawler()
    total = len(codes)
    found = 0
    subtitle_found = 0

    for index, code in enumerate(codes, 1):
        cached = results.get(code)
        if cached and cached.get("status") in ("ok", "not_found", "not_in_id_map", "no_magnet"):
            if cached.get("magnet"):
                found += 1
                if cached.get("subtitle"):
                    subtitle_found += 1
            print(f"[{index}/{total}] 跳過已完成: {code}")
            continue

        print(f"[{index}/{total}] 查詢: {code}")
        record: Dict[str, Any] = {
            "code": code,
            "status": "not_found",
            "magnet": "",
            "subtitle": False,
            "tags": [],
            "title": "",
            "size": "",
            "detail_url": "",
            "candidates": 0,
            "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        try:
            id_info = id_map.get(code) or id_map.get(code.upper())
            if id_info and id_info.get("id"):
                detail_url = f"{crawler.base_url}/v/{id_info['id']}"
            else:
                detail_url = find_detail_url(crawler, code)
            if not detail_url:
                record["status"] = "not_in_id_map" if id_map else "not_found"
            if detail_url:
                record["detail_url"] = detail_url
                magnets = crawler.get_movie_magnet_links(detail_url)
                record["candidates"] = len(magnets)
                best = pick_best_magnet(magnets)
                if best:
                    record.update({
                        "status": "ok",
                        "magnet": valid_magnet_url(best),
                        "subtitle": is_subtitle_magnet(best),
                        "tags": best.tags or [],
                        "title": best.title or "",
                        "size": best.size or "",
                    })
                    found += 1
                    if record["subtitle"]:
                        subtitle_found += 1
                else:
                    record["status"] = "no_magnet"
        except Exception as e:
            record["status"] = f"error: {e}"
            print(f"  錯誤: {e}")

        results[code] = record
        save_outputs(results, codes, args.output_dir, args.stem)
        if record["status"] != "ok":
            print(f"  -> {record['status']}")
        else:
            print(f"  -> {record['status']} | 字幕={'是' if record['subtitle'] else '否'} | {record['title']} | {record['size']}")

        # 進度存檔後稍作間隔（爬蟲本身已延遲 2-4 秒/請求）
        if index < total:
            time.sleep(0.5)

    json_path, txt_path, tsv_path = save_outputs(results, codes, args.output_dir, args.stem)
    missing = [c for c in codes if not results.get(c, {}).get("magnet")]
    print("\n===== 完成 =====")
    print(f"總數: {total} | 取得磁力: {found} | 其中字幕: {subtitle_found} | 未取得: {len(missing)}")
    if missing:
        print("未取得番號: " + ", ".join(missing))
    print(f"JSON: {json_path}")
    print(f"純磁力: {txt_path}")
    print(f"對照表: {tsv_path}")
    print(f"ID 映射: {args.id_map}")


if __name__ == "__main__":
    main()
