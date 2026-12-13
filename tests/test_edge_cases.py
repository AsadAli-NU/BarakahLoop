"""Edge cases: wrong input, wrong timing, wrong role, other people's data, international details.

Run with:  pytest -v
"""
import re
from datetime import timedelta

import pytest
from sqlmodel import select

import services as sv
from countries import format_iban, iban_is_valid, make_sample_iban, money, normalize_phone
from models import (
    Donation, DonationStatus, LeftoverPost, Masjid, Night, NightStatus, Notification, ReservationStatus,
)
from seed import SAMPLE_RECEIPT, demo_ids


def masjid_named(session, start):
    return session.exec(select(Masjid).where(Masjid.name.startswith(start))).one()


def night_of(session, masjid):
    return session.exec(select(Night).where(Night.masjid_id == masjid.id, Night.status == NightStatus.OPEN)).first()


def new_post(session, masjid_id, night_id, servings=5, reserve_h=1, collect_h=2):
    t = sv.now()
    return sv.create_post(session, masjid_id, night_id=night_id, dish="Daal", total_servings=servings,
                          cooked_time=t, pickup_place="Gate", reserve_by=t + timedelta(hours=reserve_h),
                          collect_by=t + timedelta(hours=collect_h))


# =============================== Donations ===============================
class TestDonations:
    def test_no_donations_after_deadline(self, session, night12, clock):
        clock.forward(days=3)
        with pytest.raises(sv.RuleError, match="closed"):
            sv.hold_plates(session, night12, demo_ids(session)["donor_id"], 1)

    @pytest.mark.parametrize("status", [NightStatus.CLOSED, NightStatus.SERVED, NightStatus.CANCELLED])
    def test_no_donations_unless_open(self, session, night12, status):
        sv.set_night_status(session, night12, status)
        with pytest.raises(sv.RuleError, match="closed"):
            sv.hold_plates(session, night12, demo_ids(session)["donor_id"], 1)

    @pytest.mark.parametrize("plates", [0, -5])
    def test_plates_must_be_positive(self, session, night12, plates):
        with pytest.raises(sv.RuleError, match="at least 1"):
            sv.hold_plates(session, night12, demo_ids(session)["donor_id"], plates)

    def test_proof_needs_transaction_id_and_receipt(self, session, night12):
        d = sv.hold_plates(session, night12, demo_ids(session)["donor_id"], 1)
        with pytest.raises(sv.RuleError, match="transaction ID"):
            sv.submit_proof(session, d, SAMPLE_RECEIPT, "   ")
        with pytest.raises(sv.RuleError, match="receipt"):
            sv.submit_proof(session, d, "", "TXN-X")

    def test_proof_cannot_be_sent_twice(self, session, night12):
        d = sv.hold_plates(session, night12, demo_ids(session)["donor_id"], 1)
        sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-ONCE")
        with pytest.raises(sv.RuleError, match="already been sent"):
            sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-TWICE")

    def test_verify_fewer_bounds(self, session):
        d = session.exec(select(Donation).where(Donation.transaction_id == "TXN-100005")).one()  # 10 plates
        for bad in (0, 11):
            with pytest.raises(sv.RuleError, match="between 1 and 10"):
                sv.verify_donation(session, d, bad)
        sv.verify_donation(session, d, 10)
        with pytest.raises(sv.RuleError, match="Only Pending"):
            sv.verify_donation(session, d)
        with pytest.raises(sv.RuleError, match="Only Pending"):
            sv.reject_donation(session, d, "too late")

    def test_resubmit_refused_when_plates_were_taken(self, session, night12):
        d = session.exec(select(Donation).where(Donation.transaction_id == "TXN-100005")).one()
        sv.reject_donation(session, d, "Wrong amount")
        sv.hold_plates(session, night12, demo_ids(session)["donor_id"], 40)  # takes all 40 open plates
        with pytest.raises(sv.RuleError, match="taken by other donors"):
            sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-RETRY")

    def test_cancel_expires_holds_and_notifies(self, session, night12):
        d = sv.hold_plates(session, night12, demo_ids(session)["donor_id"], 2)
        before = len(session.exec(select(Notification)).all())
        sv.set_night_status(session, night12, NightStatus.CANCELLED)
        session.refresh(d)
        assert d.status == DonationStatus.EXPIRED
        assert len(session.exec(select(Notification)).all()) == before + 6  # 4 verified + 2 pending
        with pytest.raises(sv.RuleError, match="cancelled"):
            sv.set_night_status(session, night12, NightStatus.OPEN)

    def test_dish_change_notifies_donors(self, session, night12):
        mid = demo_ids(session)["masjid_id"]
        sv.save_night(session, mid, night12, title=night12.title, night_date=night12.date, dish="Mutton Pulao",
                      dish_tba=False, price=night12.price, target=night12.target, deadline=night12.deadline)
        msgs = [n.message for n in session.exec(select(Notification)).all()]
        assert sum("Mutton Pulao" in m for m in msgs) == 6  # one per donor of the night

    def test_night_form_rules(self, session):
        mid = demo_ids(session)["masjid_id"]
        base = dict(title="", night_date=sv.now().date(), dish="", dish_tba=False, price=300, target=100, deadline=None)
        with pytest.raises(sv.RuleError, match="dish"):
            sv.save_night(session, mid, None, **base)
        with pytest.raises(sv.RuleError, match="more than zero"):
            sv.save_night(session, mid, None, **{**base, "dish": "Daal", "price": 0})
        n = sv.save_night(session, mid, None, **{**base, "dish_tba": True})
        assert n.deadline.hour == 10 and n.deadline.date() == n.date  # default 10:00 a.m.
        assert n.title.startswith("Iftar")

    def test_target_can_equal_verified_plus_pending(self, session, night12):
        mid = demo_ids(session)["masjid_id"]
        sv.save_night(session, mid, night12, title=night12.title, night_date=night12.date, dish=night12.dish,
                      dish_tba=False, price=night12.price, target=170, deadline=night12.deadline)
        assert sv.plate_counts(session, night12)["open"] == 0

    def test_suggested_plates_rounding_is_exact(self, session):
        mid = demo_ids(session)["masjid_id"]
        for n in session.exec(select(Night).where(Night.masjid_id == mid, Night.status == NightStatus.SERVED)).all():
            n.served = 100
        session.commit()
        assert sv.suggested_plates(session, mid) == 105  # not 106 (float error)


# =============================== Leftovers ===============================
class TestLeftovers:
    def test_reserve_after_reserve_by(self, session, clock):
        post = session.exec(select(LeftoverPost)).first()
        clock.forward(hours=1, minutes=1)
        with pytest.raises(sv.RuleError, match="Not available"):
            sv.reserve(session, post.id, "0300-1112223", 1)

    @pytest.mark.parametrize("phone", ["", "123", "abc", "0" * 20])
    def test_invalid_phone(self, session, phone):
        post = session.exec(select(LeftoverPost)).first()
        with pytest.raises(sv.RuleError, match="valid phone"):
            sv.reserve(session, post.id, phone, 1)

    @pytest.mark.parametrize("typed", ["{code}", "{code_lower}", "{digits}", "  {code}  "])
    def test_code_entry_is_forgiving(self, session, typed):
        mid = demo_ids(session)["masjid_id"]
        r = sv.reserve(session, session.exec(select(LeftoverPost)).first().id, "0300-1212121", 1)
        text = typed.format(code=r.code, code_lower=r.code.lower(), digits=r.code[3:])
        assert sv.collect(session, mid, text).status == ReservationStatus.COLLECTED

    def test_other_masjid_cannot_collect_code(self, session):
        london = masjid_named(session, "Masjid As-Salam")
        post = session.exec(select(LeftoverPost).join(Night).where(Night.masjid_id == london.id)).one()
        r = sv.reserve(session, post.id, "+447700900555", 1)
        with pytest.raises(sv.RuleError, match="not known"):
            sv.collect(session, demo_ids(session)["masjid_id"], r.code)  # Al-Noor tries London's code

    def test_no_extension_after_collection(self, session):
        mid = demo_ids(session)["masjid_id"]
        r = sv.reserve(session, session.exec(select(LeftoverPost)).first().id, "0300-3434343", 1)
        sv.collect(session, mid, r.code)
        with pytest.raises(sv.RuleError, match="active reservation"):
            sv.give_extra_time(session, mid, r)

    def test_create_post_rules(self, session, night12):
        mid = demo_ids(session)["masjid_id"]
        t = sv.now()
        ok = dict(night_id=night12.id, dish="Daal", total_servings=5, cooked_time=t, pickup_place="Gate",
                  reserve_by=t + timedelta(hours=1), collect_by=t + timedelta(hours=2))
        for change, msg in [({"total_servings": 0}, "at least 1"), ({"dish": " "}, "required"),
                            ({"reserve_by": t - timedelta(minutes=1)}, "future"),
                            ({"collect_by": t + timedelta(minutes=30)}, "after 'Reserve by'")]:
            with pytest.raises(sv.RuleError, match=msg):
                sv.create_post(session, mid, **{**ok, **change})
        london = masjid_named(session, "Masjid As-Salam")
        with pytest.raises(sv.RuleError, match="your nights"):
            sv.create_post(session, mid, **{**ok, "night_id": night_of(session, london).id})

    def test_sold_out_post_leaves_feed(self, session, night12):
        post = new_post(session, demo_ids(session)["masjid_id"], night12.id, servings=3)
        sv.reserve(session, post.id, "0300-5656565", 3)
        assert not sv.post_is_live(session, post)

    def test_can_reserve_again_after_collecting(self, session):
        mid = demo_ids(session)["masjid_id"]
        post = session.exec(select(LeftoverPost)).first()
        r = sv.reserve(session, post.id, "0300-7878787", 1)
        sv.collect(session, mid, r.code)
        assert sv.reserve(session, post.id, "0300-7878787", 1).status == ReservationStatus.RESERVED

    def test_extension_after_expiry_refused(self, session, clock):
        mid = demo_ids(session)["masjid_id"]
        r = sv.reserve(session, session.exec(select(LeftoverPost)).first().id, "0300-9090909", 1)
        clock.forward(hours=3)
        with pytest.raises(sv.RuleError, match="active reservation"):
            sv.give_extra_time(session, mid, r)


# =============================== Ratings and report ===============================
class TestRatingsAndReport:
    @pytest.mark.parametrize("stars", [0, 6])
    def test_stars_must_be_1_to_5(self, session, night12, stars):
        sv.set_night_status(session, night12, NightStatus.SERVED)
        d = session.exec(select(Donation).where(Donation.transaction_id == "TXN-100001")).one()
        with pytest.raises(sv.RuleError, match="1 to 5"):
            sv.rate_donation(session, d, stars, "")

    def test_pending_donor_cannot_rate(self, session, night12):
        sv.set_night_status(session, night12, NightStatus.SERVED)
        d = session.exec(select(Donation).where(Donation.transaction_id == "TXN-100005")).one()
        with pytest.raises(sv.RuleError):
            sv.rate_donation(session, d, 5, "")

    def test_report_rules(self, session, night12):
        with pytest.raises(sv.RuleError, match="negative"):
            sv.save_report(session, night12, cooked=10, served=-1, collected=0, given_out=0, discarded=0)
        with pytest.raises(sv.RuleError, match="more than cooked"):
            sv.save_report(session, night12, cooked=10, served=8, collected=2, given_out=1, discarded=0)
        sv.save_report(session, night12, cooked=10, served=8, collected=2, given_out=0, discarded=0)


# =============================== International ===============================
class TestInternational:
    @pytest.mark.parametrize("raw,country,expected", [
        ("0300-1234567", "PK", "+923001234567"),
        ("300 1234567", "PK", "+923001234567"),
        ("+44 7700 900123", "PK", "+447700900123"),   # own code wins over the picker
        ("0044 7700 900123", "PK", "+447700900123"),
        ("07700 900123", "GB", "+447700900123"),
        ("(416) 555-0199", "CA", "+14165550199"),
        ("012 3456 7890", "MY", "+601234567890"),
        ("123", "PK", None),
        ("", "PK", None),
        ("+1234567890123456", "PK", None),             # more than 15 digits
    ])
    def test_phone_numbers(self, raw, country, expected):
        assert normalize_phone(raw, country) == expected

    def test_iban_checks(self):
        assert iban_is_valid("GB82 WEST 1234 5698 7654 32")       # the standard example IBAN
        assert not iban_is_valid("GB82 WEST 1234 5698 7654 33")   # one typo
        assert not iban_is_valid("GB82")
        assert not iban_is_valid("1234567890123456")
        assert iban_is_valid(make_sample_iban("PK", "SAMP0000001234567890"))
        assert format_iban("gb82west12345698765432") == "GB82 WEST 1234 5698 7654 32"

    def test_money_format(self):
        assert money(3000, "PKR") == "Rs 3,000"
        assert money(4, "GBP") == "£4"
        assert money(1.5, "USD", approx=True) == "≈ $1.50"
        assert money(None, "USD") == ""

    def test_currency_conversion(self):
        import fx
        assert fx.convert(280, "PKR", "USD") == pytest.approx(1.0)
        assert fx.convert(4, "GBP", "PKR") == pytest.approx(1400)
        assert fx.convert(5, "XYZ", "USD") is None

    def test_conversion_hidden_when_rates_unavailable(self, client, monkeypatch):
        import fx
        monkeypatch.setattr(fx, "get_rates", lambda: None)
        client.post("/prefs", data={"currency": "USD"})
        client.post("/role/donor")
        page = client.get("/donor/night/7")
        assert page.status_code == 200 and "≈" not in page.text and "Rs 300" in page.text

    def test_settings_rules(self, session):
        noor = masjid_named(session, "Masjid Al-Noor")
        bilal = masjid_named(session, "Masjid Bilal")
        ok = dict(address="a", city="c", country="PK", currency="PKR", lat=None, lon=None, account_title="t",
                  bank_name="b", iban="", swift="", local_wallets="x")
        with pytest.raises(sv.RuleError, match="locked"):
            sv.update_masjid_settings(session, noor, **{**ok, "currency": "USD"})
        sv.update_masjid_settings(session, bilal, **{**ok, "currency": "USD"})  # no donations yet: allowed
        assert bilal.currency == "USD"
        for change, msg in [({"lat": 33.0}, "both latitude"), ({"lat": 95.0, "lon": 10.0}, "both latitude"),
                            ({"iban": "PK00SAMP0000001234567890"}, "IBAN"), ({"swift": "AB1"}, "SWIFT"),
                            ({"bank_name": "", "local_wallets": ""}, "at least one way"),
                            ({"country": "XX"}, "country"), ({"currency": "XYZ"}, "currency")]:
            with pytest.raises(sv.RuleError, match=msg):
                sv.update_masjid_settings(session, bilal, **{**ok, "currency": "USD", **change})
            session.rollback()

    def test_times_shown_in_masjid_local_time(self, client):
        client.post("/role/receiver")
        page = client.get("/receiver").text
        assert "London time" in page and "Islamabad time" in page

    def test_timezone_detection_and_own_country_first(self, client):
        assert client.post("/prefs/detect", json={"tz": "Asia/Kuala_Lumpur"}).json()["country"] == "MY"
        assert client.post("/prefs/detect", json={"tz": "Europe/London"}).json()["country"] == "MY"  # never overrides
        client.post("/role/donor")
        names = re.findall(r'<h2 class="h5 mb-1">([^<]+)', client.get("/donor").text)
        assert names[0] == "Masjid Ar-Rahman, Kuala Lumpur"
        assert "🌐 MYR" in client.get("/donor").text

    def test_unknown_timezone_falls_back(self, client):
        assert client.post("/prefs/detect", json={"tz": "Mars/Olympus"}).json()["country"] == "PK"

    def test_bad_preferences_are_ignored(self, client):
        client.post("/prefs", data={"country": "ZZ", "currency": "<script>"})
        assert "🌐 PKR" in client.get("/").text

    def test_country_filter(self, client):
        client.post("/role/donor")
        assert "No masjids in this country" in client.get("/donor?country=FR").text
        client.post("/role/receiver")
        page = client.get("/receiver?country=GB").text
        assert "Lamb curry" in page and "Chicken Biryani" not in page

    def test_pay_page_shows_iban_and_swift(self, client):
        client.post("/role/donor")
        r = client.post("/donor/night/7/sponsor", data={"plates": 1})
        page = client.get(r.url.path).text
        assert "PK02 SAMP" in page and "SAMPPKKA" in page and "Do not send real money" in page


# =============================== Sign-in ===============================
class TestSignIn:
    def test_bad_sign_in(self, client):
        assert "enter your name" in client.post("/signin", data={"name": " ", "phone": "03001234567"}).text
        assert "valid phone" in client.post("/signin", data={"name": "Ali", "phone": "12"}).text

    def test_signed_in_donor_donates_as_themselves(self, client):
        client.post("/signin", data={"name": "Sara Khan", "phone": "07700 900123", "country": "GB"})
        client.post("/role/donor")
        r = client.post("/donor/night/7/sponsor", data={"plates": 2})
        did = r.url.path.split("/")[3]
        client.post(f"/donor/donation/{did}/receipt", data={"transaction_id": "TXN-SARA", "use_sample": "true"})
        client.post("/role/masjid")
        assert "Sara Khan" in client.get("/masjid/donations").text
        client.post("/signout")
        client.post("/role/donor")
        assert "TXN-SARA" not in client.get("/donor/donations").text  # back to demo donor Omar

    def test_sign_in_fills_receiver_phone(self, client):
        client.post("/signin", data={"name": "Bilal", "phone": "0300 2223334", "country": "PK"})
        client.post("/role/receiver")
        assert "+923002223334" in client.get("/receiver/post/1").text

    def test_judges_never_need_sign_in(self, client):
        for role in ("masjid", "donor", "receiver"):
            assert client.post(f"/role/{role}").status_code == 200


# =============================== Security and access ===============================
class TestAccess:
    def test_wrong_role_is_sent_home(self, client):
        client.post("/role/receiver")
        r = client.get("/masjid/donations")
        assert r.url.path == "/" and "right role" in r.text

    def test_donor_cannot_open_someone_elses_donation(self, client):
        client.post("/role/donor")  # Omar; donation 2 belongs to Ayesha
        assert "not found" in client.get("/donor/donation/2/pay").text

    def test_masjid_cannot_verify_another_masjids_donation(self, client, session):
        london_donation = session.exec(select(Donation).where(Donation.transaction_id == "TXN-GB-0001")).one()
        client.post("/role/masjid")  # Al-Noor
        r = client.post(f"/masjid/donations/{london_donation.id}/verify")
        assert "not found" in r.text

    def test_receiver_cannot_see_other_reservation(self, client):
        client.post("/role/receiver")
        client.post("/receiver/post/1", data={"phone": "0300-1110001", "servings": 1})
        client.post("/signout")  # forget the phone
        assert "not found" in client.get("/receiver/reservation/1").text

    def test_html_is_escaped(self, client):
        client.post("/role/donor")
        r = client.post("/donor/night/7/sponsor", data={"plates": 1, "dedication": "<script>alert(1)</script>"})
        did = r.url.path.split("/")[3]
        client.post(f"/donor/donation/{did}/receipt", data={"transaction_id": "TXN-XSS", "use_sample": "true"})
        client.post("/role/masjid")
        page = client.get("/masjid/donations").text
        assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page

    def test_upload_must_be_a_small_image(self, client):
        client.post("/role/donor")
        r = client.post("/donor/night/7/sponsor", data={"plates": 1})
        did = r.url.path.split("/")[3]
        r = client.post(f"/donor/donation/{did}/receipt", data={"transaction_id": "TXN-F1"},
                        files={"receipt": ("x.html", b"<html>", "text/html")})
        assert "PNG, JPG" in r.text
        r = client.post(f"/donor/donation/{did}/receipt", data={"transaction_id": "TXN-F2"},
                        files={"receipt": ("big.png", b"0" * (5 * 1024 * 1024 + 1), "image/png")})
        assert "too large" in r.text

    def test_no_redirect_to_other_sites(self, client):
        r = client.post("/prefs", data={"currency": "USD"}, headers={"referer": "https://evil.example/x"},
                        follow_redirects=False)
        assert r.headers["location"] == "/"

    def test_bad_form_values_show_message(self, client):
        client.post("/role/donor")
        r = client.post("/donor/night/7/sponsor", data={"plates": "lots"},
                        headers={"referer": "/donor/night/7/sponsor"})
        assert "check the form" in r.text

    def test_unknown_ids(self, client):
        client.post("/role/donor")
        assert client.get("/donor/night/9999").url.path == "/donor"
        assert client.get("/donor/masjid/9999").url.path == "/donor"
        assert client.get("/no-such-page").status_code == 404

    def test_reset_keeps_preferences(self, client):
        client.post("/prefs", data={"country": "GB", "currency": "GBP"})
        client.post("/reset")
        assert "🌐 GBP" in client.get("/").text
