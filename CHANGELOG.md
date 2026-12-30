# Changelog

## Unreleased

- `name`, `title` and `detail` of a review are stored as plain text, whatever the way in (POST, PATCH, CSV import,
  admin): HTML tags are dropped, `<br>` and `</p>` become a new line, a `<` that could still open a tag becomes `‹`.
  `5 < 10`, `<3` and `&` stay as typed and nothing is HTML-escaped, so clients escape the text once on display.
  Reviews stored earlier are cleaned on their next save. The Magento export sends the stored text.
- `name` is limited to `MAX_REVIEW_NAME_LENGTH` characters (new setting, default `128`) in POST and PATCH; a longer one
  answers 400. A name of markup alone counts as blank. A name derived from the customer is cut to the limit.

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
