BASELINE_VERSION = 1

# Keys use Sudachi's normalized spelling and coarse part of speech. The analyzer
# applies these entries to kana spellings only.
FAMILIAR_KANA_BY_POS = {
    "代名詞": frozenset({"私", "貴方", "此れ", "其れ", "彼れ", "どれ", "此処", "そこ", "彼処", "どこ"}),
    "名詞": frozenset({"いつも", "こと", "皆"}),
    "副詞": frozenset({"直ぐ", "迚も", "もう", "未だ", "ゆっくり", "沢山"}),
    "接続詞": frozenset({"そして"}),
    "感動詞": frozenset({"今日は", "有り難う", "御早う"}),
    "形容詞": frozenset({"良い", "無い"}),
}
