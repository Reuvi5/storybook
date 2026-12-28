"""The New book form tells people what's wrong right away, even with an empty wallet."""
from storybook.money import ledger


def test_insult_is_flagged_as_soon_as_the_field_is_left(signed_in):
    r = signed_in.post("/check-details", json={"name": "Stupid Idiot"})
    assert "name" in r.get_json()["problems"]


def test_a_real_name_passes_the_instant_check(signed_in):
    assert signed_in.post("/check-details", json={"name": "Meira", "age": "6"}).get_json()["problems"] == {}


def test_contact_details_are_flagged(signed_in):
    assert "about" in signed_in.post("/check-details", json={"name": "Meira", "about": "call 555-123-4567"}).get_json()["problems"]


def test_empty_wallet_still_shows_the_button_and_says_why(signed_in, prepared):
    page = signed_in.get("/").get_data(as_text=True)
    assert 'id="go"' in page and "before you create the book" in page


def test_empty_wallet_insult_gets_the_name_error_first(signed_in, prepared):
    r = signed_in.post("/make", data={"story": "jack", "name": "Stupid Idiot"}, content_type="multipart/form-data")
    page = r.get_data(as_text=True)
    assert "Please use the child" in page and "Please upload a photo" not in page


def test_test_card_top_up_records_a_refundable_deposit(monkeypatch, storage, user_id):
    import stripe
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setattr(stripe.PaymentIntent, "create",
                        lambda **kw: {"id": "pi_test_123" + user_id, "status": "succeeded", "amount": kw["amount"]})
    assert ledger.test_card_top_up(storage, user_id, 1000, "test") == "ok"
    assert storage.get_balance(user_id) == 1000
    dep = [t for t in ledger.history(storage, user_id) if t["kind"] == "deposit"][0]
    assert dep["refundable"] == 1000 and dep["stripe_payment_intent"].startswith("pi_test_123")


def test_top_up_refuses_a_live_key(monkeypatch, storage, user_id):
    import pytest
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_x")
    with pytest.raises(RuntimeError):
        ledger.test_card_top_up(storage, user_id, 1000, "test")
