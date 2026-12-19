"""Script transliteration to Latin for name matching (stdlib only; approximate, matching-oriented).

Scripts: Arabic/Persian/Urdu (consonantal, short vowels usually absent), Hebrew, Indic abugidas (Devanagari,
Bengali, Gurmukhi, Gujarati, Oriya, Tamil, Telugu, Kannada, Malayalam via their parallel Unicode layout),
Hiragana/Katakana (Hepburn-like), Hangul (Revised Romanization, algorithmic) and Chinese (a built-in table of
very common surname/given-name characters; install `pypinyin` for full coverage, used automatically).
These are lossy by nature: names are matched on the *result* with fuzzy and phonetic similarity, so the goal is
a stable, phonetically sensible Latin skeleton, not a standards-compliant romanisation.
"""
from __future__ import annotations

_AR = {"ا": "a", "أ": "a", "إ": "i", "آ": "a", "ء": "", "ئ": "i", "ؤ": "u", "ب": "b", "ت": "t", "ث": "th",
       "ج": "j", "ح": "h", "خ": "kh", "د": "d", "ذ": "dh", "ر": "r", "ز": "z", "س": "s", "ش": "sh", "ص": "s",
       "ض": "d", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "q", "ك": "k", "ک": "k", "ل": "l",
       "م": "m", "ن": "n", "ه": "h", "ہ": "h", "ة": "a", "و": "u", "ي": "i", "ى": "a", "ی": "i", "پ": "p",
       "چ": "ch", "ژ": "zh", "گ": "g", "ڤ": "v", "ٹ": "t", "ڈ": "d", "ڑ": "r", "ں": "n", "ے": "e", "ھ": "h",
       "ـ": "", "\u064b": "", "\u064c": "", "\u064d": "", "\u064e": "a", "\u064f": "u", "\u0650": "i",
       "\u0651": "", "\u0652": "", "\u0670": "a"}
_HE = {"א": "a", "ב": "b", "ג": "g", "ד": "d", "ה": "h", "ו": "v", "ז": "z", "ח": "kh", "ט": "t", "י": "y",
       "כ": "k", "ך": "kh", "ל": "l", "מ": "m", "ם": "m", "נ": "n", "ן": "n", "ס": "s", "ע": "a", "פ": "p",
       "ף": "f", "צ": "ts", "ץ": "ts", "ק": "k", "ר": "r", "ש": "sh", "ת": "t"}

# Indic: block base -> consonants by the standard 0x15..0x39 layout offsets (ISCII order shared across blocks).
_INDIC_BASES = {0x0900: "dev", 0x0980: "ben", 0x0A00: "pan", 0x0A80: "guj", 0x0B00: "ori", 0x0B80: "tam",
                0x0C00: "tel", 0x0C80: "kan", 0x0D00: "mal"}
_CONS = {0x15: "k", 0x16: "kh", 0x17: "g", 0x18: "gh", 0x19: "n", 0x1A: "ch", 0x1B: "chh", 0x1C: "j", 0x1D: "jh",
         0x1E: "n", 0x1F: "t", 0x20: "th", 0x21: "d", 0x22: "dh", 0x23: "n", 0x24: "t", 0x25: "th", 0x26: "d",
         0x27: "dh", 0x28: "n", 0x2A: "p", 0x2B: "ph", 0x2C: "b", 0x2D: "bh", 0x2E: "m", 0x2F: "y", 0x30: "r",
         0x32: "l", 0x33: "l", 0x35: "v", 0x36: "sh", 0x37: "sh", 0x38: "s", 0x39: "h"}
_VOW_IND = {0x05: "a", 0x06: "a", 0x07: "i", 0x08: "i", 0x09: "u", 0x0A: "u", 0x0B: "ri", 0x0F: "e", 0x10: "ai",
            0x13: "o", 0x14: "au", 0x0E: "e", 0x12: "o"}
_SIGN = {0x3E: "a", 0x3F: "i", 0x40: "i", 0x41: "u", 0x42: "u", 0x43: "ri", 0x47: "e", 0x48: "ai", 0x4B: "o",
         0x4C: "au", 0x46: "e", 0x4A: "o"}

_KANA = {}
for _k, _v in {"あ": "a", "い": "i", "う": "u", "え": "e", "お": "o", "か": "ka", "き": "ki", "く": "ku", "け": "ke",
               "こ": "ko", "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so", "た": "ta", "ち": "chi",
               "つ": "tsu", "て": "te", "と": "to", "な": "na", "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no",
               "は": "ha", "ひ": "hi", "ふ": "fu", "へ": "he", "ほ": "ho", "ま": "ma", "み": "mi", "む": "mu",
               "め": "me", "も": "mo", "や": "ya", "ゆ": "yu", "よ": "yo", "ら": "ra", "り": "ri", "る": "ru",
               "れ": "re", "ろ": "ro", "わ": "wa", "を": "o", "ん": "n", "が": "ga", "ぎ": "gi", "ぐ": "gu",
               "げ": "ge", "ご": "go", "ざ": "za", "じ": "ji", "ず": "zu", "ぜ": "ze", "ぞ": "zo", "だ": "da",
               "で": "de", "ど": "do", "ば": "ba", "び": "bi", "ぶ": "bu", "べ": "be", "ぼ": "bo", "ぱ": "pa",
               "ぴ": "pi", "ぷ": "pu", "ぺ": "pe", "ぽ": "po", "っ": "", "ー": ""}.items():
    _KANA[_k] = _v
    _KANA[chr(ord(_k) + 0x60) if "ぁ" <= _k <= "ゖ" else _k] = _v        # katakana = hiragana + 0x60
_SMALL = {"ゃ": "ya", "ゅ": "yu", "ょ": "yo"}

_L = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
_V = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi", "yu",
      "eu", "ui", "i"]
_T = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p", "t", "t", "ng",
      "t", "t", "k", "t", "p", "t"]

_ZH = {"王": "wang", "李": "li", "张": "zhang", "張": "zhang", "刘": "liu", "劉": "liu", "陈": "chen", "陳": "chen",
       "杨": "yang", "楊": "yang", "黄": "huang", "黃": "huang", "赵": "zhao", "趙": "zhao", "吴": "wu", "吳": "wu",
       "周": "zhou", "徐": "xu", "孙": "sun", "孫": "sun", "马": "ma", "馬": "ma", "朱": "zhu", "胡": "hu",
       "郭": "guo", "何": "he", "高": "gao", "林": "lin", "罗": "luo", "羅": "luo", "郑": "zheng", "鄭": "zheng",
       "梁": "liang", "谢": "xie", "謝": "xie", "宋": "song", "唐": "tang", "许": "xu", "許": "xu", "韩": "han",
       "韓": "han", "冯": "feng", "馮": "feng", "邓": "deng", "鄧": "deng", "曹": "cao", "彭": "peng", "曾": "zeng",
       "萧": "xiao", "蕭": "xiao", "田": "tian", "董": "dong", "潘": "pan", "袁": "yuan", "蔡": "cai", "蒋": "jiang",
       "余": "yu", "于": "yu", "杜": "du", "叶": "ye", "葉": "ye", "程": "cheng", "魏": "wei", "苏": "su",
       "蘇": "su", "吕": "lyu", "呂": "lyu", "丁": "ding", "任": "ren", "沈": "shen", "姚": "yao", "卢": "lu",
       "盧": "lu", "姜": "jiang", "崔": "cui", "钟": "zhong", "鍾": "zhong", "谭": "tan", "陆": "lu", "陸": "lu",
       "汪": "wang", "范": "fan", "金": "jin", "石": "shi", "廖": "liao", "贾": "jia", "夏": "xia", "韦": "wei",
       "付": "fu", "方": "fang", "白": "bai", "邹": "zou", "孟": "meng", "熊": "xiong", "秦": "qin", "邱": "qiu",
       "江": "jiang", "尹": "yin", "薛": "xue", "闫": "yan", "段": "duan", "雷": "lei", "侯": "hou", "龙": "long",
       "龍": "long", "史": "shi", "陶": "tao", "黎": "li", "贺": "he", "顾": "gu", "毛": "mao", "郝": "hao",
       "龚": "gong", "邵": "shao", "万": "wan", "錢": "qian", "钱": "qian", "严": "yan", "覃": "qin", "武": "wu",
       "戴": "dai", "莫": "mo", "孔": "kong", "向": "xiang", "汤": "tang", "习": "xi", "近": "jin", "平": "ping",
       "明": "ming", "华": "hua", "華": "hua", "伟": "wei", "偉": "wei", "芳": "fang", "娜": "na", "敏": "min",
       "静": "jing", "靜": "jing", "丽": "li", "麗": "li", "强": "qiang", "強": "qiang", "磊": "lei", "军": "jun",
       "洋": "yang", "勇": "yong", "艳": "yan", "杰": "jie", "傑": "jie", "娟": "juan", "涛": "tao", "濤": "tao",
       "超": "chao", "霞": "xia", "平": "ping", "刚": "gang", "剛": "gang", "桂": "gui", "英": "ying", "文": "wen",
       "国": "guo", "國": "guo", "建": "jian", "志": "zhi", "海": "hai", "红": "hong", "紅": "hong", "玉": "yu",
       "兰": "lan", "蘭": "lan", "秀": "xiu", "云": "yun", "雲": "yun", "光": "guang", "民": "min", "德": "de",
       "福": "fu", "永": "yong", "小": "xiao", "大": "da", "东": "dong", "東": "dong", "南": "nan", "北": "bei",
       "中": "zhong", "山": "shan", "川": "chuan", "仁": "ren", "义": "yi", "義": "yi", "礼": "li", "禮": "li",
       "智": "zhi", "信": "xin", "俊": "jun", "宇": "yu", "浩": "hao", "晨": "chen", "雨": "yu", "子": "zi",
       "轩": "xuan", "軒": "xuan", "佳": "jia", "欣": "xin", "梅": "mei", "春": "chun", "秋": "qiu", "冬": "dong"}


def _arabic(c: str) -> str | None:
    return _AR.get(c)


def _indic(c: str, nxt: str, state: dict) -> str | None:
    o = ord(c)
    base = o & ~0x7F
    if base not in _INDIC_BASES:
        return None
    off = o - base
    if off in _CONS:
        # consonant: emit with inherent 'a' unless followed by virama or a vowel sign; word-final schwa deleted
        n = ord(nxt) - base if nxt and (ord(nxt) & ~0x7F) == base else -1
        has_dep = n in _SIGN or n == 0x4D
        end = not nxt or not ((ord(nxt) & ~0x7F) == base)
        return _CONS[off] + ("" if has_dep or end else "a")
    if off in _VOW_IND:
        return _VOW_IND[off]
    if off in _SIGN:
        return _SIGN[off]
    if off in (0x4D, 0x01, 0x02, 0x03, 0x3C):
        return "n" if off in (0x01, 0x02) else ""
    return None


def _hangul(c: str) -> str | None:
    o = ord(c) - 0xAC00
    if not 0 <= o < 11172:
        return None
    return _L[o // 588] + _V[(o % 588) // 28] + _T[o % 28]


_pinyin = None


def _zh(c: str) -> str | None:
    global _pinyin
    if c in _ZH:
        return _ZH[c]
    if "\u4e00" <= c <= "\u9fff":
        if _pinyin is None:
            try:
                from pypinyin import lazy_pinyin
                _pinyin = lambda ch: lazy_pinyin(ch)[0]          # noqa: E731
            except Exception:                                    # noqa: BLE001 - optional dependency
                _pinyin = False
        return _pinyin(c) if _pinyin else None
    return None


def transliterate_script(s: str) -> str:
    """Latin skeleton for Arabic, Hebrew, Indic, Kana, Hangul and (table-covered) Han characters; other
    characters pass through unchanged. Words are separated by the original whitespace."""
    import re
    s = re.sub(r"(^|\s)ال(?=\S)", r"\1ال ", s)        # attached definite article -> own token
    out: list[str] = []
    n = len(s)
    for i, c in enumerate(s):
        nxt = s[i + 1] if i + 1 < n else ""
        o = ord(c)
        r: str | None = None
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F:
            r = _arabic(c)
        elif 0x0590 <= o <= 0x05FF:
            r = _HE.get(c)
        elif 0x0900 <= o <= 0x0DFF:
            r = _indic(c, nxt, {})
        elif 0x3040 <= o <= 0x30FF:
            r = _SMALL.get(c)
            if r is not None and out:
                out[-1] = out[-1][:-1] if out[-1].endswith(("i",)) else out[-1]
                if out and out[-1] in ("sh", "ch", "j"):
                    r = r[1:]
                elif out and out[-1] and not out[-1].endswith("y"):
                    pass
            if r is None:
                r = _KANA.get(c)
        elif 0xAC00 <= o <= 0xD7A3:
            r = _hangul(c)
            if r is not None and nxt and 0xAC00 <= ord(nxt) <= 0xD7A3:
                r += " "
        elif 0x4E00 <= o <= 0x9FFF:
            r = _zh(c)
            if r is not None and not (i and 0x4E00 <= ord(s[i - 1]) <= 0x9FFF):
                r = r + " "                      # surname | given name (given-name characters stay glued)
        out.append(c if r is None else r)
    return "".join(out)
