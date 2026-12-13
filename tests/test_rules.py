"""The tests from section 14 of the brief (1-8). Run with:  pytest -v"""
import re
import threading
from datetime import timedelta

import pytest
from sqlmodel import Session, select

import services as sv
from database import engine
from models import Donation, DonationStatus, LeftoverPost, ReservationStatus
from seed import SAMPLE_RECEIPT, demo_ids


def counts(session, night):
    session.expire_all()
    return sv.plate_counts(session, night)


# 1. Hold 10 plates, upload proof, verify, and the progress bar updates.
def test_1_hold_proof_verify_updates_progress(session, night12):
    omar = demo_ids(session)["donor_id"]
    assert counts(session, night12)["verified"] == 150
    d = sv.hold_plates(session, night12, omar, 10)
    assert d.status == DonationStatus.HELD
    assert counts(session, night12)["open"] == 20  # held plates count as taken
    sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-T1")
    assert d.status == DonationStatus.PENDING
    sv.verify_donation(session, d)
    c = counts(session, night12)
    assert (c["verified"], c["pending"], c["open"]) == (160, 20, 20)


def test_1b_progress_bar_in_the_web_page(client):
    client.post("/role/donor")
    r = client.post("/donor/night/7/sponsor", data={"plates": 10})
    did = r.url.path.split("/")[3]
    client.post(f"/donor/donation/{did}/receipt", data={"transaction_id": "TXN-WEB1", "use_sample": "true"})
    client.post("/role/masjid")
    client.post(f"/masjid/donations/{did}/verify")
    client.post("/role/donor")
    page = client.get("/donor/night/7").text
    assert "160 verified, 20 pending, 20 open of 200" in page


# 2. A Held donation without proof expires after 2 hours and its plates reopen.
def test_2_hold_expires_after_two_hours(session, night12, clock):
    omar = demo_ids(session)["donor_id"]
    d = sv.hold_plates(session, night12, omar, 10)
    assert counts(session, night12)["open"] == 20
    clock.forward(hours=2, minutes=1)
    sv.expire_holds(session)
    session.refresh(d)
    assert d.status == DonationStatus.EXPIRED
    assert counts(session, night12)["open"] == 30
    with pytest.raises(sv.RuleError):  # proof is refused after expiry
        sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-LATE")


# 3. The same transaction ID cannot be used twice.
def test_3_transaction_id_unique(session, night12):
    omar = demo_ids(session)["donor_id"]
    d = sv.hold_plates(session, night12, omar, 5)
    with pytest.raises(sv.RuleError, match="This transaction ID has already been used."):
        sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-100001")  # used by a seeded donation
    session.rollback()
    sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-NEW")
    d2 = sv.hold_plates(session, night12, omar, 5)
    with pytest.raises(sv.RuleError, match="already been used"):
        sv.submit_proof(session, d2, SAMPLE_RECEIPT, "txn-new")  # case does not matter


# 4. Two reservations for the last servings: only one succeeds.
def test_4_atomic_reservation_only_one_wins(session):
    mid = demo_ids(session)["masjid_id"]
    night_id = session.exec(select(LeftoverPost)).first().night_id
    t = sv.now()
    post = sv.create_post(session, mid, night_id=night_id, dish="Daal", total_servings=5, cooked_time=t,
                          pickup_place="Gate", reserve_by=t + timedelta(hours=1), collect_by=t + timedelta(hours=2))
    results, barrier = [], threading.Barrier(2)

    def attempt(phone):
        with Session(engine) as s:  # each request has its own database session
            barrier.wait()  # start both at the same moment
            try:
                sv.reserve(s, post.id, phone, 5)
                results.append("ok")
            except sv.RuleError as e:
                results.append(str(e))

    threads = [threading.Thread(target=attempt, args=(p,)) for p in ("0300-1000001", "0300-1000002")]
    [th.start() for th in threads]
    [th.join() for th in threads]
    assert results.count("ok") == 1
    assert any(r.startswith("Not available") for r in results)
    session.expire_all()
    assert sv.serving_counts(session, post)["servings_left"] == 0


# 5. A used code cannot be used again.
def test_5_code_cannot_be_reused(session):
    mid = demo_ids(session)["masjid_id"]
    post = session.exec(select(LeftoverPost)).first()
    r = sv.reserve(session, post.id, "0300-7777777", 5)
    assert re.fullmatch(r"BL-\d{4}", r.code)
    sv.collect(session, mid, r.code)
    with pytest.raises(sv.RuleError, match="already collected"):
        sv.collect(session, mid, r.code)
    with pytest.raises(sv.RuleError, match="not known"):
        sv.collect(session, mid, "BL-0000")


# 6. A late reservation becomes Expired; the 10-minute extension works only once.
def test_6_expiry_and_single_extension(session, clock):
    mid = demo_ids(session)["masjid_id"]
    post = session.exec(select(LeftoverPost)).first()
    a = sv.reserve(session, post.id, "0300-1111000", 2)
    b = sv.reserve(session, post.id, "0300-2222000", 3)
    original = b.collect_by
    sv.give_extra_time(session, mid, b)
    assert b.collect_by - original == timedelta(minutes=10)
    with pytest.raises(sv.RuleError, match="already given once"):
        sv.give_extra_time(session, mid, b)

    clock.forward(hours=2, minutes=1)  # past the post's collect_by, inside b's extra 10 minutes
    sv.expire_reservations(session)
    session.refresh(a)
    session.refresh(b)
    assert a.status == ReservationStatus.EXPIRED
    assert b.status == ReservationStatus.RESERVED
    with pytest.raises(sv.RuleError, match="expired"):
        sv.collect(session, mid, a.code)
    sv.collect(session, mid, b.code)  # still in time thanks to the extension
    # Expired servings go back to the masjid, not the public feed.
    c = sv.serving_counts(session, post)
    assert c["returned"] == 2 and c["public_left"] == 30 - 2 - 3


# 7. A donor cannot select more than open_plates.
def test_7_cannot_choose_more_than_open(session, night12):
    omar = demo_ids(session)["donor_id"]
    with pytest.raises(sv.RuleError, match="Only 30 plates"):
        sv.hold_plates(session, night12, omar, 31)
    sv.hold_plates(session, night12, omar, 30)
    with pytest.raises(sv.RuleError, match="Only 0 plates"):
        sv.hold_plates(session, night12, omar, 1)


# 8. The price cannot be edited after the first donation.
def test_8_price_locked_after_first_donation(session, night12):
    mid = demo_ids(session)["masjid_id"]
    args = dict(title=night12.title, night_date=night12.date, dish=night12.dish, dish_tba=False,
                target=night12.target, deadline=night12.deadline)
    with pytest.raises(sv.RuleError, match="locked"):
        sv.save_night(session, mid, night12, price=350, **args)
    session.rollback()
    # A night with no donations yet can still change its price.
    n = sv.save_night(session, mid, None, title="Night 20", night_date=night12.date, dish="Daal",
                      dish_tba=False, price=200, target=100, deadline=None)
    sv.save_night(session, mid, n, title="Night 20", night_date=n.date, dish="Daal", dish_tba=False,
                  price=250, target=100, deadline=None)
    assert n.price == 250


# ---- A few more rules from section 7 ----
def test_suggested_plates_example(session):
    assert sv.suggested_plates(session, demo_ids(session)["masjid_id"]) == 158  # (150+140+160)/3 * 1.05


def test_suggested_plates_needs_three_nights(session):
    from models import Masjid
    bilal = session.exec(select(Masjid).where(Masjid.name.startswith("Masjid Bilal"))).one()
    assert sv.suggested_plates(session, bilal.id) is None


def test_reject_then_resubmit_once(session, night12):
    d = session.exec(select(Donation).where(Donation.transaction_id == "TXN-100005")).one()
    with pytest.raises(sv.RuleError, match="reason is required"):
        sv.reject_donation(session, d, "  ")
    sv.reject_donation(session, d, "Amount not received")
    sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-100005-B")
    assert d.status == DonationStatus.PENDING and d.resubmitted
    sv.reject_donation(session, d, "Still not received")
    with pytest.raises(sv.RuleError, match="already resubmitted"):
        sv.submit_proof(session, d, SAMPLE_RECEIPT, "TXN-100005-C")


def test_cancel_marks_refund_due(session, night12):
    sv.set_night_status(session, night12, "Cancelled")
    statuses = {d.status for d in session.exec(select(Donation).where(Donation.night_id == night12.id)).all()}
    assert statuses == {DonationStatus.REFUND_DUE}


def test_target_never_below_verified_plus_pending(session, night12):
    mid = demo_ids(session)["masjid_id"]
    with pytest.raises(sv.RuleError, match="below 170"):
        sv.save_night(session, mid, night12, title=night12.title, night_date=night12.date, dish=night12.dish,
                      dish_tba=False, price=night12.price, target=169, deadline=night12.deadline)


def test_receiver_limits(session):
    post = session.exec(select(LeftoverPost)).first()
    with pytest.raises(sv.RuleError, match="1 to 5"):
        sv.reserve(session, post.id, "0300-5555000", 6)
    r = sv.reserve(session, post.id, "0300-0000000", 20)  # approved Hostel Group
    assert r.servings == 20
    sv.reserve(session, post.id, "0300-5555000", 1)
    with pytest.raises(sv.RuleError, match="active reservation"):
        sv.reserve(session, post.id, "03005555000", 1)  # same phone, other format


def test_all_pages_load_for_each_role(client):
    pages = {
        "masjid": ["/masjid", "/masjid/nights", "/masjid/nights/new", "/masjid/donations", "/masjid/leftovers",
                   "/masjid/log", "/masjid/profile", "/masjid/nights/6/report"],
        "donor": ["/donor", "/donor/masjid/1", "/donor/masjid/2", "/donor/night/7", "/donor/night/7/sponsor",
                  "/donor/donations", "/donor/notifications"],
        "receiver": ["/receiver", "/receiver/post/1", "/receiver/reservations"],
    }
    for role, urls in pages.items():
        client.post(f"/role/{role}")
        for url in urls:
            r = client.get(url)
            assert r.status_code == 200 and r.url.path == url, url
    assert client.get("/about").status_code == 200
