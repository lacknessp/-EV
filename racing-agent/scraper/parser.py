"""
Pydantic schema definitions for horse racing form data.
All scraped data is validated against these models before use.
"""
from datetime import date as _Date
from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class TrackCondition(str, Enum):
    FIRM = "Firm"
    GOOD = "Good"
    GOOD3 = "Good3"
    GOOD4 = "Good4"
    DEAD = "Dead"
    SOFT = "Soft"
    SOFT5 = "Soft5"
    SOFT6 = "Soft6"
    SOFT7 = "Soft7"
    HEAVY = "Heavy"
    HEAVY8 = "Heavy8"
    HEAVY9 = "Heavy9"
    HEAVY10 = "Heavy10"
    SYNTHETIC = "Synthetic"


EXCLUDED_CONDITIONS: set[str] = {
    "soft", "soft5", "soft6", "soft7",
    "heavy", "heavy8", "heavy9", "heavy10",
    "synthetic",
}


def is_excluded_condition(tc: str) -> bool:
    return tc.lower().replace(" ", "") in EXCLUDED_CONDITIONS


class SpeedmapRole(str, Enum):
    LEADER = "leader"
    ON_PACE = "on-pace"
    MIDFIELD = "midfield"
    BACKMARKER = "backmarker"


class LSColour(str, Enum):
    GREEN = "green"
    ORANGE = "orange"
    RED = "red"
    NEUTRAL = "neutral"


class Confidence(str, Enum):
    NORMAL = "normal"
    LOW = "low"
    UNKNOWN = "unknown"


class Recommendation(str, Enum):
    BACK = "back"
    WATCH = "watch"
    EW = "each_way"
    LAY = "lay"
    NONE = "none"


class ValueFlag(str, Enum):
    OVERLAY = "overlay"
    FAIR = "fair"
    OVERBACKED = "overbacked"


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------

class LSRatingEntry(BaseModel):
    value: Optional[float] = None
    colour: LSColour = LSColour.NEUTRAL


class LSRatings(BaseModel):
    ls1: Optional[LSRatingEntry] = Field(None, alias="1ls")
    ls2: Optional[LSRatingEntry] = Field(None, alias="2ls")
    ls3: Optional[LSRatingEntry] = Field(None, alias="3ls")
    ls4: Optional[LSRatingEntry] = Field(None, alias="4ls")
    ls5: Optional[LSRatingEntry] = Field(None, alias="5ls")

    model_config = {"populate_by_name": True}

    def as_ordered_list(self) -> list[Optional[LSRatingEntry]]:
        """Returns [1ls, 2ls, 3ls, 4ls, 5ls] in order."""
        return [self.ls1, self.ls2, self.ls3, self.ls4, self.ls5]


class Sectionals(BaseModel):
    s8: Optional[float] = None
    eight_four: Optional[float] = None
    four_f: Optional[float] = None


class GoingRecord(BaseModel):
    wins: int = 0
    seconds: int = 0
    thirds: int = 0
    starts: int = 0

    @classmethod
    def from_string(cls, s: str) -> "GoingRecord":
        """Parse '4-1-0-2' format: starts-wins-seconds-thirds."""
        parts = s.split("-")
        if len(parts) == 4:
            return cls(
                starts=int(parts[0]),
                wins=int(parts[1]),
                seconds=int(parts[2]),
                thirds=int(parts[3]),
            )
        return cls()


class FormHistoryRow(BaseModel):
    ls_position: int  # 1 = most recent
    date: Optional[_Date] = None
    track: Optional[str] = None
    distance: Optional[int] = None
    track_condition_code: str = "Unknown"
    track_condition_excluded: bool = False
    race_class: Optional[str] = Field(None, alias="class")
    barrier: Optional[int] = None
    finish_position: Optional[int] = None
    beaten_lengths: Optional[float] = None
    weight: Optional[float] = None
    sectionals: Optional[Sectionals] = None
    overall_rating: Optional[float] = None
    starting_price: Optional[float] = None
    jockey: Optional[str] = None
    trainer: Optional[str] = None

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def set_excluded(self) -> "FormHistoryRow":
        self.track_condition_excluded = is_excluded_condition(self.track_condition_code)
        return self


class SpeedmapRunner(BaseModel):
    lengths_from_leader: float = 0.0
    role: SpeedmapRole = SpeedmapRole.MIDFIELD


class Speedmap(BaseModel):
    expected_tempo: str = "Solid"
    runners: dict[str, SpeedmapRunner] = Field(default_factory=dict)


class PositionalRecord(BaseModel):
    wins: int = 0
    seconds: int = 0
    thirds: int = 0

    @classmethod
    def from_string(cls, s: str) -> "PositionalRecord":
        """Parse '1-0-0' format."""
        parts = s.split("-")
        if len(parts) == 3:
            return cls(wins=int(parts[0]), seconds=int(parts[1]), thirds=int(parts[2]))
        return cls()


class Runner(BaseModel):
    number: int
    barrier: Optional[int] = None
    name: str
    jockey: Optional[str] = None
    jockey_claim_kg: float = 0.0
    is_apprentice: bool = False
    age_sex: Optional[str] = None
    weight_carried: Optional[float] = None
    ls_ratings: LSRatings = Field(default_factory=LSRatings)
    speed_rating: Optional[float] = None
    base_rating: Optional[float] = None
    overall_rating: Optional[float] = None
    form_code: Optional[str] = None
    market_price: Optional[float] = None
    need_price: Optional[float] = None
    dist_delta: Optional[int] = None
    days_since_last_run: Optional[int] = None
    track_record: Optional[str] = None
    going_records: dict[str, str] = Field(default_factory=dict)
    positional_records: dict[str, str] = Field(default_factory=dict)
    stake_flagged: bool = False
    form_history: list[FormHistoryRow] = Field(default_factory=list)

    @field_validator("jockey_claim_kg", mode="before")
    @classmethod
    def coerce_claim(cls, v: object) -> float:
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0

    model_config = {"populate_by_name": True}


class Meeting(BaseModel):
    date: _Date
    track: str
    track_code: str
    state: str


class Race(BaseModel):
    number: int
    name: str
    race_class: Optional[str] = Field(None, alias="class")
    distance: int
    going: str
    time: Optional[str] = None

    model_config = {"populate_by_name": True}


class RaceCard(BaseModel):
    scrape_id: str = Field(default_factory=lambda: str(uuid4()))
    scraped_at: datetime = Field(default_factory=datetime.utcnow)
    rubric_version: str = "1.0"
    meeting: Meeting
    race: Race
    speedmap: Optional[Speedmap] = None
    runners: list[Runner] = Field(default_factory=list)

    @property
    def race_id(self) -> str:
        """Unique identifier for this race."""
        return (
            f"{self.meeting.track_code}"
            f"_{self.meeting.date.isoformat()}"
            f"_R{self.race.number}"
        )

    def runner_by_name(self, name: str) -> Optional[Runner]:
        for r in self.runners:
            if r.name.lower() == name.lower():
                return r
        return None

    def runner_by_number(self, number: int) -> Optional[Runner]:
        for r in self.runners:
            if r.number == number:
                return r
        return None


# ---------------------------------------------------------------------------
# Rating output models
# ---------------------------------------------------------------------------

class RatingAuditEntry(BaseModel):
    ls: str
    rating: Optional[float]
    going: str
    excluded: bool
    distance: Optional[int]
    used: bool


class RatingResult(BaseModel):
    horse: str
    final_rating: Optional[float]
    base_rating: Optional[float]
    claim_applied: float = 0.0
    claim_boost: float = 0.0
    is_apprentice: bool = False
    confidence: Confidence
    flag: Optional[str] = None
    runs_used: list[str] = Field(default_factory=list)
    excluded_runs: list[dict] = Field(default_factory=list)
    audit: dict = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Analysis output models
# ---------------------------------------------------------------------------

class HorseAnalysis(BaseModel):
    horse: str
    adjusted_rating: Optional[float]
    rating_rank: int
    composite_score: Optional[int] = None
    confidence: Confidence
    recommendation: Recommendation = Recommendation.NONE
    value_flag: Optional[ValueFlag] = None
    key_positives: list[str] = Field(default_factory=list)
    key_negatives: list[str] = Field(default_factory=list)
    sectional_verdict: Optional[str] = None
    flag: Optional[str] = None


class RaceAnalysis(BaseModel):
    race_id: str
    rubric_version: str = "1.0"
    analysis: list[HorseAnalysis] = Field(default_factory=list)
    race_verdict: Optional[str] = None
    best_bet: Optional[str] = None
    each_way_option: Optional[str] = None
