from collections.abc import Iterable
from dataclasses import dataclass
from importlib.metadata import version
from itertools import takewhile
from typing import Literal

from sudachipy import Dictionary, Morpheme, SplitMode, Tokenizer

from gokiburi.japanese import hiragana, is_kana, is_kana_letter, is_kanji, kana_reading, spelling_key
from gokiburi.kana_baseline import BASELINE_VERSION, FAMILIAR_KANA_BY_POS
from gokiburi.knowledge import KnowledgeItem, KnowledgeProfile

ANALYZER_POLICY_VERSION = 1
VocabularyStatus = Literal["familiar", "assumed_familiar", "unfamiliar"]
_GRAMMAR_POS = frozenset({"助詞", "助動詞", "空白"})
_SYMBOL_POS = frozenset({"記号", "補助記号"})


@dataclass(frozen=True, slots=True)
class Coverage:
    familiar: int
    total: int

    @property
    def unfamiliar(self) -> int:
        return self.total - self.familiar

    @property
    def familiar_percent(self) -> float | None:
        return 100 * self.familiar / self.total if self.total else None

    def within_unfamiliar_limit(self, percent: int) -> bool:
        """Use counts directly so display rounding cannot change acceptance."""
        return 100 * self.unfamiliar <= percent * self.total


@dataclass(frozen=True, slots=True)
class ReadingSegment:
    id: str
    surface: str
    kanji_count: int
    unfamiliar_kanji: tuple[str, ...]
    dictionary_form: str | None = None
    reading: str | None = None
    vocabulary: VocabularyStatus | None = None
    subject_id: int | None = None
    recently_learned: bool = False
    problematic: bool = False


@dataclass(frozen=True, slots=True)
class AnalyzedBlock:
    index: int
    segments: tuple[ReadingSegment, ...]


@dataclass(frozen=True, slots=True)
class ReadingAnalysis:
    blocks: tuple[AnalyzedBlock, ...]
    vocabulary: Coverage
    kanji: Coverage
    assumed_familiar_vocabulary: int
    split_mode: str
    sudachipy_version: str
    dictionary_version: str
    analyzer_policy_version: int = ANALYZER_POLICY_VERSION
    baseline_version: int = BASELINE_VERSION


class TextAnalyzer:
    def __init__(self, split_mode: SplitMode = SplitMode.C):
        self._split_mode = split_mode
        self._dictionary = Dictionary(dict="core")
        self._sudachipy_version = version("SudachiPy")
        self._dictionary_version = version("sudachidict-core")

    def analyze(self, blocks: Iterable[str], profile: KnowledgeProfile) -> ReadingAnalysis:
        tokenizer = self._dictionary.create(self._split_mode)
        analyzed = tuple(
            self._analyze_block(index, text, tokenizer, profile)
            for index, text in enumerate(blocks)
        )
        vocabulary_total = familiar = assumed = kanji_total = unfamiliar_kanji = 0
        for block in analyzed:
            for segment in block.segments:
                vocabulary_total += segment.vocabulary is not None
                familiar += segment.vocabulary == "familiar"
                assumed += segment.vocabulary == "assumed_familiar"
                kanji_total += segment.kanji_count
                unfamiliar_kanji += len(segment.unfamiliar_kanji)

        return ReadingAnalysis(
            blocks=analyzed,
            vocabulary=Coverage(familiar + assumed, vocabulary_total),
            kanji=Coverage(kanji_total - unfamiliar_kanji, kanji_total),
            assumed_familiar_vocabulary=assumed,
            split_mode=str(self._split_mode).rsplit(".", 1)[-1],
            sudachipy_version=self._sudachipy_version,
            dictionary_version=self._dictionary_version,
        )

    def _analyze_block(
        self, index: int, text: str, tokenizer: Tokenizer, profile: KnowledgeProfile
    ) -> AnalyzedBlock:
        segments: list[ReadingSegment] = []

        def append_segment(start: int, end: int, token: Morpheme | None = None) -> None:
            segment_id = f"{index}:{len(segments)}"
            segments.append(self._segment(text, start, end, segment_id, profile, token))

        cursor = 0
        for token in tokenizer.tokenize(text):
            start, end = token.begin(), token.end()
            # Normalization can expand one original character into multiple morphemes.
            if end <= start or end <= cursor:
                continue
            if start > cursor:
                append_segment(cursor, start)
            append_segment(max(cursor, start), end, token if start >= cursor else None)
            cursor = end
        if cursor < len(text):
            append_segment(cursor, len(text))
        return AnalyzedBlock(index, tuple(segments))

    def _segment(
        self, text: str, start: int, end: int, segment_id: str,
        profile: KnowledgeProfile, token: Morpheme | None,
    ) -> ReadingSegment:
        surface = text[start:end]
        kanji = _segment_kanji(text, start, end)
        unfamiliar_kanji = tuple(c for c in kanji if spelling_key(c) not in profile.known_kanji)
        lexical = token is not None and _is_vocabulary(token, surface)
        reading = None
        if token is not None and not token.is_oov() and (
            lexical or (kanji and token.part_of_speech()[0] not in _SYMBOL_POS)
        ):
            reading = kana_reading(token.reading_form())
        if token is None or not lexical:
            return ReadingSegment(segment_id, surface, len(kanji), unfamiliar_kanji, reading=reading)

        item = self._match_vocabulary(profile, token, reading)
        vocabulary: VocabularyStatus = "unfamiliar"
        if item is not None and item.learned:
            vocabulary = "familiar"
        elif (
            not token.is_oov()
            and is_kana(spelling_key(surface))
            and spelling_key(token.normalized_form()) in FAMILIAR_KANA_BY_POS.get(token.part_of_speech()[0], ())
        ):
            vocabulary = "assumed_familiar"

        return ReadingSegment(
            id=segment_id,
            surface=surface,
            kanji_count=len(kanji),
            unfamiliar_kanji=unfamiliar_kanji,
            dictionary_form=token.dictionary_form(),
            reading=reading,
            vocabulary=vocabulary,
            subject_id=item.subject.subject_id if item else None,
            recently_learned=item is not None and item.state == "recently_learned",
            problematic=item is not None and item.problematic,
        )

    def _match_vocabulary(
        self, profile: KnowledgeProfile, token: Morpheme, reading: str | None
    ) -> KnowledgeItem | None:
        lemma = spelling_key(token.dictionary_form())
        exact = profile.vocabulary_by_spelling.get(lemma, ())
        if token.is_oov():
            return exact[0] if len(exact) == 1 else None
        if reading is None:
            return None

        base_reading = self._base_reading(token, lemma, reading)
        if base_reading is None:
            return None
        reading_candidates = profile.vocabulary_by_reading.get(base_reading, ())
        if exact:
            matching = [item for item in reading_candidates if item in exact]
        else:
            normalized = spelling_key(token.normalized_form())
            pos = token.part_of_speech()[:2]
            matching = [
                item for item in reading_candidates
                if item.subject.characters is not None and any(
                    spelling_key(variant.normalized_form()) == normalized
                    and kana_reading(variant.reading_form()) == base_reading
                    and variant.part_of_speech()[:2] == pos
                    for variant in self._dictionary.lookup(spelling_key(item.subject.characters))
                )
            ]
        return matching[0] if len(matching) == 1 else None

    def _base_reading(self, token: Morpheme, lemma: str, reading: str) -> str | None:
        if lemma == spelling_key(token.surface()):
            return reading
        pos = token.part_of_speech()[:5]
        normalized = spelling_key(token.normalized_form())
        candidates = {
            candidate_reading
            for candidate in self._dictionary.lookup(lemma)
            if candidate.part_of_speech()[:5] == pos
            and spelling_key(candidate.dictionary_form()) == lemma
            and spelling_key(candidate.normalized_form()) == normalized
            and (candidate_reading := kana_reading(candidate.reading_form())) is not None
        }
        if len(candidates) == 1:
            return next(iter(candidates))

        contextual_stem = _kanji_reading_stem(token.surface(), reading)
        matching = [
            candidate for candidate in candidates
            if contextual_stem and _kanji_reading_stem(lemma, candidate) == contextual_stem
        ]
        return matching[0] if len(matching) == 1 else None


def _is_vocabulary(token: Morpheme, surface: str) -> bool:
    part_of_speech, subtype = token.part_of_speech()[:2]
    if part_of_speech in _GRAMMAR_POS or (part_of_speech, subtype) == ("名詞", "数詞"):
        return False
    if part_of_speech in _SYMBOL_POS and not token.is_oov():
        return False
    return any(is_kanji(c) or is_kana_letter(c) for c in spelling_key(surface))


def _segment_kanji(text: str, start: int, end: int) -> tuple[str, ...]:
    occurrences = []
    for index in range(start, end):
        character = text[index]
        if character == "々" and index:
            character = text[index - 1]
        if is_kanji(character):
            occurrences.append(character)
    return tuple(occurrences)


def _kanji_reading_stem(writing: str, reading: str) -> str | None:
    if not any(is_kanji(c) for c in writing):
        return None
    suffix = "".join(takewhile(lambda c: not is_kanji(c), reversed(hiragana(writing))))[::-1]
    if not suffix:
        return reading
    if is_kana(suffix) and reading.endswith(suffix):
        return reading.removesuffix(suffix)
    return None
