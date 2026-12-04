from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class SystemType(str, Enum):
    THIRUKANITHA = "thirukanitha"
    VAKYA = "vakya"


class VerificationStatus(str, Enum):
    VERIFIED = "VERIFIED"
    PARTIAL_UNVERIFIED = "PARTIAL_UNVERIFIED"
    SOURCE_DATA_REQUIRED = "SOURCE_DATA_REQUIRED"
    MISSING_DEPENDENCY = "MISSING_DEPENDENCY"


@dataclass
class VerificationFlag:
    code: str
    severity: str  # "info" | "warning" | "error"
    message_en: str
    message_ta: str
    required_source: Optional[str] = None


@dataclass
class BirthDetails:
    name: str
    date_of_birth: str  # YYYY-MM-DD
    time_of_birth: str  # HH:MM:SS (24-hour local wall time)
    country: str
    state: str
    district: str
    birthplace: str
    latitude: float
    longitude: float
    timezone_name: str
    utc_offset_hours: float
    dst_hours: float = 0.0
    gender: str = ""
    id: Optional[int] = None
    notes: str = ""


@dataclass
class PlanetPosition:
    key: str  # sun, moon, mars, mercury, jupiter, venus, saturn, rahu, ketu, lagna
    name_ta: str
    name_en: str
    abbr_ta: str
    longitude_deg: Optional[float]  # 0..360 sidereal
    rasi_index: Optional[int]  # 0=Mesham .. 11=Meenam
    rasi_ta: str
    rasi_en: str
    deg_in_rasi: Optional[float]
    deg_dms: str
    nakshatra_index: Optional[int]  # 0..26
    nakshatra_ta: str
    nakshatra_en: str
    pada: Optional[int]  # 1..4
    retrograde: bool = False
    navamsa_rasi_index: Optional[int] = None
    navamsa_rasi_ta: str = ""
    navamsa_rasi_en: str = ""
    speed_deg_per_day: Optional[float] = None
    source_verified: bool = True
    notes: str = ""


@dataclass
class BhavaCusp:
    bhava_num: int  # 1..12
    name_ta: str
    name_en: str
    cusp_deg: Optional[float]
    rasi_index: Optional[int]
    rasi_ta: str
    rasi_en: str


@dataclass
class PanchangamDetails:
    weekday_ta: str
    weekday_en: str
    tamil_year_ta: str
    tamil_year_en: str
    tamil_month_ta: str
    tamil_month_en: str
    tamil_day_approx: Optional[int]
    ayanam_ta: str
    ayanam_en: str
    ruthu_ta: str
    ruthu_en: str
    paksham_ta: str
    paksham_en: str
    thithi_ta: str
    thithi_en: str
    thithi_end_time: str
    nakshatra_ta: str
    nakshatra_en: str
    pada: Optional[int]
    nakshatra_end_time: str
    yogam_ta: str
    yogam_en: str
    yogam_end_time: str
    karanam_ta: str
    karanam_en: str
    karanam_end_time: str
    sunrise: str
    sunset: str
    verified: bool = True
    notes: str = ""


@dataclass
class BhuktiPeriod:
    lord_key: str
    lord_ta: str
    lord_en: str
    start_date: str
    end_date: str
    years: float


@dataclass
class DasaPeriod:
    lord_key: str
    lord_ta: str
    lord_en: str
    start_date: str
    end_date: str
    years: float
    bhuktis: List[BhuktiPeriod] = field(default_factory=list)


@dataclass
class DasaSummary:
    birth_nakshatra_ta: str
    birth_nakshatra_en: str
    pada: int
    dasa_lord_ta: str
    dasa_lord_en: str
    balance_years: int
    balance_months: int
    balance_days: int
    balance_text_ta: str
    balance_text_en: str
    current_mahadasa: Optional[str] = None
    current_bhukti: Optional[str] = None
    mahadasas: List[DasaPeriod] = field(default_factory=list)


@dataclass
class ChartResult:
    system: SystemType
    system_label_ta: str
    system_label_en: str
    ayanamsa_name: str
    ayanamsa_deg: Optional[float]
    julian_day_ut: Optional[float]
    verification_status: VerificationStatus
    flags: List[VerificationFlag] = field(default_factory=list)
    conventions: List[str] = field(default_factory=list)
    planets: Dict[str, PlanetPosition] = field(default_factory=dict)
    bhavas: List[BhavaCusp] = field(default_factory=list)
    panchangam: Optional[PanchangamDetails] = None
    dasa: Optional[DasaSummary] = None
