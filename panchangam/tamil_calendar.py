from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable, List, Optional, Tuple

from engines.constants import NAKSHATRAS, nakshatra_from_longitude, normalize_deg
from models.types import BirthDetails, PanchangamDetails

WEEKDAYS_TA_EN = [
    ("திங்கள்", "Monday"),
    ("செவ்வாய்", "Tuesday"),
    ("புதன்", "Wednesday"),
    ("வியாழன்", "Thursday"),
    ("வெள்ளி", "Friday"),
    ("சனி", "Saturday"),
    ("ஞாயிறு", "Sunday"),
]

# Solar Rasi (Sun in Mesham = Chithirai .. Sun in Meenam = Panguni)
TAMIL_MONTHS: List[Tuple[str, str, str, str]] = [
    ("சித்திரை", "Chithirai", "இளவேனில்", "Ilavenil (Spring)"),
    ("வைகாசி", "Vaikasi", "இளவேனில்", "Ilavenil (Spring)"),
    ("ஆனி", "Aani", "முதுவேனில்", "Mudhuvenil (Summer)"),
    ("ஆடி", "Aadi", "முதுவேனில்", "Mudhuvenil (Summer)"),
    ("ஆவணி", "Avani", "கார்", "Kaar (Monsoon)"),
    ("புரட்டாசி", "Purattasi", "கார்", "Kaar (Monsoon)"),
    ("ஐப்பசி", "Aippasi", "கூதிர்", "Koothir (Autumn)"),
    ("கார்த்திகை", "Karthigai", "கூதிர்", "Koothir (Autumn)"),
    ("மார்கழி", "Margazhi", "முன்பனி", "Munpani (Early Winter)"),
    ("தை", "Thai", "முன்பனி", "Munpani (Early Winter)"),
    ("மாசி", "Maasi", "பின்பனி", "Pinpani (Late Winter)"),
    ("பங்குனி", "Panguni", "பின்பனி", "Pinpani (Late Winter)"),
]

PRABHAVA_60_YEARS = [
    ("பிரபவ", "Prabhava"), ("விபவ", "Vibhava"), ("சுக்ல", "Shukla"), ("பிரமோதூத", "Pramodoota"),
    ("பிரஜோத்பத்தி", "Prajothpatti"), ("ஆங்கீரச", "Angirasa"), ("ஸ்ரீமுக", "Srimukha"), ("பவ", "Bhava"),
    ("யுவ", "Yuva"), ("தாது", "Dhatu"), ("ஈஸ்வர", "Eswara"), ("வெகுதானிய", "Bahudhanya"),
    ("பிரமாதி", "Pramathi"), ("விக்ரம", "Vikrama"), ("விஷு", "Vishu"), ("சித்திரபானு", "Chitrabhanu"),
    ("சுபானு", "Subhanu"), ("தாரண", "Dharana"), ("பார்த்திப", "Parthiba"), ("விய", "Vyaya"),
    ("சர்வஜித்", "Sarvajit"), ("சர்வதாரி", "Sarvadhari"), ("விரோதி", "Virodhi"), ("விக்ருதி", "Vikruti"),
    ("கர", "Khara"), ("நந்தன", "Nandana"), ("விஜய", "Vijaya"), ("ஜய", "Jaya"),
    ("மன்மத", "Manmatha"), ("துர்முகி", "Durmukhi"), ("ஹேவிளம்பி", "Hevilambi"), ("விளம்பி", "Vilambi"),
    ("விகாரி", "Vikari"), ("சார்வரி", "Sharvari"), ("பிலவ", "Plava"), ("சுபகிருது", "Shubhakritu"),
    ("சோபகிருது", "Shobhakritu"), ("குரோதி", "Krodhi"), ("விஸ்வாவசு", "Vishvavasu"), ("பராபவ", "Parabhava"),
    ("பிலவங்க", "Plavanga"), ("கீலக", "Kilaka"), ("சௌமிய", "Saumya"), ("சாதாரண", "Sadharana"),
    ("விரோதிகிருது", "Virodhikritu"), ("பரிதாபி", "Paridhavi"), ("பிரமாதீச", "Pramadicha"), ("ஆனந்த", "Ananda"),
    ("ராட்சச", "Rakshasa"), ("நள", "Nala"), ("பிங்கள", "Pingala"), ("காளயுக்தி", "Kalayukti"),
    ("சித்தார்த்தி", "Siddharthi"), ("ரௌத்ரி", "Raudri"), ("துர்மதி", "Durmathi"), ("துந்துபி", "Dundubhi"),
    ("ருத்ரோத்காரி", "Rudhirodgari"), ("ரக்தாக்ஷி", "Raktakshi"), ("குரோதன", "Krodhana"), ("அக்ஷய", "Akshaya"),
]

THITHI_NAMES = [
    ("பிரதமை", "Prathama"), ("துவிதியை", "Dwitiya"), ("திருதியை", "Tritiya"), ("சதுர்த்தி", "Chaturthi"),
    ("பஞ்சமி", "Panchami"), ("சஷ்டி", "Shashthi"), ("சப்தமி", "Saptami"), ("அஷ்டமி", "Ashtami"),
    ("நவமி", "Navami"), ("தசமி", "Dashami"), ("ஏகாதசி", "Ekadashi"), ("துவாதசி", "Dwadashi"),
    ("திரயோதசி", "Trayodashi"), ("சதுர்தசி", "Chaturdashi"), ("பௌர்ணமி", "Pournami"),
    ("அமாவாசை", "Amavasai"),
]

YOGAM_NAMES = [
    ("விஷ்கம்பம்", "Vishkambha"), ("ப்ரீதி", "Priti"), ("ஆயுஷ்மான்", "Ayushman"), ("சௌபாக்கியம்", "Saubhagya"),
    ("சோபனம்", "Shobhana"), ("அதிகண்டம்", "Atiganda"), ("சுகர்மம்", "Sukarma"), ("திருதி", "Dhriti"),
    ("சூலம்", "Shula"), ("கண்டம்", "Ganda"), ("விருத்தி", "Vriddhi"), ("துருவம்", "Dhruva"),
    ("வியாகாதம்", "Vyaghata"), ("ஹர்ஷணம்", "Harshana"), ("வஜ்ரம்", "Vajra"), ("சித்தி", "Siddhi"),
    ("வியதீபாதம்", "Vyatipata"), ("வாரியான்", "Variyan"), ("பரிகம்", "Parigha"), ("சிவம்", "Shiva"),
    ("சித்தம்", "Siddha"), ("சாத்தியம்", "Sadhya"), ("சுபம்", "Shubha"), ("சுப்பிரம்", "Shukla"),
    ("பிராமியம்", "Brahma"), ("ஐந்திரம்", "Indra"), ("வைதிருதி", "Vaidhriti"),
]

MOVABLE_KARANAS = [
    ("பவம்", "Bava"), ("பாலவம்", "Balava"), ("கௌலவம்", "Kaulava"),
    ("தைதுலம்", "Taitila"), ("கரசை", "Gara"), ("வணிசை", "Vanija"), ("பத்திரை", "Vishti"),
]
FIXED_KARANAS = {
    0: ("கிம்ஸ்துக்னம்", "Kimstughna"),
    57: ("சகுனி", "Shakuni"),
    58: ("சதுஷ்பாதம்", "Chatushpada"),
    59: ("நாகவம்", "Naga"),
}


def compute_tamil_panchangam(
    birth: BirthDetails,
    sun_sidereal_lon: float,
    moon_sidereal_lon: float,
    sunrise_str: str,
    sunset_str: str,
    verified: bool = True,
    notes: str = "",
    sun_lon_at_local_dt: Optional[Callable[[datetime], float]] = None,
    sunrise_hour: Optional[float] = None,
    sunset_hour: Optional[float] = None,
) -> PanchangamDetails:
    dt_local = datetime.fromisoformat(f"{birth.date_of_birth}T{birth.time_of_birth}")
    w_ta, w_en = WEEKDAYS_TA_EN[dt_local.weekday()]

    sun_norm = normalize_deg(sun_sidereal_lon)
    moon_norm = normalize_deg(moon_sidereal_lon)
    sun_rasi = int(sun_norm // 30.0) % 12

    if sun_lon_at_local_dt is not None:
        birth_hour = dt_local.hour + dt_local.minute / 60.0 + dt_local.second / 3600.0
        eff_date = (
            dt_local.date() - timedelta(days=1)
            if (sunrise_hour is not None and birth_hour < sunrise_hour)
            else dt_local.date()
        )
        ss_offset_h = sunset_hour if sunset_hour is not None else 18.0
        ss_dt = datetime(eff_date.year, eff_date.month, eff_date.day) + timedelta(hours=ss_offset_h)
        calendar_rasi = int(normalize_deg(sun_lon_at_local_dt(ss_dt)) // 30.0) % 12
        day_count = 1
        for d_back in range(1, 36):
            prev_d = eff_date - timedelta(days=d_back)
            prev_ss_dt = datetime(prev_d.year, prev_d.month, prev_d.day) + timedelta(hours=ss_offset_h)
            if int(normalize_deg(sun_lon_at_local_dt(prev_ss_dt)) // 30.0) % 12 == calendar_rasi:
                day_count += 1
            else:
                break
        tamil_day = day_count
    else:
        eff_date = dt_local.date()
        calendar_rasi = sun_rasi
        deg_in_sun_rasi = sun_norm - sun_rasi * 30.0
        tamil_day = int(deg_in_sun_rasi) + 1

    m_ta, m_en, ruthu_ta, ruthu_en = TAMIL_MONTHS[calendar_rasi]

    # Tamil Year (Prabhava 60-year cycle: 1987-88 = Prabhava index 0)
    solar_year = eff_date.year
    # Solar year starts in Chithirai (calendar_rasi == 0). Before Mesha Sankranti (Jan-Apr, Margazhi..Panguni), belongs to previous Tamil year
    tamil_solar_year = solar_year - 1 if calendar_rasi in (8, 9, 10, 11) and eff_date.month <= 4 else solar_year
    cycle_idx = (tamil_solar_year - 1987) % 60
    ty_ta, ty_en = PRABHAVA_60_YEARS[cycle_idx]

    # Ayanam: Dakshinayanam when Sun is in Kadagam..Dhanusu (rasi 3..8), Uttarayanam in Makaram..Mithunam
    if 3 <= sun_rasi <= 8:
        ay_ta, ay_en = "தக்ஷிணாயனம்", "Dakshinayanam"
    else:
        ay_ta, ay_en = "உத்தராயணம்", "Uttarayanam"

    # Thithi (12° elongation)
    diff = normalize_deg(moon_norm - sun_norm)
    thithi_idx = int(diff // 12.0)  # 0..29
    if thithi_idx < 15:
        pak_ta, pak_en = "சுக்ல பட்சம் (வளர்பிறை)", "Shukla Paksha (Waxing)"
        t_ta, t_en = THITHI_NAMES[thithi_idx]
    else:
        pak_ta, pak_en = "கிருஷ்ண பட்சம் (தேய்பிறை)", "Krishna Paksha (Waning)"
        krishna_pos = thithi_idx - 15
        t_ta, t_en = THITHI_NAMES[15] if krishna_pos == 14 else THITHI_NAMES[krishna_pos]

    # Nakshatra & Pada
    _nak_idx, nak_ta, nak_en, pada = nakshatra_from_longitude(moon_norm)

    # Yogam ((Sun + Moon) / 13°20')
    y_idx = int(normalize_deg(sun_norm + moon_norm) // (360.0 / 27.0)) % 27
    y_ta, y_en = YOGAM_NAMES[y_idx]

    # Karanam (6° half-thithi, 0..59)
    kar_idx = int(diff // 6.0) % 60
    if kar_idx in FIXED_KARANAS:
        k_ta, k_en = FIXED_KARANAS[kar_idx]
    else:
        k_ta, k_en = MOVABLE_KARANAS[(kar_idx - 1) % 7]

    return PanchangamDetails(
        weekday_ta=w_ta,
        weekday_en=w_en,
        tamil_year_ta=ty_ta,
        tamil_year_en=ty_en,
        tamil_month_ta=m_ta,
        tamil_month_en=m_en,
        tamil_day_approx=tamil_day,
        ayanam_ta=ay_ta,
        ayanam_en=ay_en,
        ruthu_ta=ruthu_ta,
        ruthu_en=ruthu_en,
        paksham_ta=pak_ta,
        paksham_en=pak_en,
        thithi_ta=t_ta,
        thithi_en=t_en,
        thithi_end_time="Calculated at birth instant",
        nakshatra_ta=nak_ta,
        nakshatra_en=nak_en,
        pada=pada,
        nakshatra_end_time="Calculated at birth instant",
        yogam_ta=y_ta,
        yogam_en=y_en,
        yogam_end_time="Calculated at birth instant",
        karanam_ta=k_ta,
        karanam_en=k_en,
        karanam_end_time="Calculated at birth instant",
        sunrise=sunrise_str,
        sunset=sunset_str,
        verified=verified,
        notes=notes,
    )
