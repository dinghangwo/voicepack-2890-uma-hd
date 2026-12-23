import json
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
import urllib.parse
import urllib.request
import winsound
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SERVER_URL = "http://127.0.0.1:23456"
CONFIG_PATH = BASE_DIR / "models" / "voistock_2890" / "config.json"
SERVER_PY = BASE_DIR / "tts_server.py"
SETTINGS_FILE = BASE_DIR / "gui_settings.json"
TMP_WAV = BASE_DIR / "_preview_tmp.wav"

LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

ALIASES = {
    "东海帝王": "トウカイテイオー",
    "帝宝": "トウカイテイオー",
    "哈基米": "トウカイテイオー",
    "诗歌剧": "マチカネタンホイザ",
    "曼波": "マチカネタンホイザ",
    "黄金船": "ゴールドシップ",
    "特别周": "スぺシャルウィ―ク",
    "无声铃鹿": "サイレンススズカ",
    "目白麦昆": "メジロマックイ―ン",
    "米浴": "ライスシャワー",
    "小栗帽": "オグリキャップ",
    "赛马娘": "ウマ娘",
    "雷姆": "レム",
    "智乃": "チノ",
    "惠惠": "めぐみん",
    "阿尼亚": "アーニャ",
    "胡桃": "胡桃",
    "可莉": "クレー（",
    "钟离": "鍾離",
    "神里绫华": "神里綾華",
    "莫娜": "モナ",
    "甘雨": "甘雨",
    "刻晴": "刻晴",
    "申鹤": "申鶴",
    "川澄绫子": "川澄綾子",
    "水濑祈": "水瀬いのり",
    "花泽香菜": "花澤香菜",
    "钉宫理惠": "釘宮理恵",
    "高桥李依": "高橋李依",
    "御坂美琴": "御坂美琴",
    "千束": "錦木千束",
    "狂三": "時崎狂三",
    "加藤惠": "加藤恵",
    "千石抚子": "千石撫子",
    "南小鸟": "南ことり",
}

CURATED_IDS = [1073, 1087, 1057, 1058, 1096, 1099, 1886, 590, 748, 807, 1606, 1842, 1897, 1798, 602, 1311]

SAMPLE_PRESETS = {
    "ja": (
        "こんにちは、ハキミです！この声はどうですか？これからもよろしくお願いしますね！",
        "中文字幕：你好呀，我是哈基米！这个声音怎么样？今后也请多多关照哦！",
    ),
    "zh": (
        "你好呀，我是哈基米，用这个声音陪你聊天怎么样？",
        "提示：原神中配角色（如 1842 莫娜、1897 胡桃、1798 可莉、1892 神里绫华、1912 钟离）中文最自然",
    ),
    "en": (
        "Hello! I am Hakimi, your voice assistant. How do you like this voice?",
        "中文字幕：你好！我是哈基米，你的语音助手。你喜欢这个声音吗？",
    ),
}


def load_speakers() -> list[str]:
    if not CONFIG_PATH.exists():
        return []
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return [str(s) for s in data.get("speakers", [])]


def server_health() -> dict | None:
    try:
        with LOCAL_OPENER.open(f"{SERVER_URL}/health", timeout=1.0) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def translate_zh_to_ja(text: str, ds_key: str) -> str | None:
    if not ds_key or re.search(r"[\u3040-\u30ff]", text) or not re.search(r"[\u4e00-\u9fff]", text):
        return None
    payload = json.dumps(
        {
            "model": "deepseek-chat",
            "messages": [
                {
                    "role": "system",
                    "content": "你是动漫配音台词翻译。把中文自然翻译成地道、口语化、生动的日语配音台词，只输出纯日语本身，不要解释、括号或罗马音；“哈基米”音译为“ハキミ”。",
                },
                {"role": "user", "content": text},
            ],
            "temperature": 0.3,
            "max_tokens": 300,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {ds_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12) as r:
        data = json.loads(r.read().decode("utf-8"))
    out = (data["choices"][0]["message"]["content"] or "").strip()
    out = re.sub(r"[「」『』\"'“”]", "", out)
    return out if re.search(r"[\u3040-\u30ff]", out) else None


class VoicePackApp:
    def __init__(self) -> None:
        self.speakers = load_speakers()
        self.shown_items: list[tuple[int, str]] = []
        self.server_proc: subprocess.Popen | None = None
        self.settings = self._load_settings()

        self.root = tk.Tk()
        self.root.title("🎭 2890人动画角色语音包 + 赛马娘高清版 · 试听与合成工具")
        self.root.configure(bg="#181A20")
        self.root.geometry("680x660")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_ui()
        self._refresh_list()
        threading.Thread(target=self._ensure_server_bg, daemon=True).start()

    def _load_settings(self) -> dict:
        try:
            if SETTINGS_FILE.exists():
                return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {"deepseek_key": "", "ja_dub": False, "speed": 1.0}

    def _save_settings(self) -> None:
        try:
            SETTINGS_FILE.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _build_ui(self) -> None:
        body = tk.Frame(self.root, bg="#181A20", padx=14, pady=12)
        body.pack(fill="both", expand=True)

        top = tk.Frame(body, bg="#181A20")
        top.pack(fill="x", pady=(0, 8))
        tk.Label(
            top,
            text="🎭 2890 动画/游戏角色 + 61位赛马娘高清引擎",
            bg="#181A20",
            fg="#F8FAFC",
            font=("Microsoft YaHei UI", 11, "bold"),
        ).pack(side="left")
        self.srv_lbl = tk.Label(
            top,
            text="⏳ 正在启动语音引擎...",
            bg="#181A20",
            fg="#EBCB8B",
            font=("Microsoft YaHei UI", 8),
        )
        self.srv_lbl.pack(side="right")

        search_row = tk.Frame(body, bg="#181A20")
        search_row.pack(fill="x", pady=(0, 6))
        tk.Label(search_row, text="搜索角色:", bg="#181A20", fg="#9CA3AF", font=("Microsoft YaHei UI", 9)).pack(side="left")
        self.search_var = tk.StringVar()
        ent = tk.Entry(
            search_row,
            textvariable=self.search_var,
            bg="#232733",
            fg="#ECEFF4",
            insertbackground="#ECEFF4",
            relief="flat",
            font=("Microsoft YaHei UI", 9),
        )
        ent.pack(side="left", fill="x", expand=True, padx=(6, 6), ipady=4)
        self.count_lbl = tk.Label(search_row, text="", bg="#181A20", fg="#88C0D0", font=("Microsoft YaHei UI", 8), width=12, anchor="e")
        self.count_lbl.pack(side="right")
        self.search_var.trace_add("write", lambda *_: self._refresh_list())

        tk.Label(
            body,
            text="支持中文别名（东海帝王 / 曼波 / 黄金船 / 雷姆 / 惠惠 / 御坂美琴 / 胡桃 / 可莉 / 川澄绫子 / 花泽香菜）、日文原名或编号 0~2889",
            bg="#181A20",
            fg="#9CA3AF",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        lf = tk.Frame(body, bg="#232733")
        lf.pack(fill="both", expand=True, pady=(0, 8))
        sb = tk.Scrollbar(lf)
        sb.pack(side="right", fill="y")
        self.listbox = tk.Listbox(
            lf,
            yscrollcommand=sb.set,
            bg="#232733",
            fg="#E5E9F0",
            selectbackground="#4F46E5",
            selectforeground="#FFFFFF",
            bd=0,
            highlightthickness=0,
            font=("Microsoft YaHei UI", 9),
        )
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.config(command=self.listbox.yview)
        self.listbox.bind("<Double-Button-1>", lambda _e: self._on_play())

        lang_row = tk.Frame(body, bg="#181A20")
        lang_row.pack(fill="x", pady=(0, 5))
        tk.Label(lang_row, text="示例台词:", bg="#181A20", fg="#9CA3AF", font=("Microsoft YaHei UI", 8)).pack(side="left")
        self.lang_btns: dict[str, tk.Button] = {}
        for code, lbl in [("ja", "🇯🇵 日语 (原声最还原)"), ("zh", "🇨🇳 中文"), ("en", "🇺🇸 英语")]:
            b = tk.Button(
                lang_row,
                text=lbl,
                command=lambda c=code: self._set_preset(c),
                bg="#4F46E5" if code == "ja" else "#262B36",
                fg="#FFFFFF" if code == "ja" else "#9CA3AF",
                bd=0,
                font=("Microsoft YaHei UI", 8, "bold" if code == "ja" else "normal"),
                cursor="hand2",
                padx=8,
                pady=2,
            )
            b.pack(side="left", padx=(6, 0))
            self.lang_btns[code] = b

        tk.Label(lang_row, text="语速:", bg="#181A20", fg="#9CA3AF", font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(10, 2))
        self.speed_var = tk.DoubleVar(value=float(self.settings.get("speed", 1.0)))
        tk.Scale(
            lang_row,
            from_=0.75,
            to=1.35,
            resolution=0.05,
            orient="horizontal",
            variable=self.speed_var,
            bg="#181A20",
            fg="#D8DEE9",
            troughcolor="#262B36",
            highlightthickness=0,
            showvalue=True,
            length=110,
            font=("Microsoft YaHei UI", 7),
        ).pack(side="right")

        self.text_box = tk.Text(
            body,
            height=3,
            bg="#232733",
            fg="#F8FAFC",
            insertbackground="#F8FAFC",
            relief="flat",
            font=("Microsoft YaHei UI", 9),
            wrap="word",
            padx=8,
            pady=6,
        )
        self.text_box.pack(fill="x", pady=(0, 4))
        self.text_box.insert("1.0", SAMPLE_PRESETS["ja"][0])

        self.sub_lbl = tk.Label(body, text=SAMPLE_PRESETS["ja"][1], bg="#181A20", fg="#38BDF8", font=("Microsoft YaHei UI", 8), anchor="w")
        self.sub_lbl.pack(fill="x", pady=(0, 6))

        # Optional DeepSeek ZH->JA anime dubbing toggle
        dub_row = tk.Frame(body, bg="#181A20")
        dub_row.pack(fill="x", pady=(0, 8))
        self.dub_var = tk.BooleanVar(value=bool(self.settings.get("ja_dub", False)))
        tk.Checkbutton(
            dub_row,
            text="🎬 中文自动翻成动漫日语配音（可选，需填自己的 DeepSeek Key）",
            variable=self.dub_var,
            bg="#181A20",
            fg="#D8DEE9",
            selectcolor="#2E3440",
            activebackground="#181A20",
            activeforeground="#FFFFFF",
            font=("Microsoft YaHei UI", 8),
            cursor="hand2",
        ).pack(side="left")
        self.key_var = tk.StringVar(value=str(self.settings.get("deepseek_key", "")))
        tk.Entry(
            dub_row,
            textvariable=self.key_var,
            show="*",
            width=20,
            bg="#232733",
            fg="#ECEFF4",
            insertbackground="#ECEFF4",
            relief="flat",
            font=("Microsoft YaHei UI", 8),
        ).pack(side="right", ipady=2)
        tk.Label(dub_row, text="Key:", bg="#181A20", fg="#9CA3AF", font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(6, 4))

        btn_row = tk.Frame(body, bg="#181A20")
        btn_row.pack(fill="x", pady=(0, 6))
        tk.Button(
            btn_row,
            text="🔊 合成并试听",
            command=self._on_play,
            bg="#0284C7",
            fg="#FFFFFF",
            activebackground="#0369A1",
            bd=0,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
            padx=14,
            pady=6,
        ).pack(side="left")
        tk.Button(
            btn_row,
            text="💾 导出 WAV 音频",
            command=self._on_export,
            bg="#10B981",
            fg="#FFFFFF",
            activebackground="#059669",
            bd=0,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
            padx=14,
            pady=6,
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            btn_row,
            text="⏹ 停止播放",
            command=lambda: winsound.PlaySound(None, winsound.SND_PURGE),
            bg="#374151",
            fg="#E5E9F0",
            activebackground="#4B5563",
            bd=0,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
            padx=10,
            pady=6,
        ).pack(side="right")

        self.status_lbl = tk.Label(body, text="提示：选中角色双击或点「🔊 合成并试听」即可播放，本地 API 端口 http://127.0.0.1:23456", bg="#181A20", fg="#A3BE8C", font=("Microsoft YaHei UI", 8), anchor="w")
        self.status_lbl.pack(fill="x")

    def _set_preset(self, code: str) -> None:
        txt, sub = SAMPLE_PRESETS[code]
        self.text_box.delete("1.0", tk.END)
        self.text_box.insert("1.0", txt)
        self.sub_lbl.configure(text=sub)
        for k, b in self.lang_btns.items():
            b.configure(bg="#4F46E5" if k == code else "#262B36", fg="#FFFFFF" if k == code else "#9CA3AF")

    def _refresh_list(self) -> None:
        q = self.search_var.get().strip()
        if not q:
            items = [(i, self.speakers[i]) for i in CURATED_IDS if 0 <= i < len(self.speakers)]
        elif q.isdigit():
            sid = int(q)
            items = [(sid, self.speakers[sid])] if 0 <= sid < len(self.speakers) else []
        else:
            ql = q.lower()
            terms = [ql]
            if q in ALIASES:
                terms.append(ALIASES[q].lower())
            elif ql in ALIASES:
                terms.append(ALIASES[ql].lower())
            for k, v in ALIASES.items():
                if len(k) >= 2 and k in ql and v.lower() not in terms:
                    terms.append(v.lower())
            items = [(i, s) for i, s in enumerate(self.speakers) if any(t in s.lower() for t in terms)][:250]
        self.shown_items = items
        self.listbox.delete(0, tk.END)
        for sid, name in items:
            hd_tag = " [HD高清]" if 1040 <= sid <= 1100 else ""
            self.listbox.insert(tk.END, f"[{sid:04d}]{hd_tag}  {name}")
        if items:
            self.listbox.selection_set(0)
        self.count_lbl.configure(text=f"共 {len(items)} 项" if q else f"精选 {len(items)} 项")

    def _ensure_server_bg(self) -> None:
        info = server_health()
        if info and info.get("ready"):
            dev = info.get("device", "cpu").upper()
            self.root.after(0, lambda: self.srv_lbl.configure(text=f"✅ 引擎就绪 ({dev})", fg="#4ADE80"))
            return
        py = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
        if not py.exists():
            py = Path(sys.executable)
        try:
            self.server_proc = subprocess.Popen(
                [str(py), str(SERVER_PY)],
                cwd=str(BASE_DIR),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000,
            )
        except Exception as e:
            self.root.after(0, lambda err=e: self.srv_lbl.configure(text=f"❌ 启动失败: {err}", fg="#BF616A"))
            return
        for _ in range(90):
            info = server_health()
            if info and info.get("ready"):
                dev = info.get("device", "cpu").upper()
                self.root.after(0, lambda d=dev: self.srv_lbl.configure(text=f"✅ 引擎就绪 ({d})", fg="#4ADE80"))
                return
            time.sleep(0.5)
        self.root.after(0, lambda: self.srv_lbl.configure(text="❌ 引擎加载超时，请看 tts_server.log", fg="#BF616A"))

    def _get_selected(self) -> tuple[int, str] | None:
        sel = self.listbox.curselection()
        if not sel:
            return None
        return self.shown_items[sel[0]]

    def _synth_wav_bytes(self, sid: int, text: str) -> tuple[bytes, str, str]:
        self.settings["deepseek_key"] = self.key_var.get().strip()
        self.settings["ja_dub"] = bool(self.dub_var.get())
        self.settings["speed"] = float(self.speed_var.get())
        self._save_settings()

        used_text = text
        lang = "auto"
        if self.dub_var.get() and self.settings["deepseek_key"]:
            ja = translate_zh_to_ja(text, self.settings["deepseek_key"])
            if ja:
                used_text = ja
                lang = "ja"

        payload = json.dumps(
            {
                "text": used_text,
                "speaker_id": sid,
                "speed": float(self.speed_var.get()),
                "sample_rate": 24000,
                "format": "wav",
                "lang": lang,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{SERVER_URL}/tts",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with LOCAL_OPENER.open(req, timeout=30) as r:
            wav_b = r.read()
            ms = r.headers.get("X-Elapsed-Ms", "?")
        return wav_b, used_text, ms

    def _on_play(self) -> None:
        item = self._get_selected()
        if not item:
            return
        sid, name = item
        txt = self.text_box.get("1.0", tk.END).strip()
        if not txt:
            return
        self.status_lbl.configure(text=f"⚡ 正在合成 [{sid}] {name[:28]}...", fg="#EBCB8B")

        def _work():
            try:
                wav_b, used_t, ms = self._synth_wav_bytes(sid, txt)
                TMP_WAV.write_bytes(wav_b)
                winsound.PlaySound(None, winsound.SND_PURGE)
                winsound.PlaySound(str(TMP_WAV), winsound.SND_FILENAME | winsound.SND_ASYNC)
                self.root.after(0, lambda: self.status_lbl.configure(text=f"🔊 正在播放 [{sid}] ({ms}ms): {used_t[:36]}", fg="#4ADE80"))
            except Exception as e:
                self.root.after(0, lambda err=e: self.status_lbl.configure(text=f"❌ 合成失败（请确认引擎已就绪）: {err}", fg="#BF616A"))

        threading.Thread(target=_work, daemon=True).start()

    def _on_export(self) -> None:
        item = self._get_selected()
        if not item:
            return
        sid, name = item
        txt = self.text_box.get("1.0", tk.END).strip()
        if not txt:
            return
        safe_name = re.sub(r'[\\/:*?"<>|]', "_", name.split("（")[0])[:20]
        dst = filedialog.asksaveasfilename(
            title="导出 WAV 音频",
            defaultextension=".wav",
            initialfile=f"{safe_name}_{sid}.wav",
            filetypes=[("WAV 音频", "*.wav")],
        )
        if not dst:
            return
        self.status_lbl.configure(text=f"💾 正在导出 [{sid}]...", fg="#EBCB8B")

        def _work():
            try:
                wav_b, _, ms = self._synth_wav_bytes(sid, txt)
                Path(dst).write_bytes(wav_b)
                self.root.after(0, lambda: self.status_lbl.configure(text=f"✅ 已导出到 {dst} ({ms}ms)", fg="#4ADE80"))
            except Exception as e:
                self.root.after(0, lambda err=e: messagebox.showerror("导出失败", str(err)))

        threading.Thread(target=_work, daemon=True).start()

    def _on_close(self) -> None:
        try:
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass
        if self.server_proc is not None and self.server_proc.poll() is None:
            try:
                self.server_proc.terminate()
            except Exception:
                pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    VoicePackApp().run()
