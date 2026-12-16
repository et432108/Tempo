from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Phase = Literal['warm-up', 'heavy', 'cooldown']
class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)

class WorkoutIn(StrictModel):
    name: str = Field(min_length=1, max_length=100)

class SetIn(StrictModel):
    exercise: str = Field(min_length=1, max_length=100)
    reps: int = Field(ge=1, le=500)
    weight: float = Field(ge=0, le=2000)
    unit: Literal['kg', 'lb'] = 'kg'
    phase: Phase = 'heavy'
    track_id: int | None = Field(default=None, gt=0)
    capture_spotify: bool = False
    pr_attempt: bool = False

    @field_validator('exercise')
    @classmethod
    def normalize(cls, v):
        return ' '.join(v.split()).casefold()

    @model_validator(mode='after')
    def one_track(self):
        if self.capture_spotify and self.track_id:
            raise ValueError('Choose a manual track or capture, not both')
        if not self.exercise:
            raise ValueError('Exercise required')
        if self.pr_attempt and self.phase != 'heavy':
            raise ValueError('PR attempts use the heavy lifting phase')
        return self

class TrackIn(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    artist: str = Field(min_length=1, max_length=200)
    spotify_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9]{22}$')
    duration_ms: int = Field(default=180000, ge=1000, le=7200000)
    bpm: float | None = Field(default=None, ge=30, le=300)
    bpm_source: Literal['unknown', 'user', 'estimated'] = 'unknown'
    pr_fit: Literal['unrated', 'works', 'too-slow'] = 'unrated'
    genre: str = Field(default='', max_length=60)
    favorite: bool = False
    avoided: bool = False
    explicit: bool = False
    pr_anchor: bool = False
    pr_rejected: bool = False
    pr_cue_seconds: int | None = Field(default=None, ge=0, le=7199)

    @model_validator(mode='after')
    def tempo_source(self):
        if (self.bpm is None) != (self.bpm_source == 'unknown'):
            raise ValueError('Missing BPM requires unknown; a BPM requires user or estimated')
        if self.pr_cue_seconds is not None and self.pr_cue_seconds * 1000 >= self.duration_ms:
            raise ValueError('PR moment must be before the end of the track')
        return self

class PlaylistIn(StrictModel):
    match_tempo: bool = False
    name: str = Field(default='My training mix', min_length=1, max_length=100)
    phase: Phase = 'heavy'
    target_bpm: float | None = Field(default=None, ge=30, le=300)
    tolerance: float = Field(default=20, ge=1, le=100)
    count: int = Field(default=15, ge=1, le=100)
    preferred_artists: list[str] = Field(default_factory=list, max_length=20)
    preferred_genres: list[str] = Field(default_factory=list, max_length=20)
    allow_explicit: bool = True
    include_unknown: bool = False
    include_estimated: bool = True

    @field_validator('preferred_artists', 'preferred_genres')
    @classmethod
    def bounded_tags(cls, values):
        if any(len(v) > 200 for v in values):
            raise ValueError('Preference too long')
        return [v.strip().casefold() for v in values if v.strip()]

class ImportTrack(StrictModel):
    spotify_id: str = Field(pattern=r'^[A-Za-z0-9]{22}$')


class SpotifyConsent(StrictModel):
    terms_accepted: Literal[True]
    privacy_accepted: Literal[True]
    data_use_accepted: Literal[True]


class DiscoveryIn(StrictModel):
    genre: Literal['edm', 'metal', 'rap'] = 'metal'
    strict_tempo: bool = True
    wildcards: bool = False
    tested_only: bool = False
    allow_explicit: bool = True
    count: int = Field(default=8, ge=1, le=20)


class PrFitIn(StrictModel):
    pr_fit: Literal['unrated', 'works', 'too-slow', 'not-for-pr']


class ReferenceImport(StrictModel):
    playlist_id: str = Field(pattern=r'^[A-Za-z0-9]{22}$')


class HeavyIn(StrictModel):
    count: int = Field(default=8, ge=1, le=20)
    discoveries: int = Field(default=2, ge=0, le=5)
    strict_tempo: bool = False
    include_unknown: bool = True
    allow_explicit: bool = True
    tested_only: bool = False
    variation: int = Field(default=0, ge=0, le=1000000)

    @model_validator(mode='after')
    def slots(self):
        if 'discoveries' not in self.model_fields_set:
            self.discoveries = min(self.discoveries, self.count-1)
        if self.discoveries >= self.count:
            raise ValueError('Leave at least one place for your own picks')
        return self


class AbandonSaveIn(StrictModel):
    checked_spotify: Literal[True]
