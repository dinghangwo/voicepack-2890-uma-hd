import argparse
import json
import math
import os
import re
import sys
import threading
import time
import urllib.parse
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

import numpy as np
from scipy.signal import butter, istft, resample_poly, sosfiltfilt, stft
import torch

BASE_DIR = Path(__file__).resolve().parent
VITS_CORE_DIR = BASE_DIR / "vits_core"
MODEL_DIR = BASE_DIR / "models" / "voistock_2890"
CONFIG_PATH = MODEL_DIR / "config.json"
MODEL_PATH = MODEL_DIR / "model.pth"
UMA_HD_DIR = BASE_DIR / "models" / "uma_hd_87"
UMA_HD_CONFIG_PATH = UMA_HD_DIR / "config.json"
UMA_HD_MODEL_PATH = UMA_HD_DIR / "model.pth"
PID_FILE = BASE_DIR / "tts_server.pid"
LOG_FILE = BASE_DIR / "tts_server.log"

# Automatic HD studio upgrade map: Voistock 2890 Uma Musume ID -> dedicated 87-speaker HD Uma Musume ID
VOISTOCK_TO_UMA_HD = {
    1040: 30, 1041: 31, 1042: 18, 1043: 32, 1044: 33, 1045: 34, 1046: 7,
    1047: 17, 1048: 35, 1049: 36, 1050: 13, 1051: 5,  1052: 37, 1053: 38,
    1054: 60, 1055: 10, 1056: 39, 1057: 6,  1058: 1,  1059: 40, 1060: 42,
    1061: 16, 1062: 41, 1063: 0,  1064: 43, 1065: 45, 1066: 44, 1067: 19,
    1068: 46, 1069: 9,  1070: 20, 1071: 8,  1072: 14, 1073: 2,  1074: 47,
    1075: 59, 1076: 48, 1077: 49, 1078: 15, 1079: 51, 1080: 52, 1081: 27,
    1082: 11, 1083: 53, 1084: 22, 1085: 21, 1086: 4,  1087: 61, 1088: 55,
    1089: 23, 1090: 3,  1091: 24, 1092: 54, 1093: 25, 1094: 57, 1095: 58,
    1096: 12, 1097: 26, 1098: 28, 1099: 29, 1100: 50,
}

if str(VITS_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(VITS_CORE_DIR))

import commons  # noqa: E402
import utils  # noqa: E402
from models import SynthesizerTrn  # noqa: E402
from text import text_to_sequence  # noqa: E402

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from bv2_zh_engine import (
        BV2_SID_OFFSET,
        Bv2MiHoYoZhEngine,
        build_voistock_to_bv2_map,
        is_bv2_available,
    )
except Exception:
    BV2_SID_OFFSET = 10000
    Bv2MiHoYoZhEngine = None
    build_voistock_to_bv2_map = None
    is_bv2_available = lambda: False

# Helpful Simplified Chinese -> Japanese/Original search aliases for popular anime/game characters & VAs
SEARCH_ALIASES = {
    "雷姆": "レム",
    "蕾姆": "レム",
    "拉姆": "ラム",
    "爱蜜莉雅": "エミリア",
    "智乃": "チノ",
    "惠惠": "めぐみん",
    "阿库娅": "アクア",
    "达克妮斯": "ダスティネス",
    "阿尼亚": "アーニャ",
    "可莉": "クレー（",
    "派蒙": "パイモン",
    "胡桃": "胡桃",
    "钟离": "鍾離",
    "神里绫华": "神里綾華",
    "神里": "神里",
    "绫华": "綾華",
    "甘雨": "甘雨",
    "刻晴": "刻晴",
    "宵宫": "宵宮",
    "雷电将军": "雷電将軍",
    "雷神": "雷電将軍",
    "八重神子": "八重神子",
    "温迪": "ウェンティ",
    "芭芭拉": "バーバラ",
    "莫娜": "モナ",
    "达达利亚": "タルタ",
    "公子": "タルタ",
    "迪卢克": "ディルック",
    "优菈": "エウルア",
    "申鹤": "申鶴",
    "夜兰": "夜蘭",
    "万叶": "万葉",
    "早柚": "早柚",
    "七七": "七七",
    "心海": "心海",
    "魈": "魈",
    "水濑祈": "水瀬いのり",
    "水濑": "水瀬いのり",
    "花泽香菜": "花澤香菜",
    "香菜": "花澤香菜",
    "钉宫": "釘宮理恵",
    "钉宫理惠": "釘宮理恵",
    "早见沙织": "早見沙織",
    "佐仓绫音": "佐倉綾音",
    "悠木碧": "悠木碧",
    "东山奈央": "東山奈央",
    "高桥李依": "高橋李依",
    "竹达彩奈": "竹達彩奈",
    "小仓唯": "小倉唯",
    "雨宫天": "雨宮天",
    "茅野爱衣": "茅野愛衣",
    "神谷浩史": "神谷浩史",
    "松冈祯丞": "松岡禎丞",
    "种崎敦美": "種﨑敦美",
    "零二": "ゼロツー",
    "02": "ゼロツー",
    "辉夜": "四宮かぐや",
    "藤原千花": "藤原千花",
    "御坂美琴": "御坂美琴",
    "炮姐": "御坂美琴",
    "雪乃": "雪ノ下雪乃",
    "团子": "由比ヶ浜結衣",
    "加藤惠": "加藤恵",
    "狂三": "時崎狂三",
    "三玖": "中野三玖",
    "助手": "牧瀬紅莉栖",
    "真由理": "椎名まゆり",
    "小圆": "鹿目まどか",
    "千束": "錦木千束",
    "桐人": "キリト",
    "亚丝娜": "アスナ",
    "面码": "本間芽衣子",
    "千反田": "千反田える",
    "梓喵": "中野梓",
    "千石抚子": "千石撫子",
    "南小鸟": "南ことり",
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
    "陶典": "陶典",
    "花玲": "花玲",
    "小n": "小N",
    "彭博": "彭博",
    "鱼冻": "鱼冻",
    "马洋": "马洋",
}

CURATED_SPEAKERS = [
    (1842, "莫娜 · 陈婷婷 (原神/中文最清晰)"),
    (1897, "胡桃 · 陶典 (原神/中文)"),
    (1798, "可莉 · 花玲 (原神/中文)"),
    (1892, "神里绫华 · 小N (原神/中文)"),
    (1912, "钟离 · 彭博 (原神/中文)"),
    (1815, "达达利亚 · 鱼冻 (原神/中文)"),
    (590, "雷姆 · 水濑祈 (Re:0)"),
    (757, "智乃 · 水濑祈 (点兔)"),
    (1756, "加藤惠 · 安野希世乃 (路人女主)"),
    (2462, "千石抚子 · 花泽香菜 (物语系列)"),
    (1573, "南小鸟 · 内田彩 (LoveLive)"),
    (602, "阿尼亚 · 种崎敦美 (间谍过家家)"),
    (748, "惠惠 · 高桥李依 (美好世界)"),
    (1606, "锦木千束 · 安济知佳 (莉可丽丝)"),
    (807, "御坂美琴 · 佐藤利奈 (魔禁)"),
    (1311, "时崎狂三 · 真田麻美 (约战)"),
]

DEFAULT_SPEAKER_ID = 1842  # モナ（Tingting Chen）（原神）— clearest Mandarin VA in 2890 pack!


def log(msg: str) -> None:
    try:
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def auto_tag_cjke(text: str, allow_ja: bool = True, lang: str = "auto") -> str:
    """Wrap raw Chinese / Japanese / English / Korean text with [ZH]/[JA]/[EN]/[KO] tags for cjke_cleaners2."""
    text = (text or "").strip()
    if not text:
        return ""
    if re.search(r"\[(ZH|JA|EN|KO)\]", text):
        return text

    # Normalize punctuation and remove symbols that produce garbage phonemes
    text = text.replace("“", "").replace("”", "").replace('"', "").replace("'", "")
    text = text.replace("（", "，").replace("）", "，").replace("(", "，").replace(")", "，")
    text = text.replace("【", "").replace("】", "").replace("[", "").replace("]", "")
    text = text.replace("—", "，").replace("–", "，").replace("...", "，").replace("…", "，")
    text = re.sub(r"\s+", " ", text).strip()

    lang_l = (lang or "auto").strip().lower()
    if lang_l in ("ja", "jp") and allow_ja:
        return f"[JA]{text}[JA]"
    if lang_l == "zh":
        return f"[ZH]{text}[ZH]"
    if lang_l == "en":
        return f"[EN]{text}[EN]"
    if lang_l == "ko":
        return f"[KO]{text}[KO]"

    # If the text contains any Japanese Hiragana/Katakana, treat the whole sentence (including Kanji!) as [JA]
    # so Japanese Kanji like 今日 / お願い are NOT misclassified as Chinese [ZH].
    if allow_ja and re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", text):
        return f"[JA]{text}[JA]"

    # If pure Korean Hangul
    if re.search(r"[\uac00-\ud7af]", text) and not re.search(r"[\u4e00-\u9fff]", text):
        return f"[KO]{text}[KO]"

    # Otherwise segment Chinese + embedded multi-letter English runs
    token_re = re.compile(r"([A-Za-z]{2,}(?:\s+[A-Za-z]{2,})*)")

    out_parts: list[str] = []
    pos = 0
    for m in token_re.finditer(text):
        if m.start() > pos:
            zh_seg = text[pos : m.start()].strip()
            if zh_seg:
                out_parts.append(f"[ZH]{zh_seg}[ZH]")
        en = m.group(1)
        if en:
            out_parts.append(f"[EN]{en}[EN]")
        pos = m.end()

    if pos < len(text):
        tail = text[pos:].strip()
        if tail:
            out_parts.append(f"[ZH]{tail}[ZH]")

    tagged = " ".join(out_parts).strip()
    return tagged if tagged else f"[ZH]{text}[ZH]"


def clean_vits_audio(audio: np.ndarray, sr: int = 24000, strong_denoise: bool = True) -> np.ndarray:
    """Zero-phase studio cleanup: kills subsonic rumble (<75Hz), HiFi-GAN hiss (>8.8kHz), and stationary noise floor."""
    if audio.size < 512:
        return audio.astype(np.float32)
    x = audio.astype(np.float32)
    x = x - float(np.mean(x))
    try:
        sos_hp = butter(4, 75.0, btype="highpass", fs=sr, output="sos")
        lp_cut = 8600.0 if strong_denoise else 9400.0
        sos_lp = butter(4, lp_cut, btype="lowpass", fs=sr, output="sos")
        x = sosfiltfilt(sos_hp, x)
        x = sosfiltfilt(sos_lp, x)
    except Exception:
        pass

    if strong_denoise and x.size >= 2048:
        try:
            n_fft = 1024
            hop = 256
            _, _, Z = stft(x, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
            mag = np.abs(Z)
            phase = np.angle(Z)
            frame_e = np.mean(mag * mag, axis=0)
            quiet_mask = frame_e <= np.percentile(frame_e, 18)
            if np.any(quiet_mask):
                noise_spec = np.median(mag[:, quiet_mask], axis=1, keepdims=True)
                snr_post = (mag * mag) / (1.35 * (noise_spec * noise_spec) + 1e-10)
                gain = np.maximum(0.06, 1.0 - 1.0 / np.maximum(1.0, snr_post))
                if gain.shape[1] >= 3:
                    g_pad = np.pad(gain, ((0, 0), (1, 1)), mode="edge")
                    gain = 0.25 * g_pad[:, :-2] + 0.5 * g_pad[:, 1:-1] + 0.25 * g_pad[:, 2:]
                Z_clean = (mag * gain) * np.exp(1j * phase)
                _, x_rec = istft(Z_clean, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
                x = x_rec[: len(audio)]
        except Exception:
            pass

    return x.astype(np.float32)


class Vits2890Engine:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.hps = utils.get_hparams_from_file(str(CONFIG_PATH))
        self.speakers: list[str] = list(self.hps.speakers)
        self.n_speakers = len(self.speakers)
        self.native_sr = int(self.hps.data.sampling_rate)
        self.allow_ja = False
        try:
            import pyopenjtalk  # noqa: F401
            self.allow_ja = True
        except Exception:
            self.allow_ja = False

        t0 = time.time()
        self.net_g = SynthesizerTrn(
            len(self.hps.symbols),
            self.hps.data.filter_length // 2 + 1,
            self.hps.train.segment_size // self.hps.data.hop_length,
            n_speakers=self.hps.data.n_speakers,
            **self.hps.model,
        )
        _ = self.net_g.eval()
        utils.load_checkpoint(str(MODEL_PATH), self.net_g, None)
        self.net_g = self.net_g.to(self.device)
        log(
            f"Loaded Voistock 2890 model ({self.n_speakers} speakers, sr={self.native_sr}) "
            f"on {self.device} in {time.time() - t0:.2f}s (allow_ja={self.allow_ja})"
        )

        # Optional dedicated HD Uma Musume 87-speaker model (33x higher per-character capacity, studio-clean!)
        self.uma_hps = None
        self.uma_net_g = None
        if UMA_HD_CONFIG_PATH.exists() and UMA_HD_MODEL_PATH.exists() and self.allow_ja:
            try:
                t1 = time.time()
                self.uma_hps = utils.get_hparams_from_file(str(UMA_HD_CONFIG_PATH))
                self.uma_net_g = SynthesizerTrn(
                    len(self.uma_hps.symbols),
                    self.uma_hps.data.filter_length // 2 + 1,
                    self.uma_hps.train.segment_size // self.uma_hps.data.hop_length,
                    n_speakers=self.uma_hps.data.n_speakers,
                    **self.uma_hps.model,
                )
                _ = self.uma_net_g.eval()
                utils.load_checkpoint(str(UMA_HD_MODEL_PATH), self.uma_net_g, None)
                self.uma_net_g = self.uma_net_g.to(self.device)
                log(f"Loaded HD Uma Musume 87-speaker model on {self.device} in {time.time() - t1:.2f}s")
            except Exception as e:
                log(f"HD Uma Musume load warning: {e}")
                self.uma_hps = None
                self.uma_net_g = None

        # Optional dedicated 44.1 kHz Studio-HD Chinese Bert-VITS2 v2.4 model (MiHoYo 292 pure-ZH all-stars!)
        self.bv2_engine = None
        self.voistock_to_bv2: dict[int, int] = {}
        self.bv2_to_voistock: dict[int, int] = {}
        if Bv2MiHoYoZhEngine is not None and is_bv2_available():
            try:
                self.bv2_engine = Bv2MiHoYoZhEngine(log_fn=log)
                if build_voistock_to_bv2_map is not None:
                    self.voistock_to_bv2 = build_voistock_to_bv2_map(self.speakers)
                    for vsid, blid in self.voistock_to_bv2.items():
                        self.bv2_to_voistock.setdefault(blid, vsid)
                    log(f"Auto-mapped {len(self.voistock_to_bv2)} Voistock Genshin speakers -> 44.1kHz BV2-ZH HD!")
            except Exception as e:
                log(f"BV2-ZH load warning: {e}")
                self.bv2_engine = None

        # Warm up once so first real request is instantaneous
        try:
            self.synthesize("こんにちは", speaker_id=1073, sample_rate=24000, lang="ja")
            log("Warmup synthesis succeeded.")
        except Exception as e:
            log(f"Warmup warning: {e}")

    def search_speakers(self, query: str = "", limit: int = 80) -> list[dict]:
        q = (query or "").strip()
        limit = max(1, min(300, int(limit)))
        if not q:
            items = []
            if self.bv2_engine is not None:
                items.extend(self.bv2_engine.get_curated_list())
            items.extend(
                {"id": sid, "name": self.speakers[sid], "alias": label}
                for sid, label in CURATED_SPEAKERS
                if 0 <= sid < self.n_speakers
            )
            return items[:limit]

        # Numeric ID exact match (supports 0..2889 and 10000..10291 BV2-ZH)
        if q.isdigit():
            sid = int(q)
            if self.bv2_engine is not None and BV2_SID_OFFSET <= sid < BV2_SID_OFFSET + self.bv2_engine.n_speakers:
                lid = sid - BV2_SID_OFFSET
                raw_n = self.bv2_engine.id2spk.get(lid, f"BV2#{lid}").replace("_ZH", "")
                return [{"id": sid, "name": f"{raw_n} · 44K超清中文", "hd_zh": True}]
            if 0 <= sid < self.n_speakers:
                return [{"id": sid, "name": self.speakers[sid]}]

        results: list[dict] = []
        if self.bv2_engine is not None:
            results.extend(self.bv2_engine.search_speakers(q, limit=min(60, limit)))

        q_low = q.lower()
        terms = [q_low]
        if q in SEARCH_ALIASES:
            terms.append(SEARCH_ALIASES[q].lower())
        elif q_low in SEARCH_ALIASES:
            terms.append(SEARCH_ALIASES[q_low].lower())
        # Also support partial alias expansion (e.g. "原神 雷电")
        for k, v in SEARCH_ALIASES.items():
            if len(k) >= 2 and k in q_low and v.lower() not in terms:
                terms.append(v.lower())

        seen: set[int] = set()
        for sid, name in enumerate(self.speakers):
            nl = name.lower()
            if any(t in nl for t in terms):
                if sid not in seen:
                    seen.add(sid)
                    results.append({"id": sid, "name": name})
                    if len(results) >= limit:
                        break
        return results[:limit]

    def _get_text(self, text: str, hps=None) -> torch.LongTensor:
        h = hps or self.hps
        text_norm = text_to_sequence(text, h.symbols, h.data.text_cleaners)
        if h.data.add_blank:
            text_norm = commons.intersperse(text_norm, 0)
        return torch.LongTensor(text_norm)

    def synthesize(
        self,
        text: str,
        speaker_id: int = DEFAULT_SPEAKER_ID,
        speed: float = 1.05,
        noise_scale: float = 0.50,
        noise_scale_w: float = 0.65,
        sample_rate: int = 24000,
        lang: str = "auto",
    ) -> tuple[bytes, str, float]:
        t0 = time.time()
        raw_sid = int(speaker_id)
        lang_l = (lang or "auto").strip().lower()
        has_zh = bool(re.search(r"[\u4e00-\u9fff]", text or ""))
        has_ja_kana = bool(re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", text or ""))
        has_ko = bool(re.search(r"[\uac00-\ud7af]", text or ""))
        is_zh_request = (lang_l == "zh") or (lang_l == "auto" and has_zh and not has_ja_kana and not has_ko)

        # 1) Direct 44.1 kHz Studio-HD Chinese Bert-VITS2 v2.4 speaker (10000..10291)
        if self.bv2_engine is not None and raw_sid >= BV2_SID_OFFSET:
            lid = raw_sid - BV2_SID_OFFSET
            if is_zh_request:
                pcm, spk_tag, ms = self.bv2_engine.synthesize(
                    text=text,
                    local_sid=lid,
                    speed=speed,
                    sample_rate=sample_rate,
                )
                if pcm:
                    return pcm, spk_tag, ms
            # If user requested JA/EN/KO dubbing while a 44K-ZH speaker is selected, map to Voistock counterpart
            raw_sid = self.bv2_to_voistock.get(lid, 1073 if lang_l in ("ja", "jp") else DEFAULT_SPEAKER_ID)

        sid_int = max(0, min(self.n_speakers - 1, raw_sid))

        # 2) Auto-upgrade Voistock 2890 Genshin characters speaking Chinese -> 44.1 kHz Studio-HD BV2-ZH!
        if self.bv2_engine is not None and is_zh_request and sid_int in self.voistock_to_bv2:
            pcm, spk_tag, ms = self.bv2_engine.synthesize(
                text=text,
                local_sid=self.voistock_to_bv2[sid_int],
                speed=speed,
                sample_rate=sample_rate,
            )
            if pcm:
                return pcm, spk_tag, ms

        spk_name = self.speakers[sid_int]
        tagged = auto_tag_cjke(text, allow_ja=self.allow_ja, lang=lang)
        if not tagged:
            return b"", spk_name, 0.0

        length_scale = 1.0 / max(0.65, min(1.6, float(speed)))
        length_scale = max(0.62, min(1.5, length_scale))

        # Auto-route Uma Musume characters speaking Japanese to dedicated HD 87-speaker studio model!
        use_uma_hd = (
            self.uma_net_g is not None
            and self.uma_hps is not None
            and sid_int in VOISTOCK_TO_UMA_HD
            and tagged.startswith("[JA]")
            and tagged.endswith("[JA]")
            and "[ZH]" not in tagged
            and "[EN]" not in tagged
            and "[KO]" not in tagged
        )

        with self.lock:
            if use_uma_hd:
                raw_ja = tagged.replace("[JA]", "").strip()
                stn_tst = self._get_text(raw_ja, hps=self.uma_hps)
                active_net = self.uma_net_g
                active_sid = VOISTOCK_TO_UMA_HD[sid_int]
                active_sr = int(self.uma_hps.data.sampling_rate)
            else:
                stn_tst = self._get_text(tagged, hps=self.hps)
                active_net = self.net_g
                active_sid = sid_int
                active_sr = self.native_sr

            if stn_tst.numel() < 2:
                return b"", spk_name, 0.0
            with torch.inference_mode():
                x_tst = stn_tst.unsqueeze(0).to(self.device)
                x_tst_lengths = torch.LongTensor([stn_tst.size(0)]).to(self.device)
                sid = torch.LongTensor([active_sid]).to(self.device)
                audio = (
                    active_net.infer(
                        x_tst,
                        x_tst_lengths,
                        sid=sid,
                        noise_scale=float(noise_scale),
                        noise_scale_w=float(noise_scale_w),
                        length_scale=float(length_scale),
                    )[0][0, 0]
                    .data.cpu()
                    .float()
                    .numpy()
                )

        if audio.size == 0:
            return b"", spk_name, (time.time() - t0) * 1000.0

        # Trim excessive leading/trailing silence (keep 25ms margin)
        abs_a = np.abs(audio)
        peak = float(np.max(abs_a))
        if peak > 1e-4:
            thresh = max(0.008, peak * 0.015)
            idx = np.where(abs_a > thresh)[0]
            if idx.size > 0:
                margin = int(active_sr * 0.025)
                s0 = max(0, int(idx[0]) - margin)
                s1 = min(audio.size, int(idx[-1]) + margin)
                audio = audio[s0:s1]

        # Resample native -> target sample_rate (24000 Hz)
        target_sr = int(sample_rate) if sample_rate else active_sr
        if target_sr != active_sr:
            g = math.gcd(target_sr, active_sr)
            audio = resample_poly(audio, target_sr // g, active_sr // g).astype(np.float32)

        # Studio de-hiss & denoiser (gentle HP/LP for HD Uma model, full spectral cleaner for 2890 model)
        audio = clean_vits_audio(audio, sr=target_sr, strong_denoise=(not use_uma_hd))

        # Gentle peak normalization so amplitude is crisp without clipping
        cur_peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if cur_peak > 1e-4:
            audio = audio * (0.85 / cur_peak)

        pcm = np.clip(audio * 32767.0, -32767.0, 32767.0).astype(np.int16).tobytes()
        elapsed_ms = (time.time() - t0) * 1000.0
        tag_name = f"[HD]{spk_name}" if use_uma_hd else spk_name
        return pcm, tag_name, elapsed_ms


ENGINE: Vits2890Engine | None = None
SERVER_REF: ThreadingHTTPServer | None = None


def pcm_to_wav_bytes(pcm: bytes, sample_rate: int = 24000) -> bytes:
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


class TTSHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass  # keep silent in production; key events go to tts_server.log

    def _send_json(self, code: int, obj: dict) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "ready": ENGINE is not None,
                    "device": str(ENGINE.device) if ENGINE else "loading",
                    "n_speakers": ENGINE.n_speakers if ENGINE else 0,
                    "bv2_zh_ready": (ENGINE.bv2_engine is not None) if ENGINE else False,
                    "bv2_n_speakers": (ENGINE.bv2_engine.n_speakers if (ENGINE and ENGINE.bv2_engine) else 0),
                    "default_speaker": DEFAULT_SPEAKER_ID,
                    "allow_ja": ENGINE.allow_ja if ENGINE else False,
                },
            )
            return

        if parsed.path == "/speakers":
            if ENGINE is None:
                self._send_json(503, {"ok": False, "error": "engine not ready"})
                return
            qs = urllib.parse.parse_qs(parsed.query)
            q = qs.get("q", [""])[0]
            limit = int(qs.get("limit", ["80"])[0])
            items = ENGINE.search_speakers(query=q, limit=limit)
            self._send_json(200, {"ok": True, "total": ENGINE.n_speakers, "items": items})
            return

        self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/shutdown":
            self._send_json(200, {"ok": True, "msg": "shutting down"})
            if SERVER_REF is not None:
                threading.Thread(target=SERVER_REF.shutdown, daemon=True).start()
            return

        if parsed.path != "/tts":
            self._send_json(404, {"ok": False, "error": "not found"})
            return

        if ENGINE is None:
            self._send_json(503, {"ok": False, "error": "engine not ready"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"
            req = json.loads(body.decode("utf-8"))
            text = str(req.get("text", "")).strip()
            if not text:
                self._send_json(400, {"ok": False, "error": "empty text"})
                return

            speaker_id = int(req.get("speaker_id", DEFAULT_SPEAKER_ID))
            speed = float(req.get("speed", 1.05))
            noise_scale = float(req.get("noise_scale", 0.50))
            noise_scale_w = float(req.get("noise_scale_w", 0.65))
            sample_rate = int(req.get("sample_rate", 24000))
            fmt = str(req.get("format", "pcm")).lower()
            lang = str(req.get("lang", "auto")).lower()

            pcm, spk_name, elapsed_ms = ENGINE.synthesize(
                text=text,
                speaker_id=speaker_id,
                speed=speed,
                noise_scale=noise_scale,
                noise_scale_w=noise_scale_w,
                sample_rate=sample_rate,
                lang=lang,
            )
            if not pcm:
                self._send_json(500, {"ok": False, "error": "empty synthesis output"})
                return

            if fmt == "wav":
                payload = pcm_to_wav_bytes(pcm, sample_rate=sample_rate)
                ctype = "audio/wav"
            else:
                payload = pcm
                ctype = "application/octet-stream"

            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("X-Sample-Rate", str(sample_rate))
            self.send_header("X-Elapsed-Ms", f"{elapsed_ms:.1f}")
            self.send_header("X-Speaker-Id", str(speaker_id))
            self.end_headers()
            self.wfile.write(payload)
            log(f"TTS ok sid={speaker_id} ({spk_name[:20]}) len={len(text)} chars -> {len(pcm)}B in {elapsed_ms:.0f}ms")
        except Exception as e:
            log(f"TTS error: {e}")
            self._send_json(500, {"ok": False, "error": str(e)})


def main() -> None:
    global ENGINE, SERVER_REF
    parser = argparse.ArgumentParser(description="Local 2890-character Voistock VITS TTS HTTP server.")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=23456)
    args = parser.parse_args()

    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    log(f"Starting Vits2890 TTS server on {args.host}:{args.port} (PID {os.getpid()})")
    ENGINE = Vits2890Engine()

    SERVER_REF = ThreadingHTTPServer((args.host, args.port), TTSHandler)
    SERVER_REF.daemon_threads = True
    try:
        SERVER_REF.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        SERVER_REF.server_close()
        try:
            if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_FILE.unlink()
        except Exception:
            pass
        log("Server stopped.")


if __name__ == "__main__":
    main()
