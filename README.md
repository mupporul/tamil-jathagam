# தமிழ் ஜாதக கணிப்பான் — Tamil Jathagam Generator (திருக்கணிதம் & வாக்கிய பஞ்சாங்கம்)

Dual-engine bilingual Vedic/Tamil horoscope generator designed to calculate **திருக்கணிதம் (Thirukanitha / Drik Ganita)** and **வாக்கிய பஞ்சாங்கம் (Vakya Panchangam)** **completely independently** from identical birth details, compare exact planetary/Dasa/Panchangam differences side by side, and export Unicode Tamil PDF/JSON reports with **zero client data storage** (100% stateless in-memory processing).

## Architecture

```
tamil-jathagam/
├── app.py                        # Bilingual (தமிழ் / English) Streamlit UI (8 stateless views)
├── api_bridge.py                 # Stateless JSON HTTP / CLI bridge (/calculate & /transit)
├── models/types.py               # Shared data contracts & verification flags
├── geo/places.py                 # Birthplace lookup (Country/State/District/City, lat/lon/TZ/DST)
├── engines/
│   ├── constants.py              # Shared Rasi, Nakshatra, Planet Tamil/English metadata
│   ├── thirukanitha.py           # Independent Drik Ganita engine (Swiss Ephemeris)
│   └── vakya.py                  # Independent Surya Siddhanta + Lankodaya/Carakhanda engine
├── charts/south_indian.py        # D1 Rasi & D9 Navamsa South Indian square chart renderer
├── transit/                      # கோச்சார சனி & குரு பார்வை பகுப்பாய்வு (Transit Aspect Analysis)
│   ├── graha_drishti.py          # Configurable Parashari Graha Drishti (Saturn 3/7/10, Jupiter 5/7/9)
│   ├── transit_saturn.py         # Independent Transit Saturn + Rasi entry/exit & retrograde scanner
│   ├── transit_jupiter.py        # Independent Transit Jupiter engine wrapper
│   ├── transit_analysis.py       # Natal House vs Planet aspects & Tamil Q&A interpretation
│   ├── transit_chart.py          # Interactive SVG South Indian chart with directional aspect arrows
│   ├── transit_comparison.py     # 10-row Thirukanitha vs Vakya Transit Aspect comparison
│   └── transit_report.py         # 4 bilingual Unicode Tamil Transit PDF reports (ReportLab)
├── panchangam/tamil_calendar.py  # Tamil Year, Month, Day, Ayanam, Ruthu, Paksham, Thithi, Yoga, Karana
├── dasa/vimshottari.py           # Independent 120-year Vimshottari Mahadasa & Antardasa/Bhukti
├── comparison/diff_engine.py     # Side-by-side comparison & degree/arcsecond delta highlighter
├── pdf/jathagam_pdf.py           # ReportLab Unicode Tamil PDF generator (NotoSansTamil)
├── data/vakya_tables/            # Verified historical Surya Siddhanta / Rasimana JSON tables & audit docs
├── scripts/run_sample_comparison.py
└── tests/                        # Unit & validation suite (test_validation.py, test_transit.py)
```

## Astronomical & Verification Policy

1. **Zero Mixing**: `ThirukanithaEngine` and `VakyaEngine` never share planetary calculation logic or silently fall back to each other. Transit Saturn (`கோச்சார சனி`) and Transit Jupiter (`கோச்சார குரு`) always evaluate strictly through each chart's own engine.
2. **Parashari Graha Drishti Convention**: Aspects count clockwise inclusively from the transit planet's occupied Rasi (`(source + aspect - 1) % 12`) — Saturn (3, 7, 10) and Jupiter (5, 7, 9) by default (configurable to 7th-only), strictly distinct from Jaimini Rasi Drishti.
3. **Zero Client Storage**: Birth details remain strictly in transient memory; nothing is written to SQLite or server disk.
4. **Vakya Engine Honesty Status (`PARTIAL_UNVERIFIED`)**:
   - **Verified & Active**: Classical *Sūrya Siddhānta* (Burgess 1860, Ch. I–II) Mandaphala & Śīghraphala epicycles, and Ch. III Lankodaya (`1670/1795/1935` asus) + Carakhaṇḍa ($\varepsilon = 24^\circ$) Rasimana Lagna.
   - **Pending Source Digitization & Validation**: Full 248-entry Vararuci *Chandravākyāni* (`vararuci_chandravakya_248.json`), edition-specific Tamil *Bīja* corrections (*Pambu* / *Sabha* / *Arcot* / *Vasan*), and Vakya Rasi entry/exit transit calendars are marked unavailable until verified printed Pañcāṅgam validation is completed. See `data/vakya_tables/VAKYA_SOURCES_AND_CONSTANTS.md`.

