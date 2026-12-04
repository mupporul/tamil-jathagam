# Deployment & Hosting Guide — Tamil Jathagam Generator

## 1. Prerequisites
- Python **3.10+** (tested on Python 3.11)
- Unicode Tamil TrueType fonts (`NotoSansTamil-Regular.ttf` and `NotoSansTamil-Bold.ttf`, installed automatically via `packages.txt` on Streamlit Cloud or `fonts-noto-core` in Docker)

## 2. Cloud Hosting Options (One-Click from GitHub)

### Option A: Streamlit Community Cloud (Free)
1. Go to [https://share.streamlit.io](https://share.streamlit.io) and sign in with GitHub (`mupporul`).
2. Click **Create app** → **Yup, I have an app**.
3. Select repository `mupporul/tamil-jathagam`, branch `main`, main file path `app.py`.
4. Click **Deploy** (`requirements.txt` and `packages.txt` install `pyswisseph`, `reportlab`, and Noto Tamil fonts automatically).

### Option B: Render (Free Web Service via Blueprint)
1. Go to [https://dashboard.render.com/blueprints](https://dashboard.render.com/blueprints).
2. Connect repository `mupporul/tamil-jathagam` (`render.yaml` is included).

### Option C: Docker / Google Cloud Run
```bash
docker build -t tamil-jathagam .
docker run -p 8501:8501 tamil-jathagam
```

## 3. Local Installation
```bash
cd tamil-jathagam
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Swiss Ephemeris Licensing Note
`pyswisseph` uses the Swiss Ephemeris library (AGPLv3 for open-source / commercial license for proprietary closed-source deployments). Ensure compliance with Astrodienst licensing for production hosting.

## 4. Supplying Authentic Vakya Reference Tables
Place verified, legally usable JSON tables inside `data/vakya_tables/`:
- `vararuci_chandravakya_248.json`
- `vakya_bija_and_mandaphala.json`
- `vakya_lagna_rasimana.json`

See `data/vakya_tables/README.md` for exact JSON schemas. Without these verified tables, the Vakya engine flags unverified calculations transparently.

## 5. Running Validation Tests
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## 6. Running Locally
```bash
streamlit run app.py --server.port 8501
```
