import os
import re

import cn2an
from pypinyin import Style, lazy_pinyin

from .symbols import punctuation
from .tone_sandhi import ToneSandhi

current_file_path = os.path.dirname(__file__)
pinyin_to_symbol_map = {
    line.split("\t")[0]: line.strip().split("\t")[1]
    for line in open(os.path.join(current_file_path, "opencpop-strict.txt"), encoding="utf-8").readlines()
    if "\t" in line
}

try:
    import jieba_fast.posseg as psg
except ImportError:
    import jieba.posseg as psg

rep_map = {
    "：": ",",
    "；": ",",
    "，": ",",
    "。": ".",
    "！": "!",
    "？": "?",
    "\n": ".",
    "·": ",",
    "、": ",",
    "...": "…",
    "$": ".",
    "“": "'",
    "”": "'",
    '"': "'",
    "‘": "'",
    "’": "'",
    "（": ",",
    "）": ",",
    "(": ",",
    ")": ",",
    "《": "'",
    "》": "'",
    "【": ",",
    "】": ",",
    "[": ",",
    "]": ",",
    "—": "-",
    "～": "-",
    "~": "-",
    "「": "'",
    "」": "'",
}

# Common conversational tech/product terms spoken smoothly in Chinese
# Note: use (?<![A-Za-z0-9]) instead of \b because Python \b treats Hanzi as \w
_TERM_MAP = [
    (r"(?i)(?<![A-Za-z])deepseek(?![A-Za-z])", "迪普西克"),
    (r"(?i)(?<![A-Za-z])gemini(?![A-Za-z])", "杰米尼"),
    (r"(?i)(?<![A-Za-z])github(?![A-Za-z])", "给特哈布"),
    (r"(?i)(?<![A-Za-z])bert[-\s]?vits2?(?![A-Za-z0-9])", "高清语音引擎"),
    (r"(?i)(?<![A-Za-z])vits(?![A-Za-z])", "语音模型"),
    (r"(?i)(?<![A-Za-z])tts(?![A-Za-z])", "语音合成"),
    (r"(?i)(?<![A-Za-z])qq(?![A-Za-z])", "扣扣"),
    (r"(?i)(?<![A-Za-z0-9])s6(?![A-Za-z0-9])", "艾斯六"),
    (r"(?i)in糖", "因糖"),
    (r"(?i)(?<![A-Za-z0-9])44k(?![A-Za-z0-9])", "四十四千赫"),
    (r"(?i)(?<![A-Za-z])hd(?![A-Za-z])", "高清"),
    (r"(?i)(?<![A-Za-z])ui(?![A-Za-z])", "界面"),
    (r"(?i)(?<![A-Za-z])ai(?![A-Za-z])", "人工智能"),
    (r"(?i)(?<![A-Za-z])ok(?![A-Za-z])", "好的"),
    (r"(?i)(?<![A-Za-z])gpu(?![A-Za-z])", "显卡"),
    (r"(?i)(?<![A-Za-z])cpu(?![A-Za-z])", "处理器"),
    (r"(?i)(?<![A-Za-z])zip(?![A-Za-z])", "压缩包"),
    (r"(?i)(?<![A-Za-z])wav(?![A-Za-z])", "音频"),
    (r"(?i)(?<![A-Za-z])pc(?![A-Za-z])", "电脑"),
    (r"(?i)(?<![A-Za-z])app(?![A-Za-z])", "软件"),
    (r"(?i)(?<![A-Za-z])qr(?![A-Za-z])", "二维码"),
]

_CHAR_NORM = {
    "嗯": "恩",
    "呣": "母",
    "唔": "呜",
    "吖": "啊",
    "欸": "诶",
    "咧": "列",
    "咯": "洛",
    "嘞": "勒",
    "呗": "倍",
    "哒": "达",
    "喵": "妙",
    "咩": "灭",
    "哇": "娃",
    "哦": "喔",
    "嗨": "海",
    "哈": "哈",
}

tone_modifier = ToneSandhi()


def _safe_cn2an(text: str) -> str:
    # Convert percentages like 95% -> 百分之九十五
    def _pct(m):
        try:
            return "百分之" + cn2an.an2cn(m.group(1))
        except Exception:
            return m.group(1)

    text = re.sub(r"(\d+(?:\.\d+)?)%", _pct, text)

    def _num(m):
        raw = m.group(0)
        try:
            if "." in raw:
                a, b = raw.split(".", 1)
                digits = "零一二三四五六七八九"
                return cn2an.an2cn(a) + "点" + "".join(digits[int(ch)] for ch in b)
            if len(raw) >= 6:
                digits = "零一二三四五六七八九"
                return "".join(digits[int(ch)] for ch in raw)
            return cn2an.an2cn(raw)
        except Exception:
            return raw

    return re.sub(r"\d+(?:\.\d+)?", _num, text)


def replace_punctuation(text: str) -> str:
    for k, v in _CHAR_NORM.items():
        if k in text:
            text = text.replace(k, v)
    pattern = re.compile("|".join(re.escape(p) for p in rep_map.keys()))
    replaced_text = pattern.sub(lambda x: rep_map[x.group()], text)
    # Keep only Chinese characters and supported Bert-VITS2 punctuation
    replaced_text = re.sub(
        r"[^\u4e00-\u9fa5" + "".join(re.escape(p) for p in punctuation) + r"]+",
        "",
        replaced_text,
    )
    # Collapse repeated punctuation
    replaced_text = re.sub(r"([,\.!\?…'\-])\1+", r"\1", replaced_text)
    replaced_text = replaced_text.strip(",'-")
    if replaced_text and replaced_text[-1] not in punctuation:
        replaced_text += "."
    return replaced_text


def text_normalize(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    for pat, repl in _TERM_MAP:
        text = re.sub(pat, repl, text)
    text = _safe_cn2an(text)
    text = replace_punctuation(text)
    return text


def _g2p(segments: list[str]):
    phones_list: list[str] = []
    tones_list: list[int] = []
    word2ph: list[int] = []
    kept_chars: list[str] = []

    for seg in segments:
        seg = re.sub(r"[a-zA-Z]+", "", seg)
        if not seg:
            continue
        seg_cut = psg.lcut(seg)
        seg_cut = tone_modifier.pre_merge_for_modify(seg_cut)
        initials: list[str] = []
        finals: list[str] = []
        chars: list[str] = []

        for word, pos in seg_cut:
            if pos == "eng" or not word:
                continue
            sub_initials = lazy_pinyin(word, neutral_tone_with_five=True, style=Style.INITIALS)
            sub_finals = lazy_pinyin(word, neutral_tone_with_five=True, style=Style.FINALS_TONE3)
            if len(sub_initials) != len(word) or len(sub_finals) != len(word):
                # Fallback char-by-char to preserve exact 1-to-1 alignment
                sub_initials = [lazy_pinyin(ch, neutral_tone_with_five=True, style=Style.INITIALS)[0] for ch in word]
                sub_finals = [lazy_pinyin(ch, neutral_tone_with_five=True, style=Style.FINALS_TONE3)[0] for ch in word]
            try:
                sub_finals = tone_modifier.modified_tone(word, pos, sub_finals)
            except Exception:
                pass
            initials.extend(sub_initials)
            finals.extend(sub_finals)
            chars.extend(list(word))

        for ch, c, v in zip(chars, initials, finals):
            if c == v:
                if c in punctuation:
                    phone = [c]
                    tone = "0"
                else:
                    continue
                word2ph.append(1)
                kept_chars.append(ch)
                phones_list += phone
                tones_list += [int(tone)]
                continue

            if not v or v[-1] not in "12345":
                # Fallback for rare char without tone
                phone = ["SP"]
                tone = "0"
                word2ph.append(1)
                kept_chars.append(ch)
                phones_list += phone
                tones_list += [0]
                continue

            v_without_tone = v[:-1]
            tone = v[-1]
            pinyin = c + v_without_tone

            if c:
                v_rep_map = {"uei": "ui", "iou": "iu", "uen": "un"}
                if v_without_tone in v_rep_map:
                    pinyin = c + v_rep_map[v_without_tone]
            else:
                pinyin_rep_map = {"ing": "ying", "i": "yi", "in": "yin", "u": "wu"}
                if pinyin in pinyin_rep_map:
                    pinyin = pinyin_rep_map[pinyin]
                elif pinyin:
                    single_rep_map = {"v": "yu", "e": "e", "i": "y", "u": "w"}
                    if pinyin[0] in single_rep_map:
                        pinyin = single_rep_map[pinyin[0]] + pinyin[1:]

            if pinyin not in pinyin_to_symbol_map:
                # Safe fallback for rare syllable (e.g. "hm", "n", "ng", "lo")
                fallback_map = {
                    "hm": "hen",
                    "hng": "heng",
                    "n": "en",
                    "ng": "eng",
                    "m": "mu",
                    "lo": "luo",
                    "yo": "you",
                    "ei": "ei",
                    "o": "o",
                    "e": "e",
                    "dia": "da",
                    "tei": "te",
                    "nou": "nu",
                    "den": "de",
                    "kei": "ke",
                    "shei": "shui",
                }
                pinyin = fallback_map.get(pinyin, "")

            if pinyin in pinyin_to_symbol_map:
                phone = pinyin_to_symbol_map[pinyin].split(" ")
            else:
                phone = ["SP"]
                tone = "0"

            word2ph.append(len(phone))
            kept_chars.append(ch)
            phones_list += phone
            tones_list += [int(tone)] * len(phone)

    return "".join(kept_chars), phones_list, tones_list, word2ph


def g2p(text: str):
    pattern = r"(?<=[{0}])\s*".format("".join(re.escape(p) for p in punctuation))
    sentences = [i for i in re.split(pattern, text) if i.strip() != ""]
    norm_kept, phones, tones, word2ph = _g2p(sentences)
    phones = ["_"] + phones + ["_"]
    tones = [0] + tones + [0]
    word2ph = [1] + word2ph + [1]
    return norm_kept, phones, tones, word2ph
