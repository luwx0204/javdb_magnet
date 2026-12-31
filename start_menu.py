"""start.bat 的互動選單：選擇番號清單、貼上番號或拉取排行榜磁力（字幕優先）。"""
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE_DIR = Path(__file__).resolve().parent


def find_javdb_cli():
    candidates = [
        BASE_DIR / "tools" / "javdb-cli" / "javdb.exe",
        BASE_DIR.parent / "tools" / "javdb-cli" / "javdb.exe",
        BASE_DIR / "tools" / "javdb-cli" / "javdb-cli",
        BASE_DIR.parent / "tools" / "javdb-cli" / "javdb-cli",
    ]
    for name in ("javdb-cli", "javdb.exe", "javdb"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for p in candidates:
        if p and Path(p).exists():
            return str(Path(p))
    return ""


def choose_file():
    """先讓使用者輸入/拖入路徑；直接按 Enter 則開檔案選擇視窗。"""
    print("\n請輸入番號清單檔案路徑（可直接把 .txt 拖進視窗），直接按 Enter 開啟檔案選擇視窗：")
    text = input("檔案路徑: ").strip().strip('"').strip("'")
    if text:
        return text
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askopenfilename(
            title="选择番号清单文件",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
        )
        root.destroy()
        return path or ""
    except Exception as e:
        print(f"無法開啟檔案選擇視窗: {e}")
        return input("請手動輸入檔案路徑: ").strip().strip('"').strip("'")


def run_batch_file(input_path: str, stem: str = ""):
    input_path = os.path.abspath(input_path)
    if not os.path.exists(input_path):
        print(f"找不到文件: {input_path}")
        return

    cmd = [
        sys.executable, str(BASE_DIR / "batch_subtitle_magnets.py"), input_path,
        "--id-map", str(BASE_DIR / "code_id_map.json"),
    ]
    javdb_cli = find_javdb_cli()
    if javdb_cli:
        cmd.extend(["--javdb-cli", javdb_cli])
    if stem:
        cmd.extend(["--stem", stem])
    subprocess.run(cmd, cwd=str(BASE_DIR))


def paste_codes():
    print("\n請貼上番號（可多行；支援空格、逗號、分號分隔；直接按 Enter 或輸入 END 結束）：")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if not line.strip() or line.strip().upper() == "END":
            break
        lines.append(line)

    tokens = re.split(r"[\s,;，；]+", " ".join(lines).upper())
    codes = []
    seen = set()
    for token in tokens:
        token = token.strip()
        if not token or token == "END":
            continue
        if not re.match(r"^[A-Z0-9]+(?:[-_][A-Z0-9]+)+$", token):
            continue
        if token not in seen:
            seen.add(token)
            codes.append(token)

    if not codes:
        print("沒有辨識到有效番號。")
        return

    print(f"共辨識到 {len(codes)} 個番號，開始查詢...")
    os.makedirs(BASE_DIR / "magnet", exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp_path = BASE_DIR / "magnet" / f"pasted_codes_{timestamp}.txt"
    tmp_path.write_text("\n".join(codes) + "\n", encoding="utf-8")
    try:
        run_batch_file(str(tmp_path), stem=f"pasted_{timestamp}_subtitle_first")
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass


def run_ranking():
    print("\n請選擇排行榜類型：")
    print("  1. 年榜（年度有碼 TOP 20，來自 JavDB 年度報告）")
    print("  2. 月榜（預設前 30）")
    print("  3. 周榜（預設前 30）")
    print("  0. 返回主選單")
    choice = input("請輸入序號（預設 2）: ").strip() or "2"
    mapping = {"1": "yearly", "2": "monthly", "3": "weekly"}
    if choice == "0":
        return
    rank_type = mapping.get(choice)
    if not rank_type:
        print("無效選項。")
        return

    default_limit = 20 if rank_type == "yearly" else 30
    raw_limit = input(f"要取得前多少名？（直接按 Enter 使用預設 {default_limit}）: ").strip()
    try:
        limit = int(raw_limit) if raw_limit else default_limit
    except ValueError:
        print("數量格式錯誤，使用預設值。")
        limit = default_limit
    if limit <= 0:
        limit = default_limit

    cmd = [
        sys.executable, str(BASE_DIR / "ranking_magnets.py"),
        "--ranking", rank_type, "--limit", str(limit),
        "--output-dir", str(BASE_DIR / "magnet"),
    ]
    subprocess.run(cmd, cwd=str(BASE_DIR))


def show_menu():
    print("""
==========================================
       JavDB 磁力工具（字幕優先）
==========================================
  1. 選擇/輸入番號清單檔案並查詢
  2. 貼上番號查詢
  3. 拉取排行榜磁力（年榜 / 月榜 / 周榜）
  0. 退出
==========================================
""")


def main():
    # 支援把檔案拖到 start.bat 上直接執行
    if len(sys.argv) > 1 and sys.argv[1] not in ("-h", "--help"):
        path = sys.argv[1]
        if os.path.exists(path):
            print(f"已選擇文件: {path}")
            run_batch_file(path)
            input("\n按 Enter 結束...")
            return

    while True:
        show_menu()
        choice = input("請輸入序號: ").strip()
        if choice == "0":
            print("再見！")
            break
        elif choice == "1":
            path = choose_file()
            if path:
                print(f"已選擇文件: {path}")
                run_batch_file(path)
            else:
                print("未選擇文件。")
        elif choice == "2":
            paste_codes()
        elif choice == "3":
            run_ranking()
        else:
            print("無效選項，請重新輸入。")
            continue
        input("\n按 Enter 返回主選單...")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已取消。")
