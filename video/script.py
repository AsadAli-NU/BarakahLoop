"""Narration for the BarakahLoop demo video (target: under 4 minutes).

Each scene is either a title "card" or an "app" scene recorded in the browser.
The recorder syncs clicks to the moment a phrase is spoken (see record.py).
"""
VOICE = "en-US-AndrewMultilingualNeural"
RATE = "+4%"

SCENES = [
    ("intro", "card",
     "Assalamu alaikum. This is BarakahLoop. Fund iftar plates, and share what's left."),
    ("problem", "card",
     "Every Ramadan, masjids cook iftar for a crowd they have to guess. "
     "Donors don't know which nights still need help. "
     "And after iftar, good food goes to waste, because people nearby hear about it too late. "
     "BarakahLoop solves both, in one loop."),
    ("home", "app",
     "There's no sign-up for the demo. You just pick who you are: a donor, someone who needs food, or a masjid. "
     "It works in light or dark mode, on a phone or a laptop."),
    ("masjid_night", "app",
     "A masjid posts an iftar night: the date, the dish, the price per plate, and a target. "
     "BarakahLoop suggests a target from the last three nights, using plain arithmetic. "
     "Tonight, Masjid Al-Noor needs two hundred plates of chicken biryani."),
    ("donor", "app",
     "A donor sees exactly what's still needed: a hundred and fifty verified, twenty pending, thirty open. "
     "I'll sponsor ten plates, with a dedication. The plates are held for two hours. "
     "Then the app shows the masjid's own bank details, including the IBAN for international transfers. "
     "BarakahLoop never touches the money. "
     "The donor pays the masjid directly, uploads the receipt, and adds the transaction ID. "
     "Each ID can only be used once."),
    ("verify", "app",
     "The masjid checks its own account and verifies the donation. "
     "It could also verify fewer plates, or reject with a reason. "
     "Only verified plates count, so the progress bar moves to a hundred and sixty. "
     "And every action goes in the activity log."),
    ("leftovers", "app",
     "After iftar, the masjid posts what's left: thirty servings. "
     "Someone nearby reserves five, using just a phone number with their country code, "
     "and gets a one-time pickup code. "
     "There's no delivery and no volunteers. People collect the food themselves, before the deadline. "
     "And if two people grab the last servings at the same moment, only one succeeds."),
    ("collect", "app",
     "At pickup, the masjid types the code and marks it collected. "
     "A code works only once. "
     "If nobody comes in time, the food goes back to the masjid."),
    ("international", "app",
     "BarakahLoop is built for Muslims everywhere. "
     "Each masjid uses its own currency, and visitors see an approximate amount in theirs. "
     "Now I'll switch my currency to British pounds, "
     "and a plate in Islamabad shows its value in pounds too. "
     "And Near me sorts masjids by distance. Your location never leaves your device."),
    ("tech", "card",
     "Under the hood: FastAPI, SQLite, and eighty-five automated tests, "
     "covering every rule, from expired holds to double bookings."),
    ("outro", "card",
     "BarakahLoop. Fund iftar plates, and share what's left. "
     "Try it now at barakahloop dot onrender dot com."),
]
