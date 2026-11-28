# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Throttle of the v1 review POST, per customer.

The scope ``reviews_create`` is overridable through ``REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]``; the class-level
``fallback_rate`` applies when the scope is missing or malformed, so ``get_rate`` never returns ``None`` (DRF: no
throttling). The bucket is the customer set by ``django_utils``' ``authenticate``: put ``throttled`` below it.
"""

import math
from collections.abc import Callable
from functools import wraps

from django.http import HttpRequest, HttpResponse, JsonResponse
from django_utils.api.responses import Response, to_json_response
from rest_framework.settings import api_settings
from rest_framework.throttling import SimpleRateThrottle


class ReviewCreateThrottle(SimpleRateThrottle):
    scope = "reviews_create"
    fallback_rate = "20/hour"

    def __init__(self) -> None:
        # DRF skips get_rate() when ``rate`` is set on the class; resolve config-or-fallback here instead.
        self.rate = self.get_rate()
        self.num_requests, self.duration = self.parse_rate(self.rate)

    def get_rate(self) -> str:
        rate = (api_settings.DEFAULT_THROTTLE_RATES or {}).get(self.scope)
        if not isinstance(rate, str) or "/" not in rate:  # parse_rate accepts None: that would mean no throttling
            return self.fallback_rate
        try:
            self.parse_rate(rate)
        except (ValueError, KeyError, IndexError):
            return self.fallback_rate
        return rate

    def get_cache_key(self, request: HttpRequest, view: Callable | None) -> str:
        return self.cache_format % {"scope": self.scope, "ident": f"customer:{request.customer.pk}"}


def throttled(throttle_class: type[SimpleRateThrottle]) -> Callable:
    """A DRF throttle on a v1 function view: over the limit, 429 with ``Retry-After``."""

    def decorator(view: Callable) -> Callable:
        @wraps(view)
        def _wrapped(request: HttpRequest, *args, **kwargs) -> HttpResponse:
            throttle = throttle_class()
            if throttle.allow_request(request, view):
                return view(request, *args, **kwargs)
            return too_many_requests(throttle.wait())

        return _wrapped

    return decorator


def too_many_requests(wait: float | None) -> JsonResponse:
    response = to_json_response(Response("Request was throttled", status="THROTTLED", status_code=429))
    response["Retry-After"] = str(math.ceil(wait) if wait else 1)
    return response
