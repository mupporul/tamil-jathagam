# தமிழ் ஜாதக கணிப்பான் — Tamil Jathagam Generator (திருக்கணிதம் & வாக்கிய பஞ்சாங்கம்)

Dual-engine Vedic/Tamil horoscope generator designed to calculate **திருக்கணிதம் (Thirukanitha / Drik Ganita)** and **வாக்கிய பஞ்சாங்கம் (Vakya Panchangam)** **completely independently** from identical birth details, compare exact astronomical and Dasa differences side by side, persist records in SQLite, and export Unicode Tamil PDF reports.

## Architecture (Phases 1–10)

```
tamil-jathagam/
├── app.py                      # Bilingual (தமிழ் / English) Streamlit UI (8-item menu)
├── api_bridge.py               # JSON HTTP / CLI bridge for future mupporul integration
├── models/types.py             # Shared data contracts & verification flags
├── geo/places.py               # Birthplace lookup (Country/State/District/City, lat/lon/TZ/DST)
├── db/schema.sql & storage.py  # SQLite persistence for birth charts & comparison snapshots
├── engines/
│   ├── constants.py            # Shared Rasi, Nakshatra, Planet Tamil/English metadata
│   ├── thirukanitha.py         # Independent Drik Ganita engine (Swiss Ephemeris)
│   └── vakya.py                # Independent Traditional Vakya engine + reference table loader
├── charts/south_indian.py      # D1 Rasi & D9 Navamsa South Indian square chart renderer
├── panchangam/tamil_calendar.py# Tamil Year, Month, Day, Ayanam, Ruthu, Paksham, Thithi, Yoga, Karana
├── dasa/vimshottari.py         # Independent 120-year Vimshottari Mahadasa & Antardasa/Bhukti
├── comparison/diff_engine.py   # Side-by-side comparison & arcminute/degree delta highlighter
├── pdf/jathagam_pdf.py         # ReportLab Unicode Tamil PDF generator (NotoSansTamil)
├── data/vakya_tables/          # Authentic Vakya Panchangam reference JSON tables
└── tests/test_validation.py    # Validation & unit test suite
```

## Important Astronomical & Verification Policy

1. **Zero Mixing**: `ThirukanithaEngine` and `VakyaEngine` never share planetary calculation logic or silently fall back to each other.
2. **Authentic Reference Transparency**:
   - **Thirukanitha** requires `pyswisseph` (`swisseph`) with Lahiri/Chitrapaksha (or KP/Raman) Ayanamsa.
   - **Vakya** separates traditional Kali Ahargana / Surya Siddhanta base rules from publisher-specific Vakya tables (`data/vakya_tables/`). Any unbundled authentic table (e.g., 248 Vararuci Chandravakyas, publisher Bija corrections, Rasimana rising tables) is **explicitly flagged** in the UI, comparison output, and PDF rather than fabricating or silently assuming unverified values.
