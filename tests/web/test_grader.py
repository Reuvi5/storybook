"""/grader: the class key signs in the fixed "AI Grader" test account; a wrong key signs in nobody."""
from storybook.web import auth, pages
from tests.conftest import add_funds, make_book

KEY = "test-class-key"


def test_page_has_one_field_and_no_key(client, monkeypatch):
    monkeypatch.setenv("GRADER_KEY", KEY)
    page = client.get("/grader").get_data(as_text=True)
    assert 'name="key"' in page and "Sign in" in page
    assert KEY not in page


def test_wrong_key_is_refused(client, monkeypatch):
    monkeypatch.setenv("GRADER_KEY", KEY)
    r = client.post("/grader", data={"key": "wrong"})
    assert r.status_code == 401 and "isn&#39;t right" in r.get_data(as_text=True)
    with client.session_transaction() as s:
        assert "user" not in s
    assert client.get("/books").status_code in (302, 401)


def test_off_when_no_key_is_set(client, monkeypatch):
    monkeypatch.setenv("GRADER_KEY", "")
    r = client.post("/grader", data={"key": ""})
    assert r.status_code == 503
    with client.session_transaction() as s:
        assert "user" not in s


def test_right_key_signs_in_the_test_account(client, monkeypatch):
    monkeypatch.setenv("GRADER_KEY", KEY)
    r = client.post("/grader", data={"key": KEY})
    assert r.status_code == 302
    with client.session_transaction() as s:
        assert s["user"]["id"] == "ai-grader" and s["user"]["name"] == "AI Grader"
    assert "My books" in client.get("/books").get_data(as_text=True)


def test_grader_is_not_held_to_the_hourly_limit(client, monkeypatch, storage, prepared):
    monkeypatch.setenv("GRADER_KEY", KEY)
    monkeypatch.setattr(pages, "BOOKS_PER_HOUR", 1)
    client.post("/grader", data={"key": KEY})
    add_funds(storage, auth.GRADER["id"], 500)
    for _ in range(2):
        r, book_id = make_book(client)
        assert r.status_code == 302 and book_id


def test_ordinary_users_still_are(signed_in, monkeypatch, storage, user_id, prepared):
    monkeypatch.setattr(pages, "BOOKS_PER_HOUR", 1)
    add_funds(storage, user_id, 500)
    assert make_book(signed_in)[0].status_code == 302
    r, book_id = make_book(signed_in)
    assert book_id is None and "books per hour" in r.get_data(as_text=True)


# ---- the AI reviewer can't pay on Stripe's card page, so its account is topped up at sign-in ----------
def test_sign_in_tops_up_an_empty_test_account(client, monkeypatch, storage):
    from storybook.money import ledger
    monkeypatch.setenv("GRADER_KEY", KEY)
    calls = []
    monkeypatch.setattr(ledger, "test_card_top_up", lambda st, uid, cents, desc: calls.append((uid, cents)) or "ok")
    monkeypatch.setattr(type(storage), "get_balance", lambda self, uid: 0)
    client.post("/grader", data={"key": KEY})
    assert calls == [("ai-grader", auth.GRADER_TOP_UP_CENTS)]


def test_no_top_up_when_there_is_money(client, monkeypatch, storage):
    from storybook.money import ledger
    monkeypatch.setenv("GRADER_KEY", KEY)
    calls = []
    monkeypatch.setattr(ledger, "test_card_top_up", lambda *a: calls.append(a) or "ok")
    monkeypatch.setattr(type(storage), "get_balance", lambda self, uid: 5000)
    client.post("/grader", data={"key": KEY})
    assert calls == []


def test_sign_in_still_works_if_stripe_fails(client, monkeypatch, storage):
    from storybook.money import ledger
    monkeypatch.setenv("GRADER_KEY", KEY)
    monkeypatch.setattr(ledger, "test_card_top_up", lambda *a: (_ for _ in ()).throw(RuntimeError("stripe down")))
    monkeypatch.setattr(type(storage), "get_balance", lambda self, uid: 0)
    assert client.post("/grader", data={"key": KEY}).status_code == 302
