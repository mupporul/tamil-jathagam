# Authentic Vakya Panchangam Sources, Constants & Audit Report

## 1. Original Primary Sources & Critical Editions

1. ***Sūrya Siddhānta*** — Translated with notes by **Rev. Ebenezer Burgess**, *Journal of the American Oriental Society*, Vol. 6 (1860).
   - Chapter I (*Madhyamādhikāra*): Mahāyuga civil days (`1,577,917,828`), sidereal revolutions per `4,320,000` years, and planetary apogees (*Mandocca*).
   - Chapter II (*Spaṣṭādhikāra*): Variable even/odd quadrant **Manda** and **Śīghra** epicycle circumferences (*Paridhi*), Manda-phala & Śīghra-phala iterative equations.
   - Chapter III (*Tripraśnādhikāra*): Equatorial rising times (**Lankodaya**: `1670, 1795, 1935` asus) and **Carakhaṇḍa** ascensional differences using obliquity $\varepsilon = 24^\circ$.
2. ***Vākyakaraṇa*** (c. 1282 CE) with Sundararāja's *Laghuprakāśikā* — Critically edited by **Prof. T. S. Kuppanna Sastri & K. V. Sarma**, Kuppuswami Sastri Research Institute (KSRI), Madras, 1962.
   - Appendix I: 248 Kaṭapayādi *Candravākyāni* (attributed to Vararuci).
   - Appendix III: *Kujādi-pañcagraha-mahāvākyāni* (synodic tables & Parahita/Vakya *Bīja* adjustments).
3. **Haridatta, *Grahacāranibandhana* (683 CE)** — Critically edited by **K. V. Sarma**, Madras, 1954 (*Parahita* system & *Śakābda* Bīja foundation).
4. **Robert Sewell & Śaṅkara Bālakṛṣṇa Dīkṣit**, *The Indian Calendar*, London, 1896.

## 2. Meaning & Application of Each Constant

| Component | Source & Value | Astronomical Role |
|---|---|---|
| **Kali Ahargaṇa** | `JD_Ujjain - 588465.5` (Feb 18, 3102 BCE Ujjain 00:00 Mean Time) | Elapsed days from Kali Epoch used for independent Siddhāntic mean motion calculation. |
| **Mahāyuga Ratio** | `1,577,917,828` civil days / `4,320,000` solar years | Computes sidereal mean (*Madhyama*) longitudes of Sun, Moon, Mars, Jupiter, Saturn, Rahu, and Śīghrocca of Mercury & Venus. |
| **Mandocca (Apogee)** | Sun `77°`, Mars `130°`, Merc `220°`, Jup `171°`, Ven `79°49'`, Sat `236°37'`, Moon revolves `488,203 / Mahāyuga` | Reference apogee point from which the Manda anomaly (*kendra*) is measured. |
| **Manda Epicycle** | Sun `14°/13°40'`, Moon `32°/31°40'`, Mars `75°/72°`, Merc `30°/28°`, Jup `33°/32°`, Ven `12°/11°`, Sat `49°/48°` | Corrects orbital eccentricity (*Mandaphala* / Equation of Center), varying smoothly between even ($0^\circ,180^\circ$) and odd ($90^\circ,270^\circ$) quadrants. |
| **Śīghra Epicycle** | Mars `235°/232°`, Merc `133°/132°`, Jup `70°/72°`, Ven `262°/260°`, Sat `39°/40°` | Transforms heliocentric-equivalent solar anomaly into geocentric *Sphuṭa* longitude (produces planetary stations & retrogradation). |
| **Lankodaya & Carakhaṇḍa** | Equator rising asus `1670, 1795, 1935` (sum `21,600`), $\varepsilon = 24^\circ$ | Derives local oblique rising durations (*Rasimana*) for any birthplace latitude $\varphi$ via $\sin\delta = \sin\lambda\sin 24^\circ$, $\text{cara} = \arcsin(\tan\delta\tan\varphi)$. |
| **Vararuci 248 Vākyas** | 248 Kaṭapayādi entries over 9 anomalistic months (`#1 = 12°03'`, `#247 = 15°41'`, `#248 = 27°44'`) | Pre-computed daily lunar longitudes avoiding full trigonometric *Mandaphala* loops. |
| **Bīja Saṃskāra** | Edition-specific epoch/secular adjustment | Small corrections applied by Tamil Pañcāṅgam traditions (*Pambu*, *Sabha*, *Arcot*, *Vasan*) to keep *Vākyakaraṇa* aligned over centuries. |

## 3. Honesty & Verification Audit Matrix

- **Verified & Active (`parahita_sakabda_444_bija.json`, `surya_siddhanta_manda_sighra.json`, `vakya_lagna_rasimana.json`)**:
  - **Āryabhaṭīya Audayika** epoch (`JD 588465.75`, `1,577,917,500` civil days / Mahāyuga), Āryabhaṭa *Mandocca* apogees, *Gītikāpāda* vv. 10–11 variable Manda/Śīghra epicycles, and **Haridatta's *Grahacāranibandhana* (683 CE) Śakābda 444 Bīja** (`-9/85` Moon, `-65/134` Moon Apogee, `-13/32` Rahu, `+45/235` Mars, `+420/235` Mercury, `-47/235` Jupiter, `-153/235` Venus, `+20/235` Saturn arcmin/yr).
  - **Lankodaya** (`1670, 1795, 1935` asus), *Sāyana Krānti* + *Bhujāntara* (Equation of Time) sunrise/sunset, and sidereal-rate *Carakhaṇḍa Rasimana* Lagna.
- **Partially Verified / Pending Full Table (`vararuci_chandravakya_anchors.json`)**:
  - Five scholarly anchor entries and the mathematical symmetry rule ($\text{Vākya}_i + \text{Vākya}_{248-i} = 27^\circ 44'$) are verified; the remaining 243 entries require digitization from KSRI *Vākyakaraṇa* (1962) Appendix I (`vararuci_chandravakya_248.json`) and are **not fabricated**.
- **Pending Publisher Synodic Vākya Tables (`bija_deg_offsets`)**:
  - While Parahita Śakābda 444 Bīja aligns Sun, Moon, Mars, Jupiter, Saturn, Rahu, Ketu, and Lagna directly with classical Tamil Vakya conventions, edition-specific *Kujādi-pañcagraha* synodic tables (for fine Mercury/Venus offsets across *Pambu*, *Sabha*, *Arcot*, *Vasan*) require explicit edition verification (`vakya_bija_and_mandaphala.json`).
- **Overall Engine Status**: `PARTIAL_UNVERIFIED` — transparently indicated until full 248 Chandravakya & edition-specific Kujādi tables are digitized.
