# Changelog

## 3.0.1 — 2026-11-29

- The review POST (customer JWT) is throttled per customer: scope `reviews_create` in
  `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`, `20/hour` when the scope is missing or malformed. Over the limit the
  answer is 429 with `Retry-After` (`meta.status` "THROTTLED") and nothing is stored. GET and the moderation PATCH are
  not throttled.
- Ratings are checked against the scale: `rate` from `MIN_RATE` (new setting, default `1`) to `MAX_RATE`; a POST
  carries at most `len(RATINGS_NAME)` ratings and one rate per `rating_name`. Anything else answers 400 with the
  usual validation error and stores nothing. The `rate` range applies to the moderation PATCH as well.
- The review POST stores its rates in one insert and recalculates the average once, after all rates; the stored
  average is unchanged.

## 3.0.0 — 2026-10-12

- Keys verified by django-access when installed: the X-API-KEY routes check access tokens through
  `verify_api_key` (scope `reviews.moderate` on the URL channel — a pinned token passes on its own
  channel only), never the legacy table; the refusal stays
  401 "Invalid api key". Without django-access nothing changes. `reviews-generate-api-key` then refuses and
  names `access_token create`; the key admin becomes read-only.
- The key admin shows only the last four characters of a key.
- The moderation PATCH with a channel-pinned access token finds only that channel's reviews (404 for another
  channel's UUID); unpinned and legacy keys keep reaching every review.
