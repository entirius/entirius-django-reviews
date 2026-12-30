# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Review name, title and detail are stored as plain text whatever the way in."""

import json

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django_accounts.models import Customer
from rest_framework_simplejwt.tokens import AccessToken

from django_reviews.domain.importers.review_importer import ReviewImporter
from django_reviews.models import Review
from django_reviews.utils.plain_text import to_plain_text

URL = "/api/reviews/v1/test-channel/reviews/"
SCRIPT = "<script>run()</script>"


@pytest.fixture(autouse=True)
def _no_magento_and_empty_cache(monkeypatch):
    monkeypatch.setattr(Review, "send_to_magento", lambda self: None)
    cache.clear()
    yield
    cache.clear()


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("5 < 10 & 7 > 3", "5 < 10 & 7 > 3"),
        ("I <3 it", "I <3 it"),
        ("&lt;b&gt; &amp;", "&lt;b&gt; &amp;"),
        ("<b>bold</b> text", "bold text"),
        ("one<br>two<br/>three</p>four", "one\ntwo\nthree\nfour"),
        (SCRIPT, "run()"),
        ("nice<img src=x onerror=run()>", "nice"),
        ("nice<!-- hidden -->", "nice"),
        ("nice<img src=x onerror=run() ", "nice\u2039img src=x onerror=run()"),
        ("<<b>script>run()", "\u2039script>run()"),
        (None, None),
    ],
)
def test_markup_is_dropped_and_ordinary_characters_stay(typed, stored):
    assert to_plain_text(typed) == stored


@pytest.mark.parametrize("typed", ["<<b>script>x", "a<b", "<scr<b>ipt>", "<<<a>a>a>", "a<br", "< b>"])
def test_cleaning_is_stable_and_never_longer(typed):
    once = to_plain_text(typed)

    assert to_plain_text(once) == once
    assert len(once) <= len(typed)


@pytest.fixture
def post(db, settings):
    settings.AUTHENTICATION_BACKENDS = ["django_accounts.backends.JWTAccessBackend"]
    user = get_user_model().objects.create_user(username="buyer", email="buyer@example.com")
    Customer.objects.create(user=user)
    token = AccessToken.for_user(user)

    def _post(**fields):
        ratings = [{"rate": 4, "rating_name": "rating"}]
        body = {"sku": "SKU-1", "title": "Title", "detail": "Detail", "name": "Buyer", "ratings": ratings, **fields}
        return Client().post(
            URL, data=json.dumps(body), content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}"
        )

    return _post


def test_post_stores_and_returns_plain_text(post):
    response = post(name=f"Jan{SCRIPT}", title=f"5 < 10{SCRIPT}", detail=f"A & B{SCRIPT}")

    assert response.status_code == 200
    data = response.json()["data"]
    assert (data["name"], data["title"], data["detail"]) == ("Janrun()", "5 < 10run()", "A & Brun()")
    review = Review.objects.get()
    assert (review.name, review.title, review.detail) == ("Janrun()", "5 < 10run()", "A & Brun()")


@pytest.mark.parametrize(("name", "status"), [("x" * 128, 200), ("x" * 129, 400), ("<b></b>", 400)])
def test_post_checks_the_name(post, name, status):
    assert post(name=name).status_code == status


def test_patch_stores_plain_text_and_limits_the_name(review, make_api_key):
    headers = {"HTTP_X_API_KEY": make_api_key()}

    def patch(**body):
        return Client().patch(f"{URL}{review.uuid}/", data=json.dumps(body), content_type="application/json", **headers)

    assert patch(title="<b>New</b>", detail=SCRIPT, name="<i>Jan</i>").status_code == 200
    assert patch(name="x" * 129).status_code == 400
    review.refresh_from_db()
    assert (review.name, review.title, review.detail) == ("Jan", "New", "run()")


def test_csv_import_stores_plain_text(db, tmp_path):
    csv_file = tmp_path / "reviews.csv"
    csv_file.write_text(f"sku,name,title,detail,rating.rating\nSKU-1,<b>Jan</b>,5 < 10,one<br>two{SCRIPT},5\n")

    ReviewImporter(filename=str(csv_file)).import_reviews()

    review = Review.objects.get()
    assert (review.name, review.title, review.detail) == ("Jan", "5 < 10", "one\ntworun()")
