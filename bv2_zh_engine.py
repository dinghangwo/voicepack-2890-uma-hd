"""
Isolated 44.1 kHz Studio-HD Chinese Bert-VITS2 v2.4 Engine (MiHoYo-20240527, 292 pure-ZH characters).
Designed to run alongside Voistock 2890 & Uma HD 87 inside E:\\VoicePack_2890\\tts_server.py
with zero namespace collisions and smart VRAM management.
"""

from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path

import numpy as np
from scipy.signal import butter, resample_poly, sosfiltfilt
import torch

from bv2_core import commons as bv2_commons
from bv2_core.models import SynthesizerTrn as Bv2SynthesizerTrn
from bv2_core.text import cleaned_text_to_sequence as bv2_cleaned_to_seq
from bv2_core.text import symbols as bv2_symbols
from bv2_core.text.chinese import g2p as bv2_zh_g2p
from bv2_core.text.chinese import text_normalize as bv2_zh_normalize

BASE_DIR = Path(__file__).resolve().parent
BV2_MODEL_DIR = BASE_DIR / "models" / "bv2_mihoyo_zh"
BV2_CONFIG_PATH = BV2_MODEL_DIR / "config.json"
BV2_G_PATH = BV2_MODEL_DIR / "G.pth"
BV2_BERT_DIR = BV2_MODEL_DIR / "bert"
BV2_CLAP_DIR = BV2_MODEL_DIR / "clap"
BV2_EMO_CACHE_PATH = BV2_MODEL_DIR / "emo_cache.json"

# Speaker ID offset in unified tts_server API:
# 0..2889 -> Voistock 2890 (with auto-HD upgrade to Uma 87 for JA & BV2 MiHoYo 44K for ZH!)
# 10000..10291 -> Direct 44.1 kHz Studio-HD Chinese Bert-VITS2 v2.4 (MiHoYo 292 pure-ZH all-stars)
BV2_SID_OFFSET = 10000

# Curated top Chinese 44.1kHz HD voices (name in config -> friendly display label)
BV2_CURATED_NAMES: list[tuple[str, str]] = [
    ("芙宁娜_ZH", "芙宁娜 · 44K超清 (原神/灵动少女)"),
    ("流萤_ZH", "流萤 · 44K超清 (星铁/温柔治愈)"),
    ("纳西妲_ZH", "纳西妲 · 44K超清 (原神/清澈萝莉)"),
    ("派蒙_ZH", "派蒙 · 44K超清 (原神/元气俏皮)"),
    ("胡桃_ZH", "胡桃 · 44K超清 (原神/古灵精怪)"),
    ("神里绫华_ZH", "神里绫华 · 44K超清 (原神/温婉清雅)"),
    ("甘雨_ZH", "甘雨 · 44K超清 (原神/轻柔甜美)"),
    ("可莉_ZH", "可莉 · 44K超清 (原神/软萌可爱)"),
    ("三月七_ZH", "三月七 · 44K超清 (星铁/元气活泼)"),
    ("银狼_ZH", "银狼 · 44K超清 (星铁/酷飒傲娇)"),
    ("卡芙卡_ZH", "卡芙卡 · 44K超清 (星铁/慵懒御姐)"),
    ("刻晴_ZH", "刻晴 · 44K超清 (原神/干练清亮)"),
    ("雷电将军_ZH", "雷电将军 · 44K超清 (原神/清冷御姐)"),
    ("八重神子_ZH", "八重神子 · 44K超清 (原神/优雅魅惑)"),
    ("宵宫_ZH", "宵宫 · 44K超清 (原神/开朗活力)"),
    ("莫娜_ZH", "莫娜 · 44K超清 (原神/傲娇清脆)"),
    ("符玄_ZH", "符玄 · 44K超清 (星铁/清冷傲娇)"),
    ("黑塔_ZH", "黑塔 · 44K超清 (星铁/毒舌少女)"),
    ("藿藿_ZH", "藿藿 · 44K超清 (星铁/软糯胆小)"),
    ("夜兰_ZH", "夜兰 · 44K超清 (原神/知性御姐)"),
    ("妮露_ZH", "妮露 · 44K超清 (原神/甜美温柔)"),
    ("钟离_ZH", "钟离 · 44K超清 (原神/磁性男声)"),
    ("那维莱特_ZH", "那维莱特 · 44K超清 (原神/沉稳男声)"),
    ("温迪_ZH", "温迪 · 44K超清 (原神/清亮少年)"),
]


class _HParams(dict):
    def __getattr__(self, key):
        v = self[key]
        if isinstance(v, dict) and not isinstance(v, _HParams):
            v = _HParams(v)
            self[key] = v
        return v


def _load_hparams(path: Path) -> _HParams:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return _HParams(raw)


def _clean_hd_audio(audio: np.ndarray, sr: int = 24000) -> np.ndarray:
    """Gentle mastering cleanup for 44.1kHz studio-HD output (preserves full vocal brilliance)."""
    if audio.size < 512:
        return audio.astype(np.float32)
    x = audio.astype(np.float32)
    x = x - float(np.mean(x))
    try:
        # Remove only subsonic DC/rumble (<65 Hz); keep full high-frequency vocal air!
        sos_hp = butter(4, 65.0, btype="highpass", fs=sr, output="sos")
        x = sosfiltfilt(sos_hp, x)
    except Exception:
        pass
    return x.astype(np.float32)


def is_bv2_available() -> bool:
    return (
        BV2_CONFIG_PATH.exists()
        and BV2_G_PATH.exists()
        and (BV2_BERT_DIR / "pytorch_model.bin").exists()
        and ((BV2_CLAP_DIR / "pytorch_model.bin").exists() or BV2_EMO_CACHE_PATH.exists())
    )


def load_bv2_speaker_list() -> list[tuple[int, str]]:
    """Return [(local_id, clean_display_name), ...] sorted by local_id without loading torch weights."""
    if not BV2_CONFIG_PATH.exists():
        return []
    try:
        cfg = json.loads(BV2_CONFIG_PATH.read_text(encoding="utf-8"))
        spk2id = cfg.get("data", {}).get("spk2id", {})
        items = sorted(((int(sid), str(name)) for name, sid in spk2id.items()), key=lambda x: x[0])
        return items
    except Exception:
        return []


def build_voistock_to_bv2_map(voistock_speakers: list[str]) -> dict[int, int]:
    """
    Auto-map Voistock 2890 Chinese Genshin speakers (e.g. 1897 胡桃（陶典）（原神）)
    to their 44.1 kHz Studio-HD Bert-VITS2 v2.4 counterpart when speaking Chinese!
    """
    if not BV2_CONFIG_PATH.exists():
        return {}
    try:
        cfg = json.loads(BV2_CONFIG_PATH.read_text(encoding="utf-8"))
        spk2id: dict[str, int] = cfg.get("data", {}).get("spk2id", {})
    except Exception:
        return {}

    # Japanese/traditional Voistock character prefix -> Simplified Chinese BV2 speaker key
    jp_to_bv2 = {
        "モナ": "莫娜_ZH",
        "胡桃": "胡桃_ZH",
        "クレー": "可莉_ZH",
        "神里綾華": "神里绫华_ZH",
        "鍾離": "钟离_ZH",
        "甘雨": "甘雨_ZH",
        "刻晴": "刻晴_ZH",
        "雷電将軍": "雷电将军_ZH",
        "八重神子": "八重神子_ZH",
        "パイモン": "派蒙_ZH",
        "宵宮": "宵宫_ZH",
        "バーバラ": "芭芭拉_ZH",
        "ウェンティ": "温迪_ZH",
        "エウルア": "优菈_ZH",
        "申鶴": "申鹤_ZH",
        "夜蘭": "夜兰_ZH",
        "楓原万葉": "枫原万叶_ZH",
        "早柚": "早柚_ZH",
        "七七": "七七_ZH",
        "珊瑚宮心海": "珊瑚宫心海_ZH",
        "魈": "魈_ZH",
        "タルタリヤ": "达达利亚_ZH",
        "ディルック": "迪卢克_ZH",
        "ジン": "琴_ZH",
        "アンバー": "安柏_ZH",
        "リサ": "丽莎_ZH",
        "ガイア": "凯亚_ZH",
        "香菱": "香菱_ZH",
        "凝光": "凝光_ZH",
        "北斗": "北斗_ZH",
        "行秋": "行秋_ZH",
        "重雲": "重云_ZH",
        "ノエル": "诺艾尔_ZH",
        "フィッシュル": "菲谢尔_ZH",
        "ベネット": "班尼特_ZH",
        "レザー": "雷泽_ZH",
        "スクロース": "砂糖_ZH",
        "ディオナ": "迪奥娜_ZH",
        "ロサリア": "罗莎莉亚_ZH",
        "煙緋": "烟绯_ZH",
        "アルベド": "阿贝多_ZH",
        "辛炎": "辛焱_ZH",
        "トーマ": "托马_ZH",
        "ゴロー": "五郎_ZH",
        "九条裟羅": "九条裟罗_ZH",
        "荒瀧一斗": "荒泷一斗_ZH",
        "雲菫": "云堇_ZH",
        "神里綾人": "神里绫人_ZH",
        "久岐忍": "久岐忍_ZH",
        "鹿野院平蔵": "鹿野院平藏_ZH",
        "ティナリ": "提纳里_ZH",
        "コレイ": "柯莱_ZH",
        "ドリー": "多莉_ZH",
        "セノ": "赛诺_ZH",
        "ニィロウ": "妮露_ZH",
        "ナヒーダ": "纳西妲_ZH",
        "蛍": "荧_ZH",
        "空": "空_ZH",
    }

    mapping: dict[int, int] = {}
    for vsid, vname in enumerate(voistock_speakers):
        if "原神" not in vname:
            continue
        char_part = vname.split("（", 1)[0].strip()
        target_key = jp_to_bv2.get(char_part)
        if target_key and target_key in spk2id:
            # Prefer Chinese VA entry if multiple VAs exist (CN / JP / EN / KR)
            # In Voistock 2890, Chinese Genshin VAs usually have Chinese names or English Pinyin names,
            # while we can upgrade ALL Genshin entries when speaking Chinese!
            mapping[vsid] = int(spk2id[target_key])
    return mapping


class Bv2MiHoYoZhEngine:
    """44.1 kHz Studio-HD Chinese Bert-VITS2 v2.4 inference engine with smart VRAM handling."""

    def __init__(self, log_fn=print) -> None:
        self.log = log_fn
        self.lock = threading.Lock()
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.hps = _load_hparams(BV2_CONFIG_PATH)
        self.spk2id: dict[str, int] = dict(self.hps.data["spk2id"])
        self.id2spk: dict[int, str] = {int(v): str(k) for k, v in self.spk2id.items()}
        self.n_speakers = len(self.id2spk)
        self.native_sr = int(self.hps.data["sampling_rate"])

        t0 = time.time()
        model_kwargs = dict(self.hps.model)
        self.net_g = Bv2SynthesizerTrn(
            len(bv2_symbols),
            self.hps.data["filter_length"] // 2 + 1,
            self.hps.train["segment_size"] // self.hps.data["hop_length"],
            n_speakers=self.hps.data["n_speakers"],
            **model_kwargs,
        )
        self.net_g.eval()
        ckpt = torch.load(str(BV2_G_PATH), map_location="cpu", weights_only=False)
        saved_sd = ckpt["model"] if isinstance(ckpt, dict) and "model" in ckpt else ckpt
        self.net_g.load_state_dict(saved_sd, strict=False)
        self.net_g = self.net_g.to(self.device)
        del ckpt, saved_sd
        self.log(
            f"[BV2-ZH] Loaded MiHoYo-20240527 44.1kHz HD ({self.n_speakers} ZH speakers) "
            f"on {self.device} in {time.time() - t0:.2f}s"
        )

        # Load or precompute CLAP emotion vectors once -> zero runtime CLAP VRAM!
        self.emo_vectors: dict[str, torch.Tensor] = self._load_or_build_emo_cache()

        # Lazy-loaded MegatronBert-1.3B (smart GPU fp16 if free VRAM >= 3.1 GB, else CPU)
        self._bert_tokenizer = None
        self._bert_model = None
        self._bert_device: str = "cpu"
        self._bert_last_used: float = 0.0
        self._idle_offload_sec: float = 180.0
        threading.Thread(target=self._idle_vram_watcher, daemon=True).start()

    def _idle_vram_watcher(self) -> None:
        """Auto-offload MegatronBert-1.3B from GPU -> CPU after 3 min idle so games get 2.5 GB VRAM back."""
        while True:
            time.sleep(30.0)
            try:
                if (
                    self._bert_model is not None
                    and self._bert_device == "cuda"
                    and self._bert_last_used > 0
                    and (time.time() - self._bert_last_used) >= self._idle_offload_sec
                ):
                    with self.lock:
                        if (
                            self._bert_model is not None
                            and self._bert_device == "cuda"
                            and (time.time() - self._bert_last_used) >= self._idle_offload_sec
                        ):
                            self._bert_model = self._bert_model.to("cpu")
                            self._bert_device = "cpu"
                            torch.cuda.empty_cache()
                            self.log("[BV2-ZH] Idle 3m -> offloaded MegatronBert to CPU (freed ~2.5 GB VRAM)")
            except Exception:
                pass

    def _load_or_build_emo_cache(self) -> dict[str, torch.Tensor]:
        if BV2_EMO_CACHE_PATH.exists():
            try:
                raw = json.loads(BV2_EMO_CACHE_PATH.read_text(encoding="utf-8"))
                out = {k: torch.tensor(v, dtype=torch.float32) for k, v in raw.items()}
                if "Happy" in out and out["Happy"].numel() == 512:
                    self.log(f"[BV2-ZH] Loaded cached CLAP emotion vectors ({list(out.keys())}, 0 MB VRAM)")
                    return out
            except Exception as e:
                self.log(f"[BV2-ZH] emo_cache load warn: {e}")

        # Build cache once using CLAP on CPU, then immediately free CLAP from RAM
        t0 = time.time()
        from transformers import ClapModel, ClapProcessor

        processor = ClapProcessor.from_pretrained(str(BV2_CLAP_DIR))
        clap = ClapModel.from_pretrained(str(BV2_CLAP_DIR))
        clap.eval()
        presets = {
            "Happy": "Happy",
            "Neutral": "Neutral",
            "Gentle": "Gentle and warm",
            "Lively": "Lively and cheerful",
        }
        cache_dict: dict[str, list[float]] = {}
        out_tensors: dict[str, torch.Tensor] = {}
        with torch.no_grad():
            for name, prompt in presets.items():
                inputs = processor(text=prompt, return_tensors="pt")
                emb = clap.get_text_features(**inputs)
                if hasattr(emb, "pooler_output"):
                    emb = emb.pooler_output
                elif not isinstance(emb, torch.Tensor):
                    emb = emb[0]
                vec = emb.float().squeeze(0).cpu()
                cache_dict[name] = vec.tolist()
                out_tensors[name] = vec
        del clap, processor
        try:
            BV2_EMO_CACHE_PATH.write_text(json.dumps(cache_dict), encoding="utf-8")
            self.log(f"[BV2-ZH] Built & saved CLAP emotion cache in {time.time() - t0:.2f}s (CLAP freed!)")
        except Exception as e:
            self.log(f"[BV2-ZH] emo_cache save warn: {e}")
        return out_tensors

    def _ensure_bert_loaded(self) -> None:
        if self._bert_model is not None:
            # If offloaded to CPU while idle, pull back to CUDA fp16 if plenty of VRAM is free
            if self._bert_device == "cpu" and torch.cuda.is_available():
                try:
                    free_b, _ = torch.cuda.mem_get_info()
                    if free_b / (1024 ** 3) >= 3.1:
                        self._bert_model = self._bert_model.to(device="cuda", dtype=torch.float16)
                        self._bert_device = "cuda"
                        self.log("[BV2-ZH] Pulled MegatronBert back to CUDA fp16")
                except Exception:
                    pass
            return
        t0 = time.time()
        from transformers import BertTokenizer, MegatronBertModel

        self._bert_tokenizer = BertTokenizer.from_pretrained(str(BV2_BERT_DIR))

        # Check free VRAM to decide GPU fp16 (~2.5 GB) vs CPU (~0 GB VRAM)
        use_cuda = False
        if torch.cuda.is_available():
            try:
                free_b, _ = torch.cuda.mem_get_info()
                free_gb = free_b / (1024 ** 3)
                if free_gb >= 3.0:
                    use_cuda = True
                self.log(f"[BV2-ZH] CUDA free VRAM={free_gb:.2f} GB -> MegatronBert on {'CUDA fp16' if use_cuda else 'CPU'}")
            except Exception:
                use_cuda = False

        if use_cuda:
            try:
                self._bert_model = MegatronBertModel.from_pretrained(
                    str(BV2_BERT_DIR), dtype=torch.float16
                ).to("cuda")
                self._bert_model.eval()
                self._bert_device = "cuda"
                self.log(f"[BV2-ZH] Loaded MegatronBert-1.3B (CUDA fp16) in {time.time() - t0:.2f}s")
                return
            except Exception as e:
                self.log(f"[BV2-ZH] CUDA fp16 load fallback to CPU: {e}")
                torch.cuda.empty_cache()

        self._bert_model = MegatronBertModel.from_pretrained(str(BV2_BERT_DIR))
        self._bert_model.eval()
        self._bert_device = "cpu"
        self.log(f"[BV2-ZH] Loaded MegatronBert-1.3B (CPU) in {time.time() - t0:.2f}s")

    def _get_bert_feature(self, norm_text: str, word2ph: list[int]) -> torch.Tensor:
        self._ensure_bert_loaded()
        self._bert_last_used = time.time()
        with torch.no_grad():
            inputs = self._bert_tokenizer(norm_text, return_tensors="pt")
            inputs = {k: v.to(self._bert_device) for k, v in inputs.items()}
            # If running on CPU after CUDA fp16 offload, ensure fp32 weights for CPU ops
            if self._bert_device == "cpu" and next(self._bert_model.parameters()).dtype == torch.float16:
                self._bert_model = self._bert_model.float()
            res = self._bert_model(**inputs, output_hidden_states=True)
            hidden = res["hidden_states"][-3][0]  # [seq_len, 2048]
            hidden = torch.nn.functional.normalize(hidden, dim=0).float().cpu()

        # Align token count with word2ph safely even if a rare punctuation tokenizes unusually
        seq_len = hidden.shape[0]
        if seq_len != len(word2ph):
            # Re-align by resizing via nearest index
            idx = torch.linspace(0, max(0, seq_len - 1), steps=len(word2ph)).long()
            hidden = hidden[idx]

        phone_level = [hidden[i].repeat(word2ph[i], 1) for i in range(len(word2ph))]
        return torch.cat(phone_level, dim=0).T  # [2048, n_phones]

    def get_curated_list(self) -> list[dict]:
        out: list[dict] = []
        for key, label in BV2_CURATED_NAMES:
            if key in self.spk2id:
                lid = int(self.spk2id[key])
                out.append(
                    {
                        "id": BV2_SID_OFFSET + lid,
                        "name": f"{key.replace('_ZH', '')} · 44K超清中文",
                        "alias": label,
                        "hd_zh": True,
                    }
                )
        return out

    def search_speakers(self, query: str, limit: int = 80) -> list[dict]:
        q = (query or "").strip()
        if not q:
            return self.get_curated_list()[:limit]
        ql = q.lower()
        out: list[dict] = []
        for lid in range(self.n_speakers):
            raw_name = self.id2spk.get(lid, "")
            clean = raw_name.replace("_ZH", "")
            if ql in clean.lower() or ql in raw_name.lower() or ql in ("44k", "超清", "高清", "原神", "星铁", "中文"):
                out.append(
                    {
                        "id": BV2_SID_OFFSET + lid,
                        "name": f"{clean} · 44K超清中文",
                        "hd_zh": True,
                    }
                )
                if len(out) >= limit:
                    break
        return out

    def synthesize(
        self,
        text: str,
        local_sid: int = 13,  # default: 芙宁娜_ZH
        speed: float = 1.0,
        sdp_ratio: float = 0.25,
        noise_scale: float = 0.55,
        noise_scale_w: float = 0.75,
        sample_rate: int = 24000,
        emotion: str = "Happy",
    ) -> tuple[bytes, str, float]:
        t0 = time.time()
        lid = max(0, min(self.n_speakers - 1, int(local_sid)))
        spk_raw = self.id2spk.get(lid, f"BV2#{lid}")
        spk_clean = spk_raw.replace("_ZH", "")

        norm_text = bv2_zh_normalize(text)
        if not norm_text:
            return b"", f"[44K-ZH]{spk_clean}", 0.0

        kept_text, phones, tones, word2ph = bv2_zh_g2p(norm_text)
        if len(phones) < 3:
            return b"", f"[44K-ZH]{spk_clean}", 0.0

        phone_ids, tone_ids, lang_ids = bv2_cleaned_to_seq(phones, tones, "ZH")
        if self.hps.data["add_blank"]:
            phone_ids = bv2_commons.intersperse(phone_ids, 0)
            tone_ids = bv2_commons.intersperse(tone_ids, 0)
            lang_ids = bv2_commons.intersperse(lang_ids, 0)
            word2ph = [w * 2 for w in word2ph]
            word2ph[0] += 1

        length_scale = 1.0 / max(0.65, min(1.55, float(speed)))
        length_scale = max(0.65, min(1.5, length_scale))

        emo_vec = self.emo_vectors.get(emotion, self.emo_vectors.get("Happy"))
        if emo_vec is None:
            emo_vec = torch.zeros(512, dtype=torch.float32)

        with self.lock:
            bert = self._get_bert_feature(kept_text, word2ph)
            x_tst = torch.LongTensor(phone_ids).unsqueeze(0).to(self.device)
            t_tst = torch.LongTensor(tone_ids).unsqueeze(0).to(self.device)
            l_tst = torch.LongTensor(lang_ids).unsqueeze(0).to(self.device)
            b_tst = bert.unsqueeze(0).to(self.device)
            x_len = torch.LongTensor([len(phone_ids)]).to(self.device)
            sid_t = torch.LongTensor([lid]).to(self.device)
            emo_t = emo_vec.unsqueeze(0).to(self.device)

            with torch.inference_mode():
                audio = (
                    self.net_g.infer(
                        x_tst,
                        x_len,
                        sid_t,
                        t_tst,
                        l_tst,
                        b_tst,
                        emo_t,
                        sdp_ratio=float(sdp_ratio),
                        noise_scale=float(noise_scale),
                        noise_scale_w=float(noise_scale_w),
                        length_scale=float(length_scale),
                    )[0][0, 0]
                    .data.cpu()
                    .float()
                    .numpy()
                )

        if audio.size == 0:
            return b"", f"[44K-ZH]{spk_clean}", (time.time() - t0) * 1000.0

        # Trim leading/trailing silence (keep 25ms natural air)
        abs_a = np.abs(audio)
        peak = float(np.max(abs_a))
        if peak > 1e-4:
            thresh = max(0.006, peak * 0.012)
            idx = np.where(abs_a > thresh)[0]
            if idx.size > 0:
                margin = int(self.native_sr * 0.025)
                s0 = max(0, int(idx[0]) - margin)
                s1 = min(audio.size, int(idx[-1]) + margin)
                audio = audio[s0:s1]

        # Resample 44100 Hz -> target sample_rate (24000 Hz or native 44100 Hz)
        target_sr = int(sample_rate) if sample_rate else self.native_sr
        if target_sr != self.native_sr:
            g = math.gcd(target_sr, self.native_sr)
            audio = resample_poly(audio, target_sr // g, self.native_sr // g).astype(np.float32)

        audio = _clean_hd_audio(audio, sr=target_sr)

        cur_peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if cur_peak > 1e-4:
            audio = audio * (0.86 / cur_peak)

        pcm = np.clip(audio * 32767.0, -32767.0, 32767.0).astype(np.int16).tobytes()
        elapsed_ms = (time.time() - t0) * 1000.0
        return pcm, f"[44K-ZH]{spk_clean}", elapsed_ms
