"""Countries, phone codes and currencies used for the international features.

Only plain data and small helpers live here (no database).
"""

# code: (name, phone dial code, currency, time zones used to guess the visitor's country)
COUNTRIES = {
    "PK": ("Pakistan", "92", "PKR", ["Asia/Karachi"]),
    "IN": ("India", "91", "INR", ["Asia/Kolkata", "Asia/Calcutta"]),
    "BD": ("Bangladesh", "880", "BDT", ["Asia/Dhaka"]),
    "AF": ("Afghanistan", "93", "AFN", ["Asia/Kabul"]),
    "SA": ("Saudi Arabia", "966", "SAR", ["Asia/Riyadh"]),
    "AE": ("United Arab Emirates", "971", "AED", ["Asia/Dubai"]),
    "QA": ("Qatar", "974", "QAR", ["Asia/Qatar"]),
    "KW": ("Kuwait", "965", "KWD", ["Asia/Kuwait"]),
    "OM": ("Oman", "968", "OMR", ["Asia/Muscat"]),
    "BH": ("Bahrain", "973", "BHD", ["Asia/Bahrain"]),
    "JO": ("Jordan", "962", "JOD", ["Asia/Amman"]),
    "EG": ("Egypt", "20", "EGP", ["Africa/Cairo"]),
    "MA": ("Morocco", "212", "MAD", ["Africa/Casablanca"]),
    "NG": ("Nigeria", "234", "NGN", ["Africa/Lagos"]),
    "KE": ("Kenya", "254", "KES", ["Africa/Nairobi"]),
    "ZA": ("South Africa", "27", "ZAR", ["Africa/Johannesburg"]),
    "TR": ("Turkey", "90", "TRY", ["Europe/Istanbul", "Asia/Istanbul"]),
    "MY": ("Malaysia", "60", "MYR", ["Asia/Kuala_Lumpur", "Asia/Kuching"]),
    "ID": ("Indonesia", "62", "IDR", ["Asia/Jakarta", "Asia/Makassar", "Asia/Jayapura", "Asia/Pontianak"]),
    "SG": ("Singapore", "65", "SGD", ["Asia/Singapore"]),
    "GB": ("United Kingdom", "44", "GBP", ["Europe/London"]),
    "DE": ("Germany", "49", "EUR", ["Europe/Berlin"]),
    "FR": ("France", "33", "EUR", ["Europe/Paris"]),
    "NL": ("Netherlands", "31", "EUR", ["Europe/Amsterdam"]),
    "US": ("United States", "1", "USD", ["America/New_York", "America/Chicago", "America/Denver",
                                         "America/Los_Angeles", "America/Phoenix", "America/Detroit"]),
    "CA": ("Canada", "1", "CAD", ["America/Toronto", "America/Vancouver", "America/Edmonton",
                                  "America/Winnipeg", "America/Halifax"]),
    "AU": ("Australia", "61", "AUD", ["Australia/Sydney", "Australia/Melbourne", "Australia/Perth",
                                      "Australia/Brisbane", "Australia/Adelaide"]),
}

# currency: symbol shown before the amount
CURRENCY_SYMBOLS = {
    "PKR": "Rs ", "INR": "₹", "BDT": "৳", "AFN": "AFN ", "SAR": "SAR ", "AED": "AED ", "QAR": "QAR ",
    "KWD": "KWD ", "OMR": "OMR ", "BHD": "BHD ", "JOD": "JOD ", "EGP": "E£", "MAD": "MAD ",
    "NGN": "₦", "KES": "KSh ", "ZAR": "R ", "TRY": "₺", "MYR": "RM ", "IDR": "Rp ", "SGD": "S$",
    "GBP": "£", "EUR": "€", "USD": "$", "CAD": "CA$", "AUD": "A$",
}
CURRENCIES = sorted(CURRENCY_SYMBOLS)

DEFAULT_COUNTRY = "PK"


def country_name(code: str) -> str:
    return COUNTRIES.get(code, (code,))[0]


def dial_code(code: str) -> str:
    return COUNTRIES.get(code, COUNTRIES[DEFAULT_COUNTRY])[1]


def currency_for(code: str) -> str:
    return COUNTRIES.get(code, COUNTRIES[DEFAULT_COUNTRY])[2]


def country_from_timezone(tz: str) -> str | None:
    """Guess a country from the browser's time zone, e.g. 'Europe/London' -> 'GB'."""
    for code, (_, _, _, zones) in COUNTRIES.items():
        if tz in zones:
            return code
    return None


def money(amount, currency: str = "PKR", approx: bool = False) -> str:
    """Rs 300, £3, $1,250 ... Large amounts get thousands separators."""
    if amount is None:
        return ""
    symbol = CURRENCY_SYMBOLS.get(currency, currency + " ")
    if isinstance(amount, float) and not amount.is_integer():
        text = f"{amount:,.2f}" if amount < 100 else f"{amount:,.0f}"
    else:
        text = f"{int(amount):,}"
    return ("≈ " if approx else "") + symbol + text


# ---------------- Phone numbers ----------------
def normalize_phone(raw: str, country: str = DEFAULT_COUNTRY) -> str | None:
    """Turn what people type into one international form, e.g. '+923001234567'.

    '+44 7700 900123' and '0044 7700 900123' keep their own country code.
    A local number like '0300-1234567' gets the chosen country's code (the leading 0 is dropped).
    Returns None when the number is clearly not valid (E.164 allows 8 to 15 digits).
    """
    raw = (raw or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if raw.startswith("+"):
        full = digits
    elif digits.startswith("00"):
        full = digits[2:]
    else:
        full = dial_code(country) + digits.lstrip("0")
    if not 8 <= len(full) <= 15:
        return None
    return "+" + full


# ---------------- IBAN ----------------
def iban_is_valid(iban: str) -> bool:
    """Standard IBAN check (ISO 13616): 2 letters, 2 check digits, then the mod-97 rule."""
    s = iban.replace(" ", "").upper()
    if not (15 <= len(s) <= 34) or not s[:2].isalpha() or not s[2:4].isdigit() or not s.isalnum():
        return False
    moved = s[4:] + s[:4]
    number = "".join(str(int(ch, 36)) for ch in moved)  # A=10 ... Z=35
    return int(number) % 97 == 1


def make_sample_iban(country: str, bban: str) -> str:
    """Build an IBAN with correct check digits (used only for clearly labelled SAMPLE data)."""
    number = "".join(str(int(ch, 36)) for ch in (bban + country + "00"))
    check = 98 - int(number) % 97
    return f"{country}{check:02d}{bban}"


def format_iban(iban: str) -> str:
    s = iban.replace(" ", "").upper()
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4))
