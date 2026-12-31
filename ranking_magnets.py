"""
拉取 JavDB 排行榜磁力（字幕優先）

支援：
  - yearly  : 年度有碼榜（解析 JavDB 年度報告，預設 TOP 20）
  - monthly : 月榜
  - weekly  : 週榜
"""
import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from typing import Any, Dict, List
from urllib.parse import urljoin

from javdb_magnet_crawler import JavDBMagnetCrawler, FIXED_CHROME_UA
from batch_subtitle_magnets import pick_best_magnet, valid_magnet_url, is_subtitle_magnet

RANK_LABELS = {
    "yearly": "年榜",
    "monthly": "月榜",
    "weekly": "周榜",
}


def extract_code(movie: Dict[str, Any]) -> str:
    """從影片標題開頭提取番號；失敗則使用 JavDB 短代碼。"""
    title = (movie.get("title") or "").strip()
    m = re.match(r"^\s*([A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+)", title)
    if m:
        return m.group(1).upper()
    return (movie.get("code") or "").upper()


def fetch_yearly_movies(crawler: JavDBMagnetCrawler, limit: int, year: int) -> List[Dict[str, Any]]:
    url = f"{crawler.base_url}/reports/{year}"
    crawler.session.headers["User-Agent"] = FIXED_CHROME_UA
    resp = crawler._make_request(
        url, None, skip_ua_rotation=True,
        extra_headers={"Referer": crawler.base_url + "/"},
    )
    if not resp:
        return []
    html = resp.text
    marker = "const MOVIES_BY_TYPE = "
    start = html.find(marker)
    if start < 0:
        crawler.logger.error("年度報告中找不到排行榜資料")
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(html[start + len(marker):])
    except Exception as e:
        crawler.logger.error(f"解析年度排行榜資料失敗: {e}")
        return []

    # 優先使用「有碼 TOP 20」(key "0")，沒有則使用綜合總榜 ("all")
    raw_items = data.get("0") or data.get("all") or []
    movies: List[Dict[str, Any]] = []
    for index, item in enumerate(raw_items[:limit], 1):
        detail_url = urljoin(crawler.base_url, item.get("url", ""))
        movies.append({
            "rank": index,
            "code": str(item.get("number") or "").upper(),
            "title": item.get("title") or "",
            "detail_url": detail_url,
            "score": item.get("score") or 0,
            "actors": item.get("actors") or [],
        })
    return movies


def fetch_rank_movies(crawler: JavDBMagnetCrawler, rank_type: str, limit: int, year: int) -> List[Dict[str, Any]]:
    if rank_type == "yearly":
        return fetch_yearly_movies(crawler, limit, year)

    crawler.session.headers["User-Agent"] = FIXED_CHROME_UA
    params = {"p": rank_type, "t": "censored", "page": 1}
    resp = crawler._make_request(
        f"{crawler.base_url}/rankings/movies", params,
        skip_ua_rotation=True,
        extra_headers={"Referer": crawler.base_url + "/"},
    )
    if not resp:
        return []
    movies = crawler._parse_rankings_page(resp.text, limit)
    for movie in movies:
        movie["code"] = extract_code(movie)
    return movies


def save_outputs(records: List[Dict[str, Any]], rank_type: str, out_dir: str, stem: str):
    os.makedirs(out_dir, exist_ok=True)
    label = RANK_LABELS.get(rank_type, rank_type)

    json_path = os.path.join(out_dir, f"{stem}.json")
    payload = {
        "rank_type": rank_type,
        "label": label,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "items": records,
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    txt_path = os.path.join(out_dir, f"{stem}_纯磁力.txt")
    tsv_path = os.path.join(out_dir, f"{stem}_对照表.tsv")
    with open(txt_path, "w", encoding="utf-8") as ftxt, open(tsv_path, "w", encoding="utf-8", newline="") as ftsv:
        writer = csv.writer(ftsv, delimiter="\t")
        writer.writerow(["排名", "番號", "字幕", "標籤", "磁力標題", "大小", "磁力"])
        for r in records:
            url = r.get("magnet") or ""
            if url:
                ftxt.write(url + "\n")
                writer.writerow([
                    r.get("rank", ""), r.get("code", ""),
                    "是" if r.get("subtitle") else "否",
                    ",".join(r.get("tags") or []),
                    r.get("title") or "", r.get("size") or "", url,
                ])
            else:
                writer.writerow([
                    r.get("rank", ""), r.get("code", ""), "否", "", "", "",
                    f"未找到({r.get('status', '')})",
                ])
    return json_path, txt_path, tsv_path


def main():
    parser = argparse.ArgumentParser(description="拉取 JavDB 排行榜磁力（字幕優先）")
    parser.add_argument("--ranking", required=True, choices=["yearly", "monthly", "weekly"], help="排行榜類型")
    parser.add_argument("--limit", type=int, default=0, help="取得前 N 部（預設：年榜 20，月/週榜 30）")
    parser.add_argument("--year", type=int, default=datetime.now().year, help="年榜年份（預設今年）")
    parser.add_argument("--output-dir", default="magnet", help="輸出目錄")
    parser.add_argument("--stem", default="", help="輸出檔名前綴")
    args = parser.parse_args()

    limit = args.limit
    if limit <= 0:
        limit = 20 if args.ranking == "yearly" else 30
    if args.ranking == "yearly":
        limit = min(limit, 20)

    label = RANK_LABELS[args.ranking]
    if args.stem:
        stem = args.stem
    elif args.ranking == "yearly":
        stem = f"ranking_yearly_{args.year}_subtitle_first"
    else:
        stem = f"ranking_{args.ranking}_subtitle_first"

    print(f"正在獲取 JavDB 有碼{label}前 {limit} 部並挑選磁力（字幕優先）...")
    crawler = JavDBMagnetCrawler()
    movies = fetch_rank_movies(crawler, args.ranking, limit, args.year)
    if not movies:
        print("沒有取得排行榜資料")
        return
    print(f"排行榜共取得 {len(movies)} 部影片")

    records: List[Dict[str, Any]] = []
    found = subtitle_count = 0

    for index, movie in enumerate(movies, 1):
        code = movie.get("code") or ""
        print(f"[{index}/{len(movies)}] {code}")
        record: Dict[str, Any] = {
            "rank": movie.get("rank", index),
            "code": code,
            "movie_title": movie.get("title") or "",
            "score": movie.get("score") or 0,
            "status": "not_found",
            "magnet": "",
            "subtitle": False,
            "tags": [],
            "title": "",
            "size": "",
            "detail_url": movie.get("detail_url") or "",
            "candidates": 0,
            "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        try:
            detail_url = movie.get("detail_url")
            if detail_url:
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
                        subtitle_count += 1
                else:
                    record["status"] = "no_magnet"
        except Exception as e:
            record["status"] = f"error: {e}"
            print(f"  錯誤: {e}")

        records.append(record)
        save_outputs(records, args.ranking, args.output_dir, stem)
        if record["status"] == "ok":
            print(f"  -> ok | 字幕={'是' if record['subtitle'] else '否'} | {record['title']} | {record['size']}")
        else:
            print(f"  -> {record['status']}")

    json_path, txt_path, tsv_path = save_outputs(records, args.ranking, args.output_dir, stem)
    print("\n===== 完成 =====")
    print(f"總數: {len(records)} | 取得磁力: {found} | 其中字幕: {subtitle_count}")
    print(f"JSON: {json_path}")
    print(f"純磁力: {txt_path}")
    print(f"對照表: {tsv_path}")


if __name__ == "__main__":
    main()
