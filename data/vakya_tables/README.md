# Authentic Vakya Reference Tables (`data/vakya_tables/`)

This directory is dedicated strictly to **authentic, legally usable Vakya Panchangam reference tables** (for example: Subramanya Sastri / Pambu / Sringeri / Vasan Vakya Panchangam conventions).

Per the strict accuracy specification:
- **Never** substitute Thirukanitha (Drik Ganita) positions into the Vakya engine.
- **Never** invent or hardcode unverified Vakya correction constants.

## Required Reference Table Files

1. `vararuci_chandravakya_248.json`
   - Exact 248-day Vararuci Chandravakya cycle (248 daily lunar longitudes in degrees/arcminutes/arcseconds + epoch anchor date & longitude).
2. `vakya_bija_and_mandaphala.json`
   - Documented Surya Siddhanta / Vakya Mandocca, Sighrocca, Mandaphala, Sighraphala, and publisher-specific Bija constants for Sun, Mars, Mercury, Jupiter, Venus, Saturn, and Nodes.
3. `vakya_lagna_rasimana.json`
   - Traditional Tamil Rasimana rising durations (in Nazhigai / Vinazhigai or degrees) for Lagna & Bhava calculations plus Desantara (longitude) correction parameters.

When these files are absent, `VakyaEngine` transparently flags `SOURCE_DATA_REQUIRED` / `PARTIAL_UNVERIFIED` in the UI, comparison view, and PDF reports.
