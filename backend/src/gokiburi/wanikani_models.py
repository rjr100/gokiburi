from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, NonNegativeInt, PositiveInt, model_validator

CollectionName = Literal["subjects", "assignments", "review_statistics"]
COLLECTIONS: tuple[CollectionName, ...] = ("subjects", "assignments", "review_statistics")
SubjectType = Literal["radical", "kanji", "vocabulary", "kana_vocabulary"]


class Subscription(BaseModel):
    max_level_granted: PositiveInt


class UserData(BaseModel):
    id: str = Field(min_length=1)
    username: str = Field(min_length=1)
    level: PositiveInt
    subscription: Subscription | None = None


class UserResource(BaseModel):
    object: Literal["user"]
    data_updated_at: AwareDatetime
    data: UserData


class CollectionResource(BaseModel):
    id: PositiveInt
    data_updated_at: AwareDatetime


class Meaning(BaseModel):
    meaning: str = Field(min_length=1)
    primary: bool
    accepted_answer: bool


class Reading(BaseModel):
    reading: str = Field(min_length=1)
    primary: bool
    accepted_answer: bool
    type: str | None = None


class SubjectData(BaseModel):
    characters: str | None
    level: PositiveInt
    hidden_at: AwareDatetime | None
    meanings: list[Meaning] = Field(min_length=1)
    readings: list[Reading] = Field(default_factory=list)
    parts_of_speech: list[str] = Field(default_factory=list)


class SubjectResource(CollectionResource):
    object: SubjectType
    data: SubjectData

    @model_validator(mode="after")
    def validate_written_form(self) -> "SubjectResource":
        if self.object != "radical" and not self.data.characters:
            raise ValueError("A non-radical subject requires a written form")
        if self.object in ("kanji", "vocabulary") and not self.data.readings:
            raise ValueError("A kanji or vocabulary subject requires readings")
        return self


class AssignmentData(BaseModel):
    subject_id: PositiveInt
    subject_type: SubjectType
    srs_stage: NonNegativeInt
    hidden: bool
    unlocked_at: AwareDatetime | None = None
    started_at: AwareDatetime | None
    passed_at: AwareDatetime | None = None
    available_at: AwareDatetime | None = None
    burned_at: AwareDatetime | None = None
    resurrected_at: AwareDatetime | None = None


class AssignmentResource(CollectionResource):
    object: Literal["assignment"]
    data: AssignmentData


class ReviewStatisticData(BaseModel):
    subject_id: PositiveInt
    subject_type: SubjectType
    hidden: bool
    meaning_correct: NonNegativeInt
    meaning_incorrect: NonNegativeInt
    reading_correct: NonNegativeInt
    reading_incorrect: NonNegativeInt


class ReviewStatisticResource(CollectionResource):
    object: Literal["review_statistic"]
    data: ReviewStatisticData


class PageLinks(BaseModel):
    next_url: str | None


class CollectionPage[T: CollectionResource](BaseModel):
    object: Literal["collection"]
    pages: PageLinks
    total_count: NonNegativeInt
    data: list[T]

