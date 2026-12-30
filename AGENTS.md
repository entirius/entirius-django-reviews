# AGENTS.md

Product reviews and ratings — distribution `entirius-django-reviews`, Django app `django_reviews`.

## Commands

| Command | Meaning |
|---|---|
| `make install` | sync dependencies (uv, incl. extras) |
| `make check` | lint + format-check (ruff) |
| `make fix` | auto-fix lint + format |
| `make test` | test suite (pytest + pytest-django) |
| `make test-legacy` | same suite without `django_access` (legacy key path) |

## Conventions

- English only: code, docs, commits, branches, PRs.
- MPL-2.0: every non-trivial source file carries the license header (pre-commit inserts it).
- Toolchain: uv + ruff + hatchling + pytest; all config in `pyproject.toml`; `uv.lock` committed.
- Git flow: `master` (production) + `develop` (integration); changes land via PR; semver tag on `master`.
- Never rename the package / Django app_label / DB table prefix `django_reviews` — it is a schema contract.
- Migrations are part of the public contract — never edit an already released migration.
- Default: do not commit — git is the user's call.
- No AI attribution in commits or PR descriptions.

## Architecture

- **Models** (`models/`): `Review` (FK `product` → `ProductRepresentation`, FK `customer` →
  `django_accounts.Customer`, nullable), `Rate` (per-criterion rating, FK → `Review`),
  `ProductRepresentation` (SKU/name read model reviews attach to), `APIKey` (X-API-KEY auth; with
  `django_access` installed the key is an access token of scope `reviews.moderate`, checked in `utils/api_keys.py`).
- **API** (`views/`, `urls.py`): built on `django_utils.api` (decorators, exceptions, paginated
  responses) — not DRF. Public GET listing + authenticated submit/patch.
- **Admin** (`admin.py`): moderation of reviews and CSV import of ratings.
- **Domain** (`domain/`): marshmallow-dataclass DTOs and the review importer. A POST carries at most
  `len(RATINGS_NAME)` ratings, one per `rating_name`, each `rate` within `MIN_RATE`..`MAX_RATE`.
- **Plain text** (`utils/plain_text.py`): `Review.save()` drops markup from `name`, `title` and `detail` whatever the
  way in (POST, PATCH, CSV import, admin); nothing is HTML-escaped, clients escape on display. `QuerySet.update()` and
  `bulk_create()` bypass it.
- **Throttle** (`utils/throttling.py`): `ReviewCreateThrottle` (scope `reviews_create`, per customer) on the v1
  POST through the `throttled` decorator, below `authenticate`.
- **Workers** (`worker/`): average-rating recalculation and read-model fill from PIM.
- **BI** (`bi.py`): `bievents` events for review calculations and Magento sends.

### Integration points

- `entirius-django-accounts` (**required**) — `Review.customer` FK; the importer resolves a
  `Customer` by e-mail (soft, `try/except ImportError`).
- `entirius-django-pim` (**required**) — `fill-reviews-product-representation-from-pim` command
  builds the read model from PIM products.
- `entirius-py-magento2-sdk2` (extra `magento`) — `Review.send_to_magento` pushes reviews when installed.

| Topic | Where |
|---|---|
| Package overview | `docs/README.md` |
| Management commands | `docs/commands.md` |
| API | `docs/reviews_api.md`, `docs/Review.postman_collection.json` |

## Settings

Read via `getattr(settings, ...)` (see `settings.py`), all with defaults:

| Setting | Default | Meaning |
|---|---|---|
| `MAX_REVIEW_DETAIL_LENGTH` | `4000` | max review body length |
| `MAX_REVIEW_TITLE_LENGTH` | `128` | max review title length |
| `MAX_REVIEW_NAME_LENGTH` | `128` | max author name length in POST and PATCH (the Magento nickname column) |
| `RATINGS_NAME` | `["rating"]` | allowed rating criteria |
| `AVAILABLE_REVIEW_SOURCE` | `["self/volkanos"]` | allowed review sources |
| `MIN_RATE` | `1` | min rating value |
| `MAX_RATE` | `5` | max rating value |
| `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["reviews_create"]` | `20/hour` | review POST, per customer; missing or malformed → the default |
| `API_BASE_URL` | `"api"` | API path prefix |
| `OVERWRITE_RATES` | `False` | PATCH overwrites ratings vs. appends |
| `MAGENTO2_URL_FOR_CHECKOUT_EXPORT` | `None` | Magento base URL for review export |
| `MAGENTO2_TOKEN_FOR_CHECKOUT_EXPORT` | `None` | Magento token for review export |
| `FIRST_PLUS_LASTNAME_WHEN_REVIEW_NAME_BLANK` | `False` | derive author name from customer |
| `FILL_BLANK_NAME_AS_N_SLASH_A` | `False` | fall back to `n/a` for blank author name |
| `BI_ENVIRONMENT` / `BI_BUSINESS_UNIT` | — | required by `bi.py` at import time |
