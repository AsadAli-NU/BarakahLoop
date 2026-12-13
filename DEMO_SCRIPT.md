# BarakahLoop demo script (under 4 minutes)

**Before recording:**

- Open the live link about a minute early so the free server wakes up.
- Click **Reset demo data** on the home page.
- Use a phone-sized browser window if you can.

| Time | Screen | What to do | What to say |
|---|---|---|---|
| 0:00–0:20 | Home | Show the logo, tagline, the three buttons (**I want to donate**, **I need food**, **I run a masjid**) and the 🌙 dark-mode toggle | "Masjids cook iftar for a crowd they have to guess. Donors don't know which nights still need money, and leftover food is wasted because people hear too late. BarakahLoop fixes both in one loop, with no passwords." |
| 0:20–0:50 | Masjid → Nights → **+ New night** | Show the **Suggested plates: 158** hint and click *use it*. Type a date and dish, then show the default 10 a.m. deadline. You can save it, or go back. | "The masjid posts a night: date, dish, price per plate and a target. The suggestion is plain arithmetic: the last three served nights plus 5%." Point to Night 12: "Here is tonight, 200 plates at Rs 300." |
| 0:50–1:40 | Switch role → Donor → Masjid Al-Noor → Night 12 | Show the progress bar ("150 verified, 20 pending, 30 open of 200"). Click **Sponsor plates** and choose 10. Optionally add the dedication "For my mother". Show the total of Rs 3,000. Click **Hold**. | "Donors see exactly what is still open. Choosing plates holds them for two hours." On the pay screen: "Money goes straight to the masjid's own account. BarakahLoop never holds it." |
| 1:40–2:05 | Receipt screen | Tick **Use sample receipt**, keep the transaction ID, and click **Send proof**. Show *My donations* → Pending. | "The donor uploads proof and the transaction ID. Each transaction ID can be used only once." |
| 2:05–2:40 | Switch role → Masjid → **Donations** | Find the new donation and click **Verify 10 plates**. Show the dashboard. Optionally switch to Donor to show the bar has moved to 160 verified. | "The masjid checks its own account and verifies. It can also verify fewer plates, or reject with a reason. Only verified plates count, and every action goes in the activity log." |
| 2:40–3:30 | Masjid → **Leftovers** | Show the post with 30 servings of Chicken Biryani. Switch role → Receiver → **Reserve** → 5 servings, phone 0300-1234567. Show the large **BL-code**. | "After iftar, the masjid posts safe leftovers. A neighbour reserves 5 servings and gets a one-time code. They collect it themselves: no delivery, no volunteers. If two people grab the last servings at the same moment, only one succeeds." |
| 3:30–3:50 | Switch role → Masjid → Leftovers | Type the code and click **Mark collected**. Show the status change and the extra-10-minutes button. | "At pickup, the masjid enters the code. A code works once. If a code isn't collected in time, the food goes back to the masjid." |
| 3:50–4:00 | Switch role → I want to donate → **Country** filter / **📍 Near me**, then a London masjid | Show the £ price with "≈ Rs" next to it, and the IBAN on the pay page | "It works for Muslim communities everywhere: each masjid uses its own currency and IBAN, and you can find the masjid nearest to you. Fund plates, and share what's left. That's BarakahLoop." |

## Manual checklist (test 9: phone width and desktop)

- [ ] Home, all three roles and Switch role work on a phone (375 px wide) and on a desktop
- [ ] Night page progress bar and text show correctly
- [ ] Sponsor → Pay → Receipt → My donations shows a countdown while Held
- [ ] Masjid can Verify, Verify fewer and Reject (reason required)
- [ ] Receiver can reserve and sees a large code; the masjid can collect it once
- [ ] **Reset demo data** restores everything
- [ ] Dark / light toggle, 🌐 currency menu and optional Sign in work on a phone
- [ ] The live link opens in a private browser window
