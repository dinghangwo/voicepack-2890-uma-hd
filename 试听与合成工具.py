import json
import math
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import urllib.request
import winsound
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageTk
    HAS_PIL = True
except Exception:
    HAS_PIL = False

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
THEMES_DIR = ASSETS_DIR / "themes"
SERVER_URL = "http://127.0.0.1:23456"
CONFIG_PATH = BASE_DIR / "models" / "voistock_2890" / "config.json"
BV2_ZH_CONFIG_PATH = BASE_DIR / "models" / "bv2_mihoyo_zh" / "config.json"
BV2_SID_OFFSET = 10000
SERVER_PY = BASE_DIR / "tts_server.py"
SETTINGS_FILE = BASE_DIR / "gui_settings.json"
TMP_WAV = BASE_DIR / "_preview_tmp.wav"

LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

THEMES = {
    "starlight": {
        "label": "星夜茶会",
        "file": "starlight.jpg",
        "banner_crop": (0.21, 0.67),
        "bg": "#111428",
        "card": "#191E3A",
        "surface": "#21274A",
        "border": "#3B4274",
        "accent": "#7C3AED",
        "accent_hover": "#8B5CF6",
        "accent_soft": "#A78BFA",
        "cyan": "#38BDF8",
        "gold": "#FDE68A",
    },
    "dinner": {
        "label": "暖光晚宴",
        "file": "dinner.jpg",
        "banner_crop": (0.03, 0.52),
        "bg": "#171123",
        "card": "#231A35",
        "surface": "#2D2245",
        "border": "#523E70",
        "accent": "#9333EA",
        "accent_hover": "#A855F7",
        "accent_soft": "#D8B4FE",
        "cyan": "#38BDF8",
        "gold": "#FCD34D",
    },
    "rooftop": {
        "label": "晴空派对",
        "file": "rooftop.jpg",
        "banner_crop": (0.02, 0.54),
        "bg": "#10172A",
        "card": "#18233F",
        "surface": "#202E52",
        "border": "#3B5282",
        "accent": "#4F46E5",
        "accent_hover": "#6366F1",
        "accent_soft": "#93C5FD",
        "cyan": "#38BDF8",
        "gold": "#FDE68A",
    },
}
THEME_ORDER = ["starlight", "dinner", "rooftop"]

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

CURATED_IDS = [10013, 10230, 10001, 10035, 10023, 10000, 10209, 10252, 10232, 10007, 1073, 1087, 1057, 1058, 1096, 1099, 1886, 590, 748, 807, 1606, 602, 1311]
BV2_CURATED_IDS = [
    10013, 10230, 10001, 10035, 10023, 10000, 10057, 10026, 10209, 10252,
    10232, 10046, 10031, 10011, 10012, 10021, 10223, 10239, 10228, 10042,
    10045, 10007, 10009, 10003, 10030, 10056, 10032, 10101, 10217, 10212,
    10233, 10257, 10243, 10242, 10224, 10253, 10222,
]

SAMPLE_PRESETS = {
    "ja": (
        "こんにちは、ハキミです！この声はどうですか？これからもよろしくお願いしますね！",
        "中文字幕：你好呀，我是哈基米！这个声音怎么样？今后也请多多关照哦！",
    ),
    "zh": (
        "你好呀！我是哈基米，换上44K超清中文声源之后，声音是不是超级清晰好听呀？",
        "提示：带 [44K超清中文] 的 292 位原神/星铁角色均为 44.1kHz 录音棚级超清中配！",
    ),
    "en": (
        "Hello! I am Hakimi, your voice assistant. How do you like this voice?",
        "中文字幕：你好！我是哈基米，你的语音助手。你喜欢这个声音吗？",
    ),
    "ko": (
        "안녕하세요, 하키미입니다! 이 목소리 어때요? 앞으로도 잘 부탁해요!",
        "中文字幕：你好呀，我是哈基米！这个声音怎么样？今后也请多多关照哦！",
    ),
}

OUTPUT_LANG_CHOICES = [
    ("自动 · 原文", "auto"),
    ("日配 · 中字 (JA)", "ja"),
    ("中文 · 直读 (ZH)", "zh"),
    ("英配 · 中字 (EN)", "en"),
    ("韩配 · 中字 (KO)", "ko"),
]

TRANSLATE_PROMPTS = {
    "ja": "你是动漫配音台词翻译。把中文自然翻译成地道、口语化、生动的日语配音台词，只输出纯日语本身，不要解释、括号或罗马音；“哈基米”音译为“ハキミ”。",
    "en": "You are an anime voice-acting dubbing translator. Translate the Chinese line into natural, lively spoken English. Output ONLY the English line itself with no explanations or notes. Render '哈基米' as 'Hakimi'.",
    "ko": "你是动漫配音台词翻译。把中文自然翻译成地道、口语化、生动的韩语谚文配音台词，只输出纯韩语本身，不要夹杂中文汉字、解释或罗马音；“哈基米”音译为“하키미”。",
}


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def render_banner_image(w: int, h: int, theme_key: str) -> "ImageTk.PhotoImage | None":
    if not HAS_PIL:
        return None
    cfg = THEMES.get(theme_key, THEMES["starlight"])
    img_path = THEMES_DIR / cfg["file"]
    bg_rgb = hex_to_rgb(cfg["bg"])
    if not img_path.exists():
        return None

    raw = Image.open(img_path).convert("RGBA")
    yt, yb = cfg["banner_crop"]
    band = raw.crop((0, int(raw.height * yt), raw.width, int(raw.height * yb)))
    scale = max(w / band.width, h / band.height)
    nw, nh = int(band.width * scale), int(band.height * scale)
    resized = band.resize((nw, nh), Image.LANCZOS)
    ox = (nw - w) // 2
    oy = max(0, (nh - h) // 2)
    hero = resized.crop((ox, oy, ox + w, oy + h))
    hero = ImageEnhance.Contrast(hero).enhance(1.06)
    hero = ImageEnhance.Color(hero).enhance(1.08)

    # Top scrim for header legibility + bottom smooth cosine melt into bg
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for y in range(44):
        a = int(175 * ((1.0 - y / 44.0) ** 1.3))
        od.line((0, y, w, y), fill=(bg_rgb[0], bg_rgb[1], bg_rgb[2], a))
    fade_start = int(h * 0.56)
    span = max(1, h - fade_start)
    for y in range(fade_start, h):
        t = (y - fade_start) / span
        a = int(255 * 0.5 * (1.0 - math.cos(math.pi * t)))
        od.line((0, y, w, y), fill=(bg_rgb[0], bg_rgb[1], bg_rgb[2], a))

    composed = Image.alpha_composite(hero, overlay)

    # Frosted pill behind top-left title
    pill = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle((14, 10, 358, 40), radius=14, fill=(14, 18, 38, 192), outline=(196, 181, 253, 130), width=1)
    composed = Image.alpha_composite(composed, pill)

    # Circular mini avatar badge on the top-left pill
    av_path = ASSETS_DIR / "avatar_hakimi.png"
    if av_path.exists():
        av = Image.open(av_path).convert("RGBA").resize((24, 24), Image.LANCZOS)
        cm = Image.new("L", (24, 24), 0)
        ImageDraw.Draw(cm).ellipse((0, 0, 23, 23), fill=255)
        composed.paste(av, (20, 13), cm)

    return ImageTk.PhotoImage(composed.convert("RGB"))


def load_speakers() -> list[str]:
    if not CONFIG_PATH.exists():
        return []
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return [str(s) for s in data.get("speakers", [])]


def load_bv2_zh_speakers() -> dict[int, str]:
    if not BV2_ZH_CONFIG_PATH.exists():
        return {}
    try:
        data = json.loads(BV2_ZH_CONFIG_PATH.read_text(encoding="utf-8"))
        spk2id = data.get("data", {}).get("spk2id", {})
        return {BV2_SID_OFFSET + int(lid): str(name).replace("_ZH", "") for name, lid in spk2id.items()}
    except Exception:
        return {}


def server_health() -> dict | None:
    try:
        with LOCAL_OPENER.open(f"{SERVER_URL}/health", timeout=1.0) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def translate_zh_to_lang(text: str, target_lang: str, ds_key: str) -> str | None:
    lang = (target_lang or "").strip().lower()
    if not ds_key or lang not in TRANSLATE_PROMPTS:
        return None
    if lang == "ja" and re.search(r"[\u3040-\u30ff]", text):
        return None
    if lang == "ko" and re.search(r"[\uac00-\ud7af]", text) and not re.search(r"[\u4e00-\u9fff]", text):
        return None
    if lang == "en" and not re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
        return None
    if not re.search(r"[\u4e00-\u9fff]", text):
        return None

    payload = json.dumps(
        {
            "model": "deepseek-chat",
            "messages": [
                {"role": "system", "content": TRANSLATE_PROMPTS[lang]},
                {"role": "user", "content": text},
            ],
            "temperature": 0.3,
            "max_tokens": 320,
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
    out = re.sub(r"[「」『』\"“”]", "", out)
    return out or None


class VoicePackApp:
    def __init__(self) -> None:
        self.speakers = load_speakers()
        self.bv2_speakers = load_bv2_zh_speakers()
        self.shown_items: list[tuple[int, str]] = []
        self.server_proc: subprocess.Popen | None = None
        self.settings = self._load_settings()
        self.theme_key = str(self.settings.get("ui_theme", "starlight") or "starlight")
        if self.theme_key not in THEMES:
            self.theme_key = "starlight"
        self.active_filter = "bv2_zh" if self.bv2_speakers else "curated"
        self._banner_photo = None
        self._themed_widgets: list[tuple[tk.Widget, str]] = []

        self.root = tk.Tk()
        self.root.title("✦ 3182人动漫语音包 · 44K超清中文 + 赛马娘高清 · 星夜四语种工作台")
        self.W = 740
        self.H = 748
        self.root.geometry(f"{self.W}x{self.H}")
        self.root.minsize(700, 700)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._style = ttk.Style(self.root)
        try:
            self._style.theme_use("clam")
        except Exception:
            pass

        self._build_ui()
        self._apply_theme(self.theme_key)
        self._refresh_list()
        threading.Thread(target=self._ensure_server_bg, daemon=True).start()

    def _load_settings(self) -> dict:
        try:
            if SETTINGS_FILE.exists():
                return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {"deepseek_key": "", "auto_translate": False, "output_lang": "auto", "speed": 1.0, "ui_theme": "starlight"}

    def _save_settings(self) -> None:
        try:
            SETTINGS_FILE.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _reg(self, w: tk.Widget, role: str) -> tk.Widget:
        self._themed_widgets.append((w, role))
        return w

    def _build_ui(self) -> None:
        # ---------- Top Starlight Anime Hero Banner ----------
        self.banner_h = 148
        self.hero_canvas = tk.Canvas(self.root, height=self.banner_h, highlightthickness=0, bd=0)
        self.hero_canvas.pack(fill="x")
        self._hero_img_item = self.hero_canvas.create_image(0, 0, anchor="nw")
        self._hero_title_item = self.hero_canvas.create_text(
            52,
            25,
            text="✦ 44K超清中文 + 2890动漫角色 · 星夜四语版",
            fill="#F8FAFC",
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        )

        # Floating status pill + skin switcher right on top-right of banner
        self.srv_lbl = tk.Label(
            self.hero_canvas,
            text="⏳ 启动引擎中...",
            bg="#14182E",
            fg="#FDE68A",
            font=("Microsoft YaHei UI", 8, "bold"),
            padx=10,
            pady=4,
            highlightthickness=1,
            highlightbackground="#4F5696",
        )
        self.srv_win = self.hero_canvas.create_window(580, 25, window=self.srv_lbl, anchor="e")

        self.skin_btn = tk.Button(
            self.hero_canvas,
            text=f"✦ {THEMES[self.theme_key]['label']}",
            command=self._cycle_theme,
            bg="#1E2246",
            fg="#FDE68A",
            activebackground="#4C1D95",
            activeforeground="#FFFFFF",
            bd=0,
            highlightthickness=1,
            highlightbackground="#FDE68A",
            font=("Microsoft YaHei UI", 8, "bold"),
            cursor="hand2",
            padx=10,
            pady=3,
        )
        self.skin_win = self.hero_canvas.create_window(726, 25, window=self.skin_btn, anchor="e")
        self.hero_canvas.bind("<Configure>", self._on_hero_resize)

        # ---------- Main Starlight Body ----------
        self.body = self._reg(tk.Frame(self.root, padx=16, pady=10), "bg")
        self.body.pack(fill="both", expand=True)

        # Card 1: Search + Quick Category Chips + Speaker List
        self.card1 = self._reg(tk.Frame(self.body, padx=12, pady=10, highlightthickness=1), "card")
        self.card1.pack(fill="both", expand=True, pady=(0, 10))

        search_row = self._reg(tk.Frame(self.card1), "card")
        search_row.pack(fill="x", pady=(0, 6))
        self._reg(tk.Label(search_row, text="🔍 角色搜索", font=("Microsoft YaHei UI", 9, "bold")), "card_accent").pack(side="left")

        self.search_var = tk.StringVar()
        self.search_ent = self._reg(
            tk.Entry(
                search_row,
                textvariable=self.search_var,
                relief="flat",
                highlightthickness=1,
                font=("Microsoft YaHei UI", 9),
            ),
            "input",
        )
        self.search_ent.pack(side="left", fill="x", expand=True, padx=(8, 8), ipady=5)
        self.count_lbl = self._reg(tk.Label(search_row, text="", font=("Microsoft YaHei UI", 8, "bold"), width=11, anchor="e"), "card_cyan")
        self.count_lbl.pack(side="right")
        self.search_var.trace_add("write", lambda *_: self._refresh_list())

        # Quick filter chips row
        chip_row = self._reg(tk.Frame(self.card1), "card")
        chip_row.pack(fill="x", pady=(0, 6))
        self.filter_btns: dict[str, tk.Button] = {}
        for fkey, flbl in [
            ("bv2_zh", f"✨ 44K超清中文 ({len(self.bv2_speakers)})"),
            ("curated", "⭐ 热门精选"),
            ("uma", "🐎 赛马娘 HD (61)"),
            ("all", "📚 全部 2890"),
        ]:
            b = tk.Button(
                chip_row,
                text=flbl,
                command=lambda fk=fkey: self._set_filter(fk),
                bd=0,
                font=("Microsoft YaHei UI", 8, "bold"),
                cursor="hand2",
                padx=9,
                pady=3,
            )
            b.pack(side="left", padx=(0, 6))
            self.filter_btns[fkey] = b
        self._reg(
            tk.Label(chip_row, text="双击角色直接试听", font=("Microsoft YaHei UI", 8)),
            "card_muted",
        ).pack(side="right")

        lf = self._reg(tk.Frame(self.card1, highlightthickness=1), "surface_box")
        lf.pack(fill="both", expand=True)
        sb = tk.Scrollbar(lf)
        sb.pack(side="right", fill="y")
        self.listbox = self._reg(
            tk.Listbox(
                lf,
                yscrollcommand=sb.set,
                selectforeground="#FFFFFF",
                bd=0,
                highlightthickness=0,
                font=("Microsoft YaHei UI", 9),
            ),
            "listbox",
        )
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.config(command=self.listbox.yview)
        self.listbox.bind("<Double-Button-1>", lambda _e: self._on_play())

        # Card 2: Language Switcher + Text + Actions
        self.card2 = self._reg(tk.Frame(self.body, padx=12, pady=10, highlightthickness=1), "card")
        self.card2.pack(fill="x", pady=(0, 8))

        lang_row = self._reg(tk.Frame(self.card2), "card")
        lang_row.pack(fill="x", pady=(0, 7))
        self._reg(tk.Label(lang_row, text="示例台词:", font=("Microsoft YaHei UI", 8, "bold")), "card_accent").pack(side="left")
        self.lang_btns: dict[str, tk.Button] = {}
        self._active_preset = "zh" if self.bv2_speakers else "ja"
        for code, lbl in [("zh", "中文 (ZH)"), ("ja", "日配 (JA)"), ("en", "英配 (EN)"), ("ko", "韩配 (KO)")]:
            b = tk.Button(
                lang_row,
                text=lbl,
                command=lambda c=code: self._set_preset(c),
                bd=0,
                font=("Microsoft YaHei UI", 8, "bold"),
                cursor="hand2",
                padx=9,
                pady=3,
            )
            b.pack(side="left", padx=(6, 0))
            self.lang_btns[code] = b

        self.speed_var = tk.DoubleVar(value=float(self.settings.get("speed", 1.0)))
        self.speed_scale = self._reg(
            tk.Scale(
                lang_row,
                from_=0.75,
                to=1.35,
                resolution=0.05,
                orient="horizontal",
                variable=self.speed_var,
                highlightthickness=0,
                showvalue=True,
                length=116,
                font=("Microsoft YaHei UI", 7),
            ),
            "scale",
        )
        self.speed_scale.pack(side="right")
        self._reg(tk.Label(lang_row, text="语速:", font=("Microsoft YaHei UI", 8, "bold")), "card_muted").pack(side="right", padx=(10, 4))

        out_lang_row = self._reg(tk.Frame(self.card2), "card")
        out_lang_row.pack(fill="x", pady=(0, 6))
        self._reg(tk.Label(out_lang_row, text="🌐 输出语种:", font=("Microsoft YaHei UI", 8, "bold")), "card_cyan").pack(side="left")
        saved_lang = str(self.settings.get("output_lang", "auto"))
        init_lang_lbl = next((l for l, c in OUTPUT_LANG_CHOICES if c == saved_lang), OUTPUT_LANG_CHOICES[0][0])
        self.out_lang_var = tk.StringVar(value=init_lang_lbl)
        self.out_lang_cb = ttk.Combobox(
            out_lang_row,
            textvariable=self.out_lang_var,
            values=[l for l, _ in OUTPUT_LANG_CHOICES],
            state="readonly",
            style="Star.TCombobox",
            width=15,
            font=("Microsoft YaHei UI", 8, "bold"),
        )
        self.out_lang_cb.pack(side="left", padx=(6, 12))

        self.auto_tr_var = tk.BooleanVar(value=bool(self.settings.get("auto_translate", self.settings.get("ja_dub", False))))
        self.auto_tr_cb = self._reg(
            tk.Checkbutton(
                out_lang_row,
                text="🎬 中文自动翻成所选外语配音 (可选填 DeepSeek Key)",
                variable=self.auto_tr_var,
                font=("Microsoft YaHei UI", 8),
                cursor="hand2",
            ),
            "check",
        )
        self.auto_tr_cb.pack(side="left")

        key_row = self._reg(tk.Frame(self.card2), "card")
        key_row.pack(fill="x", pady=(0, 7))
        self._reg(tk.Label(key_row, text="DeepSeek Key (可选):", font=("Microsoft YaHei UI", 8)), "card_muted").pack(side="left")
        self.key_var = tk.StringVar(value=str(self.settings.get("deepseek_key", "")))
        self.key_ent = self._reg(
            tk.Entry(
                key_row,
                textvariable=self.key_var,
                show="*",
                relief="flat",
                highlightthickness=1,
                font=("Microsoft YaHei UI", 8),
            ),
            "input",
        )
        self.key_ent.pack(side="left", fill="x", expand=True, padx=(8, 0), ipady=3)

        self.text_box = self._reg(
            tk.Text(
                self.card2,
                height=3,
                relief="flat",
                highlightthickness=1,
                font=("Microsoft YaHei UI", 9),
                wrap="word",
                padx=10,
                pady=7,
            ),
            "text",
        )
        self.text_box.pack(fill="x", pady=(0, 5))
        self.text_box.insert("1.0", SAMPLE_PRESETS[self._active_preset][0])

        self.sub_lbl = self._reg(tk.Label(self.card2, text=SAMPLE_PRESETS[self._active_preset][1], font=("Microsoft YaHei UI", 8), anchor="w"), "card_cyan")
        self.sub_lbl.pack(fill="x", pady=(0, 8))

        btn_row = self._reg(tk.Frame(self.card2), "card")
        btn_row.pack(fill="x")
        self.play_btn = tk.Button(
            btn_row,
            text="🔊 合成并试听",
            command=self._on_play,
            bg="#7C3AED",
            fg="#FFFFFF",
            activebackground="#6D28D9",
            activeforeground="#FFFFFF",
            bd=0,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
            padx=18,
            pady=7,
        )
        self.play_btn.pack(side="left")
        self.export_btn = tk.Button(
            btn_row,
            text="💾 导出 WAV 音频",
            command=self._on_export,
            bg="#059669",
            fg="#FFFFFF",
            activebackground="#047857",
            activeforeground="#FFFFFF",
            bd=0,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
            padx=16,
            pady=7,
        )
        self.export_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = self._reg(
            tk.Button(
                btn_row,
                text="⏹ 停止播放",
                command=lambda: winsound.PlaySound(None, winsound.SND_PURGE),
                bd=0,
                font=("Microsoft YaHei UI", 9),
                cursor="hand2",
                padx=12,
                pady=7,
            ),
            "surface_btn",
        )
        self.stop_btn.pack(side="right")

        self.status_lbl = self._reg(
            tk.Label(
                self.body,
                text="✨ 选中任意角色并切语种（日/中/英/韩），双击角色试听 · 本地 API: http://127.0.0.1:23456",
                font=("Microsoft YaHei UI", 8),
                anchor="w",
            ),
            "status",
        )
        self.status_lbl.pack(fill="x")

    def _on_hero_resize(self, event=None) -> None:
        w = max(680, self.hero_canvas.winfo_width())
        self.hero_canvas.coords(self.skin_win, w - 14, 25)
        self.hero_canvas.coords(self.srv_win, w - 122, 25)
        photo = render_banner_image(w, self.banner_h, self.theme_key)
        if photo is not None:
            self._banner_photo = photo
            self.hero_canvas.itemconfig(self._hero_img_item, image=self._banner_photo)

    def _cycle_theme(self) -> None:
        idx = THEME_ORDER.index(self.theme_key) if self.theme_key in THEME_ORDER else 0
        self.theme_key = THEME_ORDER[(idx + 1) % len(THEME_ORDER)]
        self.settings["ui_theme"] = self.theme_key
        self._save_settings()
        self._apply_theme(self.theme_key)

    def _apply_theme(self, key: str) -> None:
        cfg = THEMES.get(key, THEMES["starlight"])
        self.root.configure(bg=cfg["bg"])
        self.hero_canvas.configure(bg=cfg["bg"])
        self.skin_btn.configure(text=f"✦ {cfg['label']}", bg=cfg["surface"], fg=cfg["gold"], highlightbackground=cfg["gold"])
        self.srv_lbl.configure(bg=cfg["card"], highlightbackground=cfg["border"])
        self.play_btn.configure(bg=cfg["accent"], activebackground=cfg["accent_hover"])

        self._style.configure(
            "Star.TCombobox",
            fieldbackground=cfg["surface"],
            background=cfg["card"],
            foreground="#F8FAFC",
            arrowcolor=cfg["accent_soft"],
            bordercolor=cfg["border"],
            lightcolor=cfg["border"],
            darkcolor=cfg["surface"],
            selectbackground=cfg["accent"],
            selectforeground="#FFFFFF",
        )
        self._style.map(
            "Star.TCombobox",
            fieldbackground=[("readonly", cfg["surface"])],
            foreground=[("readonly", "#F8FAFC")],
            background=[("active", cfg["surface"])],
        )
        self.root.option_add("*TCombobox*Listbox.background", cfg["surface"])
        self.root.option_add("*TCombobox*Listbox.foreground", "#F8FAFC")
        self.root.option_add("*TCombobox*Listbox.selectBackground", cfg["accent"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")

        for w, role in self._themed_widgets:
            if role == "bg":
                w.configure(bg=cfg["bg"])
            elif role == "card":
                w.configure(bg=cfg["card"])
                try:
                    w.configure(highlightbackground=cfg["border"])
                except Exception:
                    pass
            elif role == "card_accent":
                w.configure(bg=cfg["card"], fg=cfg["accent_soft"])
            elif role == "card_cyan":
                w.configure(bg=cfg["card"], fg=cfg["cyan"])
            elif role == "card_muted":
                w.configure(bg=cfg["card"], fg="#94A3B8")
            elif role == "input":
                w.configure(
                    bg=cfg["surface"],
                    fg="#F8FAFC",
                    insertbackground=cfg["accent_soft"],
                    highlightbackground=cfg["border"],
                    highlightcolor=cfg["accent_soft"],
                )
            elif role == "text":
                w.configure(
                    bg=cfg["surface"],
                    fg="#F8FAFC",
                    insertbackground=cfg["accent_soft"],
                    highlightbackground=cfg["border"],
                    highlightcolor=cfg["accent_soft"],
                )
            elif role == "surface_box":
                w.configure(bg=cfg["surface"], highlightbackground=cfg["border"])
            elif role == "listbox":
                w.configure(bg=cfg["surface"], fg="#E2E8F0", selectbackground=cfg["accent"])
            elif role == "scale":
                w.configure(bg=cfg["card"], fg="#E2E8F0", troughcolor=cfg["surface"], activebackground=cfg["accent"])
            elif role == "check":
                w.configure(
                    bg=cfg["card"],
                    fg="#E2E8F0",
                    selectcolor=cfg["surface"],
                    activebackground=cfg["card"],
                    activeforeground="#FFFFFF",
                )
            elif role == "surface_btn":
                w.configure(bg=cfg["surface"], fg="#E2E8F0", activebackground=cfg["border"], activeforeground="#FFFFFF")
            elif role == "status":
                w.configure(bg=cfg["bg"], fg="#A7F3D0")

        self._refresh_chip_styles()
        self._refresh_lang_btn_styles()
        self._on_hero_resize()

    def _refresh_chip_styles(self) -> None:
        cfg = THEMES[self.theme_key]
        for fk, b in self.filter_btns.items():
            if fk == self.active_filter:
                b.configure(bg=cfg["accent"], fg="#FFFFFF", activebackground=cfg["accent_hover"])
            else:
                b.configure(bg=cfg["surface"], fg="#CBD5E1", activebackground=cfg["border"])

    def _refresh_lang_btn_styles(self) -> None:
        cfg = THEMES[self.theme_key]
        for k, b in self.lang_btns.items():
            if k == self._active_preset:
                b.configure(bg=cfg["accent"], fg="#FFFFFF", activebackground=cfg["accent_hover"])
            else:
                b.configure(bg=cfg["surface"], fg="#CBD5E1", activebackground=cfg["border"])

    def _set_filter(self, fkey: str) -> None:
        self.active_filter = fkey
        self._refresh_chip_styles()
        self._refresh_list()
        if fkey == "bv2_zh":
            self._set_preset("zh")
        elif fkey == "uma":
            self._set_preset("ja")

    def _current_out_lang(self) -> str:
        lbl = self.out_lang_var.get()
        for l, c in OUTPUT_LANG_CHOICES:
            if l == lbl:
                return c
        return "auto"

    def _set_preset(self, code: str) -> None:
        self._active_preset = code
        txt, sub = SAMPLE_PRESETS[code]
        self.text_box.delete("1.0", tk.END)
        self.text_box.insert("1.0", txt)
        self.sub_lbl.configure(text=sub)
        self._refresh_lang_btn_styles()
        for l, c in OUTPUT_LANG_CHOICES:
            if c == code:
                self.out_lang_var.set(l)
                break

    def _refresh_list(self) -> None:
        q = self.search_var.get().strip()
        if not q:
            if self.active_filter == "bv2_zh":
                # Show curated 44K stars first, followed by all remaining 292 characters
                seen_bv2: set[int] = set()
                items: list[tuple[int, str]] = []
                for sid in BV2_CURATED_IDS:
                    if sid in self.bv2_speakers:
                        items.append((sid, self.bv2_speakers[sid]))
                        seen_bv2.add(sid)
                for sid in sorted(self.bv2_speakers.keys()):
                    if sid not in seen_bv2:
                        items.append((sid, self.bv2_speakers[sid]))
            elif self.active_filter == "uma":
                items = [(i, self.speakers[i]) for i in range(1040, min(1101, len(self.speakers)))]
            elif self.active_filter == "all":
                items = [(i, s) for i, s in enumerate(self.speakers[:400])]
            else:
                items = []
                for sid in CURATED_IDS:
                    if sid >= BV2_SID_OFFSET and sid in self.bv2_speakers:
                        items.append((sid, self.bv2_speakers[sid]))
                    elif 0 <= sid < len(self.speakers):
                        items.append((sid, self.speakers[sid]))
        elif q.isdigit():
            sid = int(q)
            if sid in self.bv2_speakers:
                items = [(sid, self.bv2_speakers[sid])]
            else:
                items = [(sid, self.speakers[sid])] if 0 <= sid < len(self.speakers) else []
        else:
            ql = q.lower()
            bv2_hits = [
                (sid, name)
                for sid, name in sorted(self.bv2_speakers.items())
                if ql in name.lower() or ql in ("44k", "超清", "高清", "中文", "中配", "星铁", "星穹铁道")
            ]
            terms = [ql]
            if q in ALIASES:
                terms.append(ALIASES[q].lower())
            elif ql in ALIASES:
                terms.append(ALIASES[ql].lower())
            for k, v in ALIASES.items():
                if len(k) >= 2 and k in ql and v.lower() not in terms:
                    terms.append(v.lower())
            v2890_hits = [(i, s) for i, s in enumerate(self.speakers) if any(t in s.lower() for t in terms)]
            items = (bv2_hits + v2890_hits)[:260]
        self.shown_items = items
        self.listbox.delete(0, tk.END)
        for sid, name in items:
            if sid >= BV2_SID_OFFSET:
                tag = " [✨44K超清中文]"
            elif 1040 <= sid <= 1100:
                tag = " [🐎赛马娘HD]"
            else:
                tag = ""
            self.listbox.insert(tk.END, f" [{sid:05d}]{tag}  {name}" if sid >= BV2_SID_OFFSET else f" [{sid:04d}]{tag}  {name}")
        if items:
            self.listbox.selection_set(0)
        self.count_lbl.configure(text=f"共 {len(items)} 项" if q else f"显示 {len(items)} 项")

    def _ensure_server_bg(self) -> None:
        def _fmt_ready(info_d: dict) -> str:
            dev = str(info_d.get("device", "cpu")).upper()
            if info_d.get("bv2_zh_ready"):
                return f"⚡ 就绪 ({dev} · 44K中文✓)"
            return f"⚡ 就绪 ({dev} · 2890+马娘HD)"

        info = server_health()
        if info and info.get("ready"):
            msg = _fmt_ready(info)
            self.root.after(0, lambda m=msg: self.srv_lbl.configure(text=m, fg="#4ADE80"))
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
            self.root.after(0, lambda err=e: self.srv_lbl.configure(text=f"❌ 启动失败: {err}", fg="#FDA4AF"))
            return
        for _ in range(90):
            info = server_health()
            if info and info.get("ready"):
                msg = _fmt_ready(info)
                self.root.after(0, lambda m=msg: self.srv_lbl.configure(text=m, fg="#4ADE80"))
                return
            time.sleep(0.5)
        self.root.after(0, lambda: self.srv_lbl.configure(text="❌ 引擎加载超时，请看日志", fg="#FDA4AF"))

    def _get_selected(self) -> tuple[int, str] | None:
        sel = self.listbox.curselection()
        if not sel:
            return None
        return self.shown_items[sel[0]]

    def _synth_wav_bytes(self, sid: int, text: str) -> tuple[bytes, str, str]:
        out_lang = self._current_out_lang()
        self.settings["deepseek_key"] = self.key_var.get().strip()
        self.settings["auto_translate"] = bool(self.auto_tr_var.get())
        self.settings["output_lang"] = out_lang
        self.settings["speed"] = float(self.speed_var.get())
        self.settings["ui_theme"] = self.theme_key
        self._save_settings()

        used_text = text
        send_lang = out_lang
        if self.auto_tr_var.get() and self.settings["deepseek_key"] and out_lang in ("ja", "en", "ko"):
            tr = translate_zh_to_lang(text, out_lang, self.settings["deepseek_key"])
            if tr:
                used_text = tr
                send_lang = out_lang

        payload = json.dumps(
            {
                "text": used_text,
                "speaker_id": sid,
                "speed": float(self.speed_var.get()),
                "sample_rate": 24000,
                "format": "wav",
                "lang": send_lang,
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
        self.status_lbl.configure(text=f"⚡ 正在合成 [{sid}] {name[:28]}...", fg="#FDE68A")

        def _work():
            try:
                wav_b, used_t, ms = self._synth_wav_bytes(sid, txt)
                TMP_WAV.write_bytes(wav_b)
                winsound.PlaySound(None, winsound.SND_PURGE)
                winsound.PlaySound(str(TMP_WAV), winsound.SND_FILENAME | winsound.SND_ASYNC)
                self.root.after(0, lambda: self.status_lbl.configure(text=f"🔊 正在播放 [{sid}] ({ms}ms): {used_t[:38]}", fg="#4ADE80"))
            except Exception as e:
                self.root.after(0, lambda err=e: self.status_lbl.configure(text=f"❌ 合成失败（请确认引擎已就绪）: {err}", fg="#FDA4AF"))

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
        self.status_lbl.configure(text=f"💾 正在导出 [{sid}]...", fg="#FDE68A")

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
