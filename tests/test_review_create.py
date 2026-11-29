# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""The v1 review POST (customer JWT): per-customer throttle, ratings validation, one average recalculation."""

import json
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django_accounts.models import Customer
from marshmallow import ValidationError
from rest_framework_simplejwt.tokens import AccessToken

from django_reviews.domain.dto.review import ReviewRatingsData, one_rate_per_rating_name
from django_reviews.models import Rate, Review
from django_reviews.utils.throttling import ReviewCreateThrottle

URL = "/api/reviews/v1/test-channel/reviews/"
RATINGS = [
    {"rate": 5, "rating_name": "rating"},
    {"rate": 4, "rating_name": "quality"},
    {"rate": 4, "rating_name": "delivery"},
]


@pytest.fixture(autouse=True)
def _jwt_backend_and_empty_cache(settings):
    settings.AUTHENTICATION_BACKENDS = ["django_accounts.backends.JWTAccessBackend"]
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def rates(settings):
    def _set(**rates):
        settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": rates}

    return _set


@pytest.fixture
def make_customer(db):
    def make_customer(username: str = "buyer") -> str:
        user = get_user_model().objects.create_user(username=username, email=f"{username}@example.com")
        Customer.objects.create(user=user)
        return str(AccessToken.for_user(user))

    return make_customer


def _post(token: str, sku: str = "SKU-1", ratings: list[dict] | None = None):
    body = {"sku": sku, "title": "Title", "detail": "Detail", "name": "Buyer", "ratings": ratings or RATINGS}
    return Client().post(
        URL, data=json.dumps(body), content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}"
    )


class TestCreate:
    def test_review_is_stored_with_its_rates_and_average(self, make_customer):
        response = _post(make_customer())

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["average_rate"] == 4.33
        assert data["status"] == "pending"
        assert [r["rating_name"] for r in data["rate"]] == ["rating", "quality", "delivery"]
        review = Review.objects.get(uuid=data["uuid"])
        assert float(review.average_rate) == 4.33
        assert Rate.objects.filter(review=review).count() == 3

    def test_average_is_recalculated_once_for_all_rates(self, make_customer):
        token = make_customer()

        with patch.object(
            Review, "calculate_average_rate", autospec=True, side_effect=Review.calculate_average_rate
        ) as recalc:
            _post(token)

        # Review.save() on create (no rates yet), then one recalculation after all three rates
        assert recalc.call_count == 2

    def test_average_equals_the_per_rate_recalculation(self, make_customer):
        stored = Review.objects.get(uuid=_post(make_customer()).json()["data"]["uuid"]).average_rate
        product = Review.objects.get().product
        reference = Review(product=product, name="Reference", title="T", detail="D")
        reference.save()
        for rating in RATINGS:
            Rate(rate=rating["rate"], rating_name=rating["rating_name"], review=reference).save()

        reference.refresh_from_db()
        assert reference.average_rate == stored


class TestRatingsValidation:
    @pytest.mark.parametrize("rate", [0, 0.5, 5.5, -1])
    def test_rate_outside_the_scale_is_refused(self, make_customer, rate):
        response = _post(make_customer(), ratings=[{"rate": rate, "rating_name": "rating"}])

        assert response.status_code == 400
        assert not Review.objects.exists()

    @pytest.mark.parametrize("rate", [1, 5])
    def test_rate_on_the_scale_edges_is_accepted(self, make_customer, rate):
        assert _post(make_customer(), ratings=[{"rate": rate, "rating_name": "rating"}]).status_code == 200

    def test_more_ratings_than_rating_names_are_refused(self, make_customer):
        response = _post(make_customer(), ratings=[*RATINGS, {"rate": 5, "rating_name": "rating"}])

        assert response.status_code == 400
        assert not Review.objects.exists()

    def test_two_rates_for_one_rating_name_are_refused(self, make_customer):
        ratings = [{"rate": 5, "rating_name": "rating"}, {"rate": 1, "rating_name": "rating"}]

        response = _post(make_customer(), ratings=ratings)

        assert response.status_code == 400
        assert not Review.objects.exists()

    def test_duplicate_check_names_the_problem(self):
        ratings = [ReviewRatingsData(rate=5, rating_name="rating"), ReviewRatingsData(rate=1, rating_name="rating")]

        with pytest.raises(ValidationError, match="At most one rate per rating_name"):
            one_rate_per_rating_name(ratings)


class TestThrottle:
    def test_customer_is_refused_after_the_limit(self, make_customer, rates):
        rates(reviews_create="2/hour")
        token, other = make_customer("buyer"), make_customer("other")

        statuses = [_post(token, sku=f"SKU-{i}").status_code for i in range(3)]

        assert statuses == [200, 200, 429]
        assert _post(other).status_code == 200

    def test_429_carries_retry_after_and_stores_nothing(self, make_customer, rates):
        rates(reviews_create="1/hour")
        token = make_customer()
        _post(token, sku="SKU-1")

        response = _post(token, sku="SKU-2")

        assert response.status_code == 429
        assert response["Retry-After"].isdigit()
        assert response.json()["meta"]["status"] == "THROTTLED"
        assert Review.objects.count() == 1

    def test_unauthenticated_post_is_401_before_the_throttle(self, db, rates):
        rates(reviews_create="1/hour")

        statuses = [Client().post(URL, data="{}", content_type="application/json").status_code for _ in range(2)]

        assert statuses == [401, 401]

    def test_get_is_not_throttled(self, db, rates):
        rates(reviews_create="1/hour")

        statuses = [Client().get(URL, data={"sku": "SKU-1", "page": 1, "limit": 10}).status_code for _ in range(2)]

        assert statuses == [200, 200]

    def test_unconfigured_scope_uses_the_fallback_rate(self, rates):
        rates()

        assert ReviewCreateThrottle().rate == "20/hour"

    @pytest.mark.parametrize("bad", [None, "", "banana", "5/", "x/hour", "5/banana", 5])
    def test_malformed_rate_falls_back_to_the_class_rate(self, rates, bad):
        rates(reviews_create=bad)

        throttle = ReviewCreateThrottle()

        assert throttle.rate == "20/hour"
        assert throttle.num_requests == 20

    def test_configured_rate_wins(self, rates):
        rates(reviews_create="7/min")

        assert ReviewCreateThrottle().num_requests == 7
