from unicodedata import name, normalize

_KATAKANA_TO_HIRAGANA = str.maketrans({
    codepoint: codepoint - 0x60
    for codepoint in (*range(0x30A1, 0x30F7), 0x30FD, 0x30FE)
})
_KANA_MARKS = frozenset("ーゝゞヽヾ\u3099\u309a")


def spelling_key(text: str) -> str:
    return normalize("NFKC", text)


def hiragana(text: str) -> str:
    return spelling_key(text).translate(_KATAKANA_TO_HIRAGANA)


def is_kanji(character: str) -> bool:
    return name(character, "").startswith(("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-"))


def is_kana_letter(character: str) -> bool:
    return name(character, "").startswith(("HIRAGANA LETTER ", "KATAKANA LETTER "))


def is_kana(text: str) -> bool:
    return any(is_kana_letter(c) for c in text) and all(
        is_kana_letter(c) or c in _KANA_MARKS for c in text
    )


def kana_reading(text: str) -> str | None:
    reading = hiragana(text)
    return reading if is_kana(reading) else None
