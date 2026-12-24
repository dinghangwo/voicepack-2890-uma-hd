"""
国内高速免梯子下载 44.1 kHz 超清中文底座 (Erlangshen-MegatronBert-1.3B-Chinese, ModelScope 直连 CDN)。
支持断点续传与已存在文件自动跳过。
"""

import sys
import time
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
BERT_DIR = BASE_DIR / "models" / "bv2_mihoyo_zh" / "bert"
BASE_URL = "https://modelscope.cn/models/CyberWon/bv2-genshin/resolve/master/bert/Erlangshen-MegatronBert-1.3B-Chinese"

FILES = [
    ("config.json", BERT_DIR / "config.json"),
    ("vocab.txt", BERT_DIR / "vocab.txt"),
    ("pytorch_model.bin", BERT_DIR / "pytorch_model.bin"),
]


def download_with_resume(url: str, dest: Path) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Check remote size first
    head_req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}, method="HEAD")
    total = 0
    try:
        with urllib.request.urlopen(head_req, timeout=20) as r:
            total = int(r.headers.get("Content-Length") or 0)
    except Exception:
        pass

    if dest.exists() and total > 0 and dest.stat().st_size == total:
        print(f"[已就绪] {dest.name} ({total / 1048576:.1f} MB)")
        return True

    part = dest.with_suffix(dest.suffix + ".part")
    existing = part.stat().st_size if part.exists() else 0
    if total > 0 and existing >= total:
        part.replace(dest)
        print(f"[已就绪] {dest.name} ({total / 1048576:.1f} MB)")
        return True

    headers = {"User-Agent": "Mozilla/5.0"}
    if existing > 0:
        headers["Range"] = f"bytes={existing}-"
        print(f"[续传] {dest.name} 从 {existing / 1048576:.1f} MB 继续下载...")
    else:
        print(f"[下载] {dest.name} (ModelScope 国内高速直连)...")

    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        code = getattr(resp, "status", 200)
        rem = int(resp.headers.get("Content-Length") or 0)
        if code == 206:
            mode = "ab"
            done = existing
            full_total = existing + rem if rem else total
        else:
            mode = "wb"
            done = 0
            full_total = rem or total

        t0 = time.time()
        last_print = 0.0
        bytes_this_run = 0
        with open(part, mode) as f:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                bytes_this_run += len(chunk)
                now = time.time()
                if full_total > 5 * 1048576 and (now - last_print >= 1.5 or done >= full_total):
                    pct = (done / full_total * 100.0) if full_total else 0.0
                    spd = (bytes_this_run / 1048576.0) / max(0.05, now - t0)
                    print(f"\r  进度: {done / 1048576:6.1f} / {full_total / 1048576:6.1f} MB ({pct:5.1f}%) | {spd:5.1f} MB/s   ", end="", flush=True)
                    last_print = now
        if full_total > 5 * 1048576:
            print()

    part.replace(dest)
    print(f"[完成] {dest.name} ({dest.stat().st_size / 1048576:.1f} MB)")
    return True


def main() -> int:
    print("============================================================")
    print("  44.1 kHz 超清中文底座自动下载 (ModelScope 国内高速免梯子)")
    print("============================================================")
    for remote_name, dest in FILES:
        url = f"{BASE_URL}/{remote_name}"
        ok = False
        for attempt in range(3):
            try:
                ok = download_with_resume(url, dest)
                if ok:
                    break
            except Exception as e:
                print(f"\n[重试 {attempt + 1}/3] {remote_name} 下载中断: {e}")
                time.sleep(2.0)
        if not ok:
            print(f"[失败] 无法完成 {remote_name} 下载，可稍后双击「一键补齐44K中文底座(国内免梯子).bat」继续续传。")
            return 1
    print("\n✅ 44.1 kHz 超清中文底座全部就绪！重启语音包即可体验 292 位超清中文角色！")
    return 0


if __name__ == "__main__":
    sys.exit(main())
