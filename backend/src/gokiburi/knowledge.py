from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Literal

from gokiburi.japanese import is_kanji, kana_reading, spelling_key
from gokiburi.wanikani_models import SubjectType

PROFILE_POLICY_VERSION = 1
SUBJECT_TYPES: tuple[SubjectType, ...] = ("radical", "kanji", "vocabulary", "kana_vocabulary")
VOCABULARY_TYPES = frozenset({"vocabulary", "kana_vocabulary"})
LearningState = Literal["unlearned", "recently_learned", "well_established"]


@dataclass(frozen=True, slots=True)
class AssignmentProgress:
    srs_stage: int
    started: bool
    visible: bool = True


@dataclass(frozen=True, slots=True)
class ReviewAnswers:
    correct: int
    incorrect: int

    @property
    def problematic(self) -> bool:
        total = self.correct + self.incorrect
        return total >= 5 and 10 * self.incorrect >= 3 * total


@dataclass(frozen=True, slots=True)
class SubjectProgress:
    subject_id: int
    subject_type: SubjectType
    characters: str | None
    level: int
    meanings: tuple[str, ...] = ()
    readings: tuple[str, ...] = ()
    assignment: AssignmentProgress | None = None
    meaning_reviews: ReviewAnswers | None = None
    reading_reviews: ReviewAnswers | None = None
    visible: bool = True


@dataclass(frozen=True, slots=True)
class KnowledgeItem:
    subject: SubjectProgress
    srs_stage: int | None
    state: LearningState

    @property
    def learned(self) -> bool:
        return self.state != "unlearned"

    @property
    def problematic(self) -> bool:
        if not self.learned or self.subject.subject_type not in VOCABULARY_TYPES:
            return False
        meaning = self.subject.meaning_reviews
        reading = self.subject.reading_reviews if self.subject.subject_type == "vocabulary" else None
        return any(answers is not None and answers.problematic for answers in (meaning, reading))


@dataclass(frozen=True, slots=True)
class KnowledgeProfile:
    version: int
    synced_at: datetime
    items: tuple[KnowledgeItem, ...]
    known_kanji: frozenset[str]
    vocabulary_by_spelling: Mapping[str, tuple[KnowledgeItem, ...]]
    vocabulary_by_reading: Mapping[str, tuple[KnowledgeItem, ...]]


def build_profile(
    subjects: Iterable[SubjectProgress],
    *,
    version: int,
    synced_at: datetime,
    max_level_granted: int | None = None,
) -> KnowledgeProfile:
    items: list[KnowledgeItem] = []
    known_kanji: set[str] = set()
    by_spelling: defaultdict[str, list[KnowledgeItem]] = defaultdict(list)
    by_reading: defaultdict[str, list[KnowledgeItem]] = defaultdict(list)

    for subject in subjects:
        if not subject.visible or (max_level_granted is not None and subject.level > max_level_granted):
            continue
        assignment = subject.assignment
        stage = assignment.srs_stage if assignment is not None and assignment.visible else None
        state: LearningState = "unlearned"
        if stage is not None and assignment is not None and assignment.started:
            if 1 <= stage <= 4:
                state = "recently_learned"
            elif 5 <= stage <= 9:
                state = "well_established"
        item = KnowledgeItem(subject, stage, state)
        items.append(item)

        if subject.characters is None:
            continue
        spelling = spelling_key(subject.characters)
        if subject.subject_type in VOCABULARY_TYPES:
            by_spelling[spelling].append(item)
            readings = subject.readings
            if not readings and subject.subject_type == "kana_vocabulary":
                readings = (subject.characters,)
            for reading in dict.fromkeys(map(kana_reading, readings)):
                if reading is not None:
                    by_reading[reading].append(item)
        elif subject.subject_type == "kanji" and item.learned and len(spelling) == 1 and is_kanji(spelling):
            known_kanji.add(spelling)

    return KnowledgeProfile(
        version=version,
        synced_at=synced_at,
        items=tuple(items),
        known_kanji=frozenset(known_kanji),
        vocabulary_by_spelling=MappingProxyType({key: tuple(value) for key, value in by_spelling.items()}),
        vocabulary_by_reading=MappingProxyType({key: tuple(value) for key, value in by_reading.items()}),
    )
