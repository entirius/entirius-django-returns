# AGENTS.md

Order returns (RMA) for the Entirius checkout — distribution `entirius-django-returns`,
Django app `django_returns`.

## Commands

| Command | Meaning |
|---|---|
| `make install` | sync dependencies (uv, incl. extras) |
| `make check` | lint + format-check (ruff) |
| `make fix` | auto-fix lint + format |
| `make test` | test suite (pytest + pytest-django) |
| `make test-legacy` | test suite without django_access (legacy key path) |

Tests need PostgreSQL: set `DATABASE_URL` (the default in `tests/settings.py` points at a local postgres).

## Conventions

- English only: code, docs, commits, branches, PRs.
- MPL-2.0: every non-trivial source file carries the license header (pre-commit inserts it).
- Toolchain: uv + ruff + hatchling + pytest; all config in `pyproject.toml`; `uv.lock` committed.
- Git flow: `master` (production) + `develop` (integration); changes land via PR; semver tag on `master`.
- Never rename the package / Django app_label / DB table prefix `django_returns` — it is a schema contract.
- Migrations are part of the public contract — never edit an already released migration.
- Access: areas and token scopes live on the AppConfig (`access_areas`, `access_token_scopes`,
  `access_route_rules`), every admin view carries `access_area`; a new admin route without one fails
  `tests/test_access_ownership.py`.
- Default: do not commit — git is the user's call.
- No AI attribution in commits or PR descriptions.

## Architecture

```
src/django_returns/
├── apps.py                 # AppConfig (is_volkanos=True)
├── settings.py             # host-overridable settings; PRIVATE_DIR required (fail-fast)
├── models/                 # APIKey, Channel, OrderReturn, ReturnAttachment (+BaseModel)
├── domain/dto/             # marshmallow-dataclass DTO for order returns
├── services/               # attachment_service: allowed attachment types, checked before a file is stored
├── views/                  # storefront API (order_return, return_attachment) — X-API-KEY guarded
├── worker/order_return.py  # status flow + confirmation e-mail (django_email)
├── utils/                  # api decorators (django_utils), pagination; api_keys.py: the key check — django_access token
│                           # (returns.api) when installed, else APIKey
├── admin.py                # ModelAdmin registrations (inline paginator)
├── bi.py                   # BI events (bievents)
├── urls.py                 # mounts return API under API_BASE_URL
└── management/commands/    # returns-generate-api-key (refuses when django_access is installed)
```

Module dependencies: `django_checkout` (Order / ProductRepresentation FKs, enums, order status flow), `django_email`
(confirmation e-mail, hard import in the worker), `django_utils` (api decorators, exceptions, BaseModel),
`django_accounts` (schema-only FK `OrderReturn.customer`, no Python import), `pdf_generator` (return form PDF, views),
`bievents` and `process_logger` (BI events + logging), `django-admin-inline-paginator` (admin inlines).

The test suite is an import smoke test (`tests/test_smoke.py`) — real RMA flow tests are an open TODO.

| Topic | Where |
|---|---|
| Endpoint reference (Polish; translation pending) | `docs/return_api.md` |
| Settings and the PDF form template | `src/django_returns/settings.py` |
| Key check (access token or legacy key) | `src/django_returns/utils/api_keys.py` |

## Settings

| Setting | Default | Purpose |
|---|---|---|
| `PRIVATE_DIR` | _none_ — REQUIRED | attachment storage root (`returns/` subdir) |
| `API_BASE_URL` | `"api"` | URL prefix |
| `NEW_ACCOUNT_EMAIL_TEMPLATE_PATH_HTML` | module template | e-mail template override |
| `LOGO_URL` | `""` | logo used in e-mail templates |
| `DAYS_TO_RETURN` | `14` | return window after the order was completed |
| `PDF_RETURN_TEMPLATE` | module template | layout of the PDF return form |
| `RETURNS_ALLOWED_ATTACHMENT_EXTENSIONS` | pdf, txt, csv, jpg, jpeg, png, gif, webp, heic, doc, docx, xls, xlsx, odt, ods | file types a customer attachment may have: the last extension of the name, case-insensitive; a type with a known signature must also start with it |

## Gotchas

- The return views (candidate, extra data, create, listing, detail) read the customer's orders and returns of the
  URL's channel only; an order or a return of another channel answers 404 `4002`.
- The listing sorts by `SORTABLE_FIELDS` (`created_at`, `modified_at`, `status`) only; any other `sort` field
  answers 400 `4016`.
- A customer attachment (`POST returns/<return_id>`) whose type is not in `RETURNS_ALLOWED_ATTACHMENT_EXTENSIONS`, or
  whose content does not start with its type's signature, answers 400 `4017`; nothing of that request is stored.
- The customer attachment download (`returns/<return_id>/file/<file_id>/customer/<uid>`) takes no X-API-KEY, only the
  customer JWT (401 without it), and serves the files of the caller's own returns only (403
  `return_and_user_unmatched` otherwise, also when `uid` is not the caller's or the order is a guest order).
- The staff download routes (`attachments/order_return/<pk>`, `attachments/order_attachment/<pk>`) answer 401 without
  a permission, 404 for an unknown pk or a missing file, else the file as a download (`application/octet-stream`).
