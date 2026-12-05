# Vākyakaraṇa (1962 KSRI Critical Edition) — Source Research, Transcription & Engine Audit

## 1. Primary Historical Reference
- **Text**: *Vākyakaraṇa* (with the *Laghuprakāśikā* commentary of Sundararāja)
- **Editors**: T. S. Kuppanna Sastri and K. V. Sarma
- **Publisher / Year**: The Kuppuswami Sastri Research Institute (KSRI), Madras, 1962
- **Reference PDF**: `VakyaKarana-LaghuParkasikaVyakhya-Ed-KuppannaSastri-SarmaKV-1962.pdf`
- **Page Numbering Map**:
  - Front matter / Introduction: printed Roman numerals (`i–xvi`) -> `PDF pp. 8–23` (Table II & III on book `p. xii` = `PDF p. 19`).
  - Sanskrit text & *Laghuprakāśikā* + Appendices: `PDF page = Printed book page + 37`.
  - Translation & Notes (Ch. I–III, Worked Examples 1–18): `PDF page = Printed book page + 37`.

| Dataset / Section | Printed Book Pages | PDF Pages | Entries | File Output |
| :--- | :--- | :--- | :---: | :--- |
| Intro Tables II & III (Revolutions & Epicycles) | `pp. xi–xii` | `PDF pp. 18–19` | Constants | `vakya_kujādi_tables.json` |
| Ch. I Rules: Sun (*Bhūpajña*), *Bhujāntara*, Moon, Rāhu | `pp. 1–20` (Trans. `250–257`) | `PDF pp. 40–59` (`287–294`) | 37 + 12 + formulas | `vakya_kujādi_tables.json` |
| Ch. II Rules & *Śodhya / Maṇḍala / Dhruva* Boxes | `pp. 46–56` (Trans. `257–266`) | `PDF pp. 85–95` (`294–303`) | 5 boxes + rules | `vakya_kujādi_tables.json` |
| Ch. III Rules: Trepidation Ayanāṃśa & 15° Sine Segments | `pp. 267–268` (Trans.) | `PDF pp. 304–305` | Formulas | `vakya_kujādi_tables.json` |
| Appendix II — *Candra-Vākyāni* (Vararuci) | `pp. 125–134` | `PDF pp. 162–171` | **248** | `vararuci_chandravakya_248.json` |
| Appendix III — *Kuja-Mahāvākyāni* (Mars, 15 × 38) | `pp. 135–164` | `PDF pp. 172–201` | **570** | `vakya_kujādi_tables.json` |
| Appendix III — *Budha-Mahāvākyāni* (Mercury, 22 × 24) | `pp. 165–193` | `PDF pp. 202–230` | **528** | `vakya_kujādi_tables.json` |
| Appendix III — *Guru-Mahāvākyāni* (Jupiter, 11 × 21) | `pp. 194–206` | `PDF pp. 231–243` | **231** | `vakya_kujādi_tables.json` |
| Appendix III — *Śukra-Mahāvākyāni* (Venus, 5 × 39) | `pp. 207–217` | `PDF pp. 244–254` | **195** | `vakya_kujādi_tables.json` |
| Appendix III — *Śani-Mahāvākyāni* (Saturn, 29 × 19) | `pp. 218–249` | `PDF pp. 255–286` | **551** | `vakya_kujādi_tables.json` |
| **Total Transcribed Vākya Records** | `pp. 125–249` | `PDF pp. 162–286` | **2,323** | 2 JSON datasets |

---

## 2. Original Units, Traditional Notation & Encoding
1. **Angular Units (`r`, `°`, `'`)**: Printed as `rāśi` (`0–11`, where `1 rāśi = 30°`), `aṃśa`/degrees (`0–29`), and `kalā`/arcminutes (`0–59`). Time subdivisions in *Śodhya* and *Maṇḍala* counts are `dināni` (civil days) and `nāḍikāḥ` (`60 nāḍikās = 1 day`; `60 vināḍīs = 1 nāḍikā`).
2. **Kaṭapayādi System (`कटपयादि`)**: Every Sanskrit *vākya* phrase phonetically encodes the positional longitude (`min, deg, rāśi` read right-to-left) and, in its final syllable(s), the *Dhruva* or *Saṃskāra-varṇa* multiplier (`II.3–9`, book `pp. 257–258` = `PDF pp. 294–295`).
3. **Sign & *Saṃskāra-varṇa* Rules (`II.3–9`)**:
   - **Short final vowel** (`अ, इ, उ, ऋ` etc.) = **negative** (`-`); **long vowel / anusvāra / visarga** = **positive** (`+`).
   - **Mars**: Last **2 syllables** give a single signed arcminute-per-degree rate.
   - **Mercury, Jupiter, Saturn**: Last **1 syllable** gives a single signed arcminute-per-degree rate.
   - **Venus**: Last **2 syllables** are **two separate 1-syllable rates** — the first used when *Total Dhruva* is positive (`+`), the second when negative (`-`). Moreover, if a syllable's consonant lies in the 9-letter retroflex/dental *ṭa*-to-*dha* series (`ट ठ ड ढ ण त थ द ध` -> `1..9`), **its numerical value is halved** (`+0.5, +1.5, +2.5, ..., -7.5`), matching all printed half-values (`½`) in Appendix III (`book pp. 207–217`).
4. **Heliacal & Stationary Markers**: `(उदयः)` *udaya*, `(अस्तम्)` *astam*, `(वक्रः)` *vakra* (retrograde station), `(निवृत्तिः)` *nivṛtti* (direct station). Manuscripts `A, B, C, D, E` sometimes insert *prāg/paścād udaya/astam* at standard days noted in `ms_variants` and `standard_visibility_events`.

---

## 3. Calculation Methods & Corrections (Ch. I–III)

### 3.1 True Sun (*I.4b–8*, `book pp. 252–255 / PDF pp. 289–292`)
- Elapsed days `(d, n, v)` since *Meṣa Saṅkramaṇa* (`1°/day` approximate Sun = `d° n' v"`).
- Subtract interpolated value from the 37-entry *Bhūpajña* table (10-day tabular equation of centre in arcminutes: `14, 32, ..., 322`).
- Apply **Local True Sunrise reduction (`I.14b–17a`)**: `vināḍīs = ½ Cara + Deśāntara (yojanas / 55, + west / − east of Ujjain) + Bhujāntara` (`+16, +7, -5, -15, -21, -21, -14, -6, +4, +14, +20, +21` interpolated across Rāśi ends), then multiply total vināḍīs by daily solar speed in degrees to get arcseconds (`Ex 2` & `Ex 4`: `5r 23° 28' 33"` -> `5r 23° 27' 59"`).

### 3.2 True Moon (*I.9–14a*, `book pp. 253–254 / PDF pp. 290–291`)
1. Subtract Śodhya `1,600,984` from Kali *ahargaṇa*.
2. Divide sequentially by `12,372` (*kalādi* quotient `q1`, Dhruva `9r 27° 48' 10"`), `3,031` (*devikā* quotient `q2`, Dhruva `11r 7° 31' 1"`), and `248` (*anomalistic* quotient `q3`, Dhruva `0r 27° 44' 6"`), leaving remainder `r3` (`1..248`).
3. Sum `q1*D1 + q2*D2 + q3*D3 + Base_Dhruva (7r 2° 0' 7")` + `Candravakya[r3]`. (If `r3 == 0`, add `0`; note 248-day anomaly advances `27°44'` per 248d cycle).
4. **Gati (Velocity) Correction (`I.12–14a`)**: `vināḍīs = 32*q3 - 8*q2`; `corr_arcsec = vināḍīs * (daily_motion_deg - 13° 11')`. Reproduces Worked Example 3 (`Kali 1844004`: `4r 11° 17' 32"`) to `0"`.

### 3.3 Rāhu (*I.17b–19a*, `book p. 256 / PDF p. 293`)
- `rem = Kali - 1,600,066`.
- Deduct `rem * 9 / 169,809` days (note 1962 ed. query `? 169,804`).
- Take remainder modulo `6,792` days; linear retrograde motion `(mod_days / 6792) * 360°`, subtracted from `12r (360°)`. Reproduces Worked Example 5 (`Kali 1844004`: `1r 01° 06' 34"`) to `0"`.

### 3.4 Five Tārāgrahas (`Ch. II.1–25`, `book pp. 257–266 / PDF pp. 294–303`)
1. Subtract planetary `Śodhya (days, nāḍīs)` from Kali `(days, 0)`.
2. Iteratively divide remainder by chosen `Maṇḍala` intervals (multiples of synodic cycles where planet & Śīghrocca nearly rejoin near Mandocca), accumulating `Total Dhruva = Śodhya_Dhruva + Σ(q_i * Maṇḍala_Dhruva_i)`.
3. Divide final remainder by synodic cycle (`Khaṇḍa = 780, 116, 399, 584, 378`) to get cycle index `1..N` and day `t`.
4. Locate enclosing entries `t_a <= t <= t_b` in that cycle. For `t` before the first entry of a cycle (`II.10–11`), `t_a = 0` uses the **final entry of the preceding cycle** (or planetary **Mandocca** `118°, 210°, 180°, 90°, 236°` in Cycle 1 Day 0 with the *last* cycle's final entry corrector).
5. Apply `Saṃskāra-varṇa` linear perturbation: `V_corr = V_raw + rate * (Total_Dhruva / 60')`, interpolate between `V_corr(t_a)` and `V_corr(t_b)`, and add `Total_Dhruva`.

---

## 4. Generating Astronomy & Intro Table III Erratum Discovery
Testing all **2,075 Kujādi entries** directly against Intro Table II revolutions and Table III epicycles reveals two fundamental historical findings:
1. **Exact Generating Iteration**: All five planets in Appendix III follow **Bhāskara I's *Laghubhāskarīya* IV 4-step order** (`M1/2 -> S1/2 -> M2 -> S2`) using Haridatta's `3°45'` tabular `jyā` (`R = 3438`), initialized at Cycle 1 Day 0 with both Mean and Śīghra longitudes equal to the planet's `Mandocca`.
2. **Intro Table III Print Erratum for Mercury (`book p. xii / PDF p. 19`)**: Intro Table III prints Mercury's odd-quadrant Śīghra Paridhi as `85°30'` (vs even `130°30'`), which generates `252'` (`>4°`) error against Appendix III. Appendix III was actually computed with Āryabhaṭīya's `(even = 139°30', odd = 130°30')`, yielding **`median |err| = 2.60'`, `max = 24.87'`** across all `528` entries.

| Planet | Entries | Cycles × Step | Khaṇḍa | Median \|err\| | Max \|err\| (Verified) | Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| Moon (*Candravākya*) | 248 | 248 × 1d | 248 | `0.00'` symmetry | `0` mismatches | Fixed Day 148 (`4r 26° 27'`) |
| Mars (*Kuja*) | 570 | 15 × 38 | 780 | `1.42'` | `178.77'` (`VIII.550`) | 569/570 `<= 21.41'` |
| Mercury (*Budha*) | 528 | 22 × 24 | 116 | `2.60'` | `24.87'` | `0` outliers > `30'` |
| Jupiter (*Guru*) | 231 | 11 × 21 | 399 | `0.75'` | `21.49'` | `0` outliers > `30'` |
| Venus (*Śukra*) | 195 | 5 × 39 | 584 | `2.13'` | `60.31'` (`IV.276`) | 194/195 `<= 11.62'` |
| Saturn (*Śani*) | 551 | 29 × 19 | 378 | `0.67'` | `19.26'` | `0` outliers > `30'` |

---

## 5. Complete Errata & Anomalies Preserved From the 1962 Edition

Every entry below preserves both the verbatim **1962 printed** value (`printed`) and the Kaṭapayādi/computational **verified** value (`verified`) without overwriting manuscript evidence:

1. **Appendix II (*Candra-Vākya*)**:
   - **Day 148 (`p. 130 / PDF 167`)**: `साम्प्रतं रविः` prints `4 26 17`; Kaṭapayādi + symmetry (`D100 + D148 = 0r 27° 44'`) -> verified **`4r 26° 27'`**.
   - **Day 183 (`p. 132 / PDF 169`)**: Days column misprints `188` for `183`; running headers on `pp. 133–134` shift by 2.
2. **Mars**:
   - **`II.410` (`p. 138 / PDF 175`)**: Editor flags `कठिना ?` and `+5 (? ?)`; Haridatta gives `1r 11° 43'`.
   - **`VIII.550` (`p. 150 / PDF 187`)**: `सामगानाः प्राज्ञाः` (`0 3 57`) matches Kaṭapayādi but differs `+178.8'` from Haridatta (`0r 0° 58'`), indicating a shared MS archetype anomaly. Preserved as transmitted.
   - **`VIII.570` (`p. 150 / PDF 187`)**: Prints `0 18 24`; Kaṭapayādi (`कु=1, ङ्गी=3`) & Haridatta (`0r 13° 25'`) -> verified **`0r 13° 24'`**.
   - **`XIV.80` (`p. 160 / PDF 197`)**: Editor queries `58 (?7)`; Haridatta `3r 2° 5'` supports `58'`.
   - **`XV.330` (`p. 163 / PDF 200`)**: Prints `9 9 0` (`नानाघना`); MSS `A,B,D नानादाना` (`दा=8`) & Haridatta (`9r 8° 2'`) -> verified **`9r 8° 0'`**.
3. **Mercury**:
   - **`IV.86` (`p. 169 / PDF 206`)**: Prints impossible **`8 41 48`** -> verified **`8r 14° 48'`**.
   - **`VI.58` (`p. 171 / PDF 208`)**: Prints impossible **`4 33 18`** -> verified **`4r 3° 18'`**.
   - **`VIII.24` (`p. 174 / PDF 211`)**: Prints `10 26 15`; Kaṭapayādi (`ध=9, रा=2`) -> verified **`10r 29° 15'`**.
   - **`IX.66 udaya` (`p. 176 / PDF 213`)**: Event row prints day `60` for `66`.
4. **Jupiter**:
   - **`VI.369` (`p. 200 / PDF 237`)** & **`XI.399` (`p. 206 / PDF 243`)**: Days columns misprint `363` and `339`.
   - **`IX.309` (`p. 204 / PDF 241`)**: Prints `3 15 20`; Kaṭapayādi (`ई=0, शो=5 -> 50'`) -> verified **`3r 15° 50'`**.
   - **`X.289` (`p. 205 / PDF 242`)**: Prints `4 14 13` (dittography from `X.269`); Kaṭapayādi (`मा=5, न्यो=1`) -> verified **`4r 15° 13'`**.
   - **`X.399` (`p. 205 / PDF 242`)**: Prints `4 3 42`; Kaṭapayādi (`शि=5, व=4`) -> verified **`5r 3° 42'`**.
5. **Venus**:
   - **`II.320` (`p. 210 / PDF 247`)**: Prints `7 11 19`; Kaṭapayādi (`लो=3, के=1`) -> verified **`7r 13° 19'`**.
   - **`IV.276` (`p. 214 / PDF 251`)**: `प्रज्ञाशयानां पाठेच्छा` prints `10 15 2` vs Haridatta `10r 16° 2'` (`-60.3'`, archetype `श=5` for `ष=6` near stationary point); preserved as printed.
   - **Typographical Days/Colophon**: `III.544` prints `545`; `IV` colophon prints `93` for `39`; `V.252` prints `222`; `V.297 udaya` prints `197`.
6. **Saturn**:
   - **`X.348` (`p. 228 / PDF 265`)**: Prints `10 21 35` -> verified **`11r 21° 35'`**.
   - **`XV.60` (`p. 233 / PDF 270`)**: Prints `2 29 45` -> verified **`1r 29° 45'`**.
   - **`XXI.318` (`p. 240 / PDF 277`)**: Prints `6 23 37` -> verified **`4r 23° 37'`**.
   - **`XIV.130 / 248` (`p. 232 / PDF 269`)**: `(निवृत्तिः)` misprinted at D130 (`vakra`) and omitted at D248 (`nivrtti`).
   - **`XX.363` & `XXI.363` astam (`pp. 239–240`)**: Days columns print `336` and `368`.
   - **`XXI.378` (`p. 240` vs Ex 10 `p. 262`)**: Text prints `4r 29° 24'`, Ex 10 quotes `4r 29° 44'`.

---

## 6. Missing Tables, Constants & Publisher Conventions (`Task 9`)
1. **Modern Tamil Vākya Panchangam Secular *Bīja***: The ~1180–1282 CE *Vākyakaraṇa* uses fixed Parahita/*Vāgbhava* mean-motion counts (`Table II`) and trepidation Ayanāṃśa (`III.1`), whereas modern printed Tamil Vākya Panchangams (Pambu, Sringeri, Sabhapati, Ahobila Mutt) apply publisher-specific **bīja updates** (`vakya_bija_and_mandaphala.json`) to Moon, Apogee, Nodes, and Mercury/Venus for 20th–21st century alignment. Those proprietary publisher tables are **not** in the 1962 *Vākyakaraṇa* PDF.
2. **Ch. III Cara / Lagna Tables**: *Carakhaṇḍa* oblations and place-specific *Rāśimāna* depend on local equinoctial shadow (`III.6`), already parameterized in `vakya_lagna_rasimana.json`.
3. **Retrograde Fine-Interpolation**: While daily vākya intervals match *Laghubhāskarīya* IV to `<2.6'` median, stationary *vakra/nivṛtti* crossings in Ch. II (`p. 49 / PDF 88`) require sub-interval finite differences across the enclosing vākyas.

---

## 7. Audit of Existing `engines/vakya.py` Engine (`Task 10`)
- **`_apply_chandravakya_table` (before integration)**: Checked `table.get("vakyas")` expecting 248 direct ecliptic longitudes from `anchor_ahargana` — **incompatible** with Vararuci's 248-day anomalistic cycle unless reduced first by `1600984 / 12372 / 3031` Dhruva arithmetic + `I.12–14a` *gati* correction.
- **`_compute_sphuta_planets`**: Uses Āryabhaṭīya + Haridatta Śakābda 444 continuous analytical iteration (`s1 -> m1 -> m2 -> s2`), which aligns well with ICS *Parahita 444* benchmarks (`1954, 1976, 1980, 2006, 2026`), and does **not** yet expose the discrete Ch. I–II *Vākyakaraṇa* lookup algorithm over `vararuci_chandravakya_248.json` and `vakya_kujādi_tables.json`.
- **Integration Strategy**:
  1. Keep `VakyaEngine.calculate()` on the verified `Parahita 444` baseline so all existing ICS benchmarks remain invariant (`Zero Regression`), while clearing `PENDING_FULL_248_CHANDRAVAKYA_TABLE` once `vararuci_chandravakya_248.json` is present and keeping `VerificationStatus.PARTIAL_UNVERIFIED` (`PENDING_TAMIL_PUBLISHER_BIJA_AND_BENCHMARK`) honest until publisher *bīja* tables are supplied.
  2. Expose pure-Python *Vākyakaraṇa* Ch. I–II lookup evaluators (`load_chandravakya_248()`, `load_kujadi_tables()`, `compute_vakyakarana_sun()`, `compute_vakyakarana_moon()`, `compute_vakyakarana_rahu()`, `compute_vakyakarana_planet()`) backed strictly by these two verified JSON files.
