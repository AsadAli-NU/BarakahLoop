---
title: BarakahLoop
emoji: 🌙
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
short_description: Fund iftar plates, and share what's left.
---

# BarakahLoop

**Fund iftar plates, and share what's left.**

Built for the Ramadan Global Buildathon (December 2026).

Masjids cook iftar for a crowd they have to guess. Donors often don't know which nights still need money, and good leftover food is wasted because nearby people hear about it too late. BarakahLoop covers both problems in one loop:

- **Plate Planner (before iftar).** A masjid posts a night with a plate target and a price per plate. Donors sponsor plates and pay the masjid **directly** by bank transfer, Raast, Easypaisa or JazzCash, then upload proof. The masjid checks its own account and marks each donation Verified or Rejected. **BarakahLoop never processes or holds money.**
- **RizqRelay (after iftar).** The masjid posts safe leftover food. People reserve servings, get a one-time code such as `BL-4821`, and collect the food themselves before a deadline. The masjid enters the code at pickup. There is no delivery and there are no volunteers.

## How judges sign in

No password. On the home page, pick **Masjid**, **Donor** or **Receiver**.

- **Masjid:** you act as the admin of *Masjid Al-Noor, Islamabad*.
- **Donor:** you act as the demo donor *Omar*.
- **Receiver:** you are only asked for a phone number when you reserve.
- **Reset demo data** on the home page restores the sample data.

## Run it locally

```bash
python -m venv .venv
.venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Open http://127.0.0.1:8000. The database (`barakahloop.db`) is created and filled with sample data on the first start.

## Run the tests

```bash
pytest -v
```

There are 85 tests:

- **`tests/test_rules.py`** covers the brief's rules:
  - holding, proving and verifying plates
  - holds expiring after 2 hours
  - unique transaction IDs
  - **atomic reservations**: two requests race for the last servings and only one wins
  - one-time codes
  - expiry and the single 10-minute extension
  - the open-plates limit
  - the price lock
- **`tests/test_edge_cases.py`** covers:
  - deadlines, and nights that are closed, served or cancelled
  - bad input: zero or negative plates, phone numbers, report numbers, stars
  - double submits and resubmission limits
  - other masjids' data and other users' donations or reservations
  - wrong role
  - HTML escaping, upload type and size, redirects to other sites
  - international phone numbers and IBAN checks
  - currency formatting, conversion, and pages working when exchange rates are unavailable
  - local times, country detection and filters
  - optional sign-in and sign-out

## International features

- **Location.** Each masjid has a country, city and location. Lists can be filtered by country and show the visitor's own country first. **Near me** sorts by distance; the device's location is used only in the browser and never sent to the server.
- **Currency.** Each masjid sets its own currency, which is what donors pay in. Prices also show an approximate amount in the visitor's currency, using free public exchange rates (open.er-api.com) cached for 12 hours. If rates are unavailable, only the masjid's currency is shown.
- **Payments.** Masjid settings hold the account title, bank, **IBAN** (checked for typos with the standard mod-97 rule), SWIFT/BIC and local options such as Raast, Easypaisa, JazzCash, DuitNow or Interac. All sample details are labelled SAMPLE.
- **Phones.** Phone numbers are stored in international form (`+923001234567`), with a country code picker.
- **Times.** Times are shown in each masjid's local time.
- **Sign-in.** Optional, with name and phone and no password. Signed-in donors donate as themselves. The demo never requires it.
- **Dark and light mode.** Follows the device setting, with a toggle that remembers your choice.

## Deploy on Render

1. Create a new **Web Service** on Render and connect this GitHub repository.
2. **Build command:** `pip install -r requirements.txt`
3. **Start command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
4. **Environment variables:**
   - `SESSION_SECRET`: any long random string.
   - `PYTHON_VERSION`: `3.12.8`.
5. Free instances sleep when idle, so open the link a minute before judging.

The disk on free hosting may reset. That is fine, because the app reseeds on startup.

## Deploy on Hugging Face Spaces (free, no card)

1. Create a new **Space** with the **Docker** SDK (blank template, free CPU hardware).
2. In the Space's **Settings → Variables and secrets**, add the secret `SESSION_SECRET`.
3. Push this repository to the Space. The `Dockerfile` and the settings at the top of this README do the rest.

The app runs on port 7860.

## How the code is organised

| File | What it does |
|---|---|
| `main.py` | Creates the app, sessions, static files and error pages |
| `models.py` | Database tables (SQLModel) |
| `services.py` | **All business rules** (holds, verification, reservations, expiry, estimates) |
| `seed.py` | Sample data, with times relative to now |
| `routes/` | Pages for each role: `common.py`, `masjid.py`, `donor.py`, `receiver.py` |
| `templates/` | Jinja2 HTML templates |
| `static/` | CSS, logo, the sample receipt and placeholder images |
| `tests/` | pytest tests |

A few design notes:

- **Times** are in Asia/Karachi throughout.
- **Expiry is lazy.** Held donations and late reservations are expired at the start of any request that reads them, so there are no background timers.
- **Atomic reservations.** Reserving starts with a write to the post's row. That takes SQLite's write lock, so a second request waits, then re-checks how many servings are left inside the same transaction.

## What we used

- **FastAPI**, with server-rendered **Jinja2** templates
- **SQLModel** on **SQLite**
- **Bootstrap 5** from a CDN, plus a small custom CSS file
- **Claude Code** (Anthropic) as the AI coding assistant

## Coming next

Urdu, SMS alerts and AI forecasting.
