import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sudachipy import SplitMode

from gokiburi.knowledge import AssignmentProgress, ReviewAnswers, SubjectProgress, build_profile
from gokiburi.text_analysis import Coverage, ReadingAnalysis, TextAnalyzer

SYNCED = datetime(2026, 1, 2, tzinfo=UTC)
CORPUS = json.loads((Path(__file__).parent / "fixtures/japanese_analysis.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def analyzer():
    return TextAnalyzer()


@pytest.fixture(scope="module")
def profile():
    established = AssignmentProgress(6, True)
    subjects = [
        SubjectProgress(index, "kanji", character, 1, assignment=established)
        for index, character in enumerate("本東京都国家公務員橋人", 1)
    ]
    vocabulary = [
        ("本", "ほん"), ("読む", "よむ"), ("東京", "とうきょう"), ("都", "と"),
        ("行く", "いく"), ("国家", "こっか"), ("公務", "こうむ"), ("員", "いん"),
        ("公務員", "こうむいん"), ("橋", "はし"), ("見る", "みる"), ("人々", "ひとびと"),
        ("付属", "ふぞく"), ("来る", "くる"), ("人気", "ひとけ"), ("開く", "ひらく"),
    ]
    for characters, reading in vocabulary:
        if characters == "読む":
            assignment, meaning_reviews = AssignmentProgress(3, True), ReviewAnswers(7, 3)
        else:
            assignment, meaning_reviews = established, None
        subjects.append(SubjectProgress(
            len(subjects) + 1, "vocabulary", characters, 1, readings=(reading,),
            assignment=assignment, meaning_reviews=meaning_reviews,
        ))
    for characters, reading in [("箸", "はし"), ("人気", "にんき"), ("開く", "あく")]:
        subjects.append(SubjectProgress(len(subjects) + 1, "vocabulary", characters, 1, readings=(reading,)))
    subjects.append(SubjectProgress(len(subjects) + 1, "kana_vocabulary", "おやつ", 1, assignment=established))
    return build_profile(subjects, version=1, synced_at=SYNCED)


def words(result: ReadingAnalysis):
    return [segment for block in result.blocks for segment in block.segments if segment.vocabulary is not None]


@pytest.mark.parametrize("case", CORPUS, ids=lambda case: case["text"])
def test_hand_scored_japanese_corpus(analyzer, profile, case):
    result = analyzer.analyze([case["text"]], profile)

    assert result.split_mode == "C"
    assert "".join(segment.surface for segment in result.blocks[0].segments) == case["text"]
    assert [[segment.surface, segment.vocabulary] for segment in words(result)] == case["vocabulary"]
    assert result.vocabulary == Coverage(
        sum(status != "unfamiliar" for _, status in case["vocabulary"]), len(case["vocabulary"])
    )
    assert result.kanji == Coverage(*case["kanji"])


def test_split_mode_comparison_keeps_unknown_compounds_intact(profile):
    examples = [case for case in CORPUS if "split_comparison" in case]
    for mode in (SplitMode.A, SplitMode.B, SplitMode.C):
        analyzer = TextAnalyzer(mode)
        for case in examples:
            result = analyzer.analyze([case["text"]], profile)
            assert result.vocabulary == Coverage(*case["split_comparison"][result.split_mode])
            assert result.kanji == Coverage(*case["kanji"])


def test_inflection_supplies_contextual_reading_and_reinforcement(analyzer, profile):
    result = analyzer.analyze(["本を読みました。来た。窓を開いた。"], profile)
    by_surface = {segment.surface: segment for segment in words(result)}

    inflected = by_surface["読み"]
    assert inflected.dictionary_form == "読む"
    assert inflected.reading == "よみ"
    assert inflected.recently_learned and inflected.problematic
    assert inflected.unfamiliar_kanji == ("読",)
    assert by_surface["来"].reading == "き"
    assert by_surface["来"].vocabulary == "familiar"
    assert by_surface["開い"].reading == "ひらい"
    assert by_surface["開い"].vocabulary == "familiar"
    assert by_surface["開い"].subject_id == profile.vocabulary_by_reading["ひらく"][0].subject.subject_id


def test_homographs_use_reading_and_variants_use_dictionary_evidence(analyzer, profile):
    result = analyzer.analyze(["人気があります。ひとけがある。附属。"], profile)
    by_surface = {segment.surface: segment for segment in words(result)}

    assert by_surface["人気"].reading == "にんき"
    assert by_surface["人気"].vocabulary == "unfamiliar"
    assert by_surface["ひとけ"].vocabulary == "familiar"
    assert by_surface["附属"].subject_id == profile.vocabulary_by_spelling["付属"][0].subject.subject_id


def test_same_spelling_and_reading_across_subjects_stays_ambiguous(analyzer):
    profile = build_profile([
        SubjectProgress(1, "vocabulary", "橋", 1, readings=("はし",), assignment=AssignmentProgress(5, True)),
        SubjectProgress(2, "vocabulary", "橋", 1, readings=("はし",)),
    ], version=1, synced_at=SYNCED)

    segment = words(analyzer.analyze(["橋。"], profile))[0]
    assert segment.subject_id is None
    assert segment.vocabulary == "unfamiliar"


def test_baseline_requires_kana_and_counts_occurrences(analyzer, profile):
    result = analyzer.analyze(["ここ、私、わたし。ここ。"], profile)
    assert [segment.vocabulary for segment in words(result)] == [
        "assumed_familiar", "unfamiliar", "assumed_familiar", "assumed_familiar",
    ]
    assert result.assumed_familiar_vocabulary == 3
    assert result.vocabulary == Coverage(3, 4)
    assert result.kanji == Coverage(0, 1)


def test_out_of_dictionary_does_not_invent_a_reading(analyzer, profile):
    tokens = words(analyzer.analyze(["ヌポララヌポララ 𠮷"], profile))
    assert [segment.surface for segment in tokens] == ["ヌポララヌポララ", "𠮷"]
    assert all(segment.reading is None and segment.vocabulary == "unfamiliar" for segment in tokens)
    assert tokens[1].unfamiliar_kanji == ("𠮷",)


def test_iteration_mark_repeats_only_an_adjacent_ideograph_in_the_same_block(analyzer, profile):
    result = analyzer.analyze(["人々々 人", "々　時々。々"], profile)

    assert result.kanji == Coverage(3, 5)
    assert [c for block in result.blocks for segment in block.segments for c in segment.unfamiliar_kanji] == ["時", "時"]


@pytest.mark.parametrize("mode", [SplitMode.A, SplitMode.B, SplitMode.C])
def test_all_modes_preserve_unicode_text_ids_and_block_boundaries(mode, profile):
    text = ["", "\t𠮷🍣㍿㍻\nｵﾔﾂ　が  ", "本\r\n"]
    result = TextAnalyzer(mode).analyze(text, profile)

    assert [block.index for block in result.blocks] == [0, 1, 2]
    assert ["".join(segment.surface for segment in block.segments) for block in result.blocks] == text
    for block in result.blocks:
        assert [segment.id for segment in block.segments] == [f"{block.index}:{i}" for i in range(len(block.segments))]
        assert all(segment.surface for segment in block.segments)
    assert result.kanji == Coverage(1, 2)


def test_zero_denominators_and_exact_coverage_thresholds(analyzer, profile):
    result = analyzer.analyze(["", "ABC 123、🍣。"], profile)
    assert result.kanji.familiar_percent is None
    assert result.vocabulary.familiar_percent is None
    assert result.vocabulary.within_unfamiliar_limit(0)
    assert Coverage(95, 100).within_unfamiliar_limit(5)
    assert not Coverage(94, 99).within_unfamiliar_limit(5)
    assert Coverage(96, 101).within_unfamiliar_limit(5)
