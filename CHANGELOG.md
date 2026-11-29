# Changelog

## 4.0.1 — 2026-11-29

### Changes

- Attachments: allowed file types are configurable (`RETURNS_ALLOWED_ATTACHMENT_EXTENSIONS`) and checked before the
  file is stored. The last extension of the file name counts, case-insensitive; a type with a known signature must
  also start with it. Any other file answers 400 `4017` and nothing of that request is stored.
- Attachment downloads are served as downloads: the staff routes answer `application/octet-stream` with
  `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`, check the permission first (401 as before)
  and answer 404 for an unknown return or attachment or a missing file.
- Return attachment download requires the owner: the customer route takes the customer JWT (401 without it; no
  X-API-KEY, as before) and serves the files of the caller's own returns only (403 otherwise, also for a guest order).
  URL and success response are unchanged.

## 4.0.0 — 2026-10-12

### Security

- The return views (candidate, extra data, create, listing, detail) read the customer's orders and returns of the
  URL's channel only (a token pinned to one channel could read the same customer's data of another one). An order
  or a return of another channel answers 404 `4002`.
- The returns listing sorts by `created_at`, `modified_at` or `status` only; any other `sort` field answers 400
  `4016` (the client's field went to `order_by()` unchecked).

### Changes

- Access: the module declares its own access areas on its AppConfig and its admin views (copied from the
  entirius-django-access defaults; behaviour unchanged).
- Keys verified by django-access when installed: the X-API-KEY routes check access tokens through
  `verify_api_key` (scope `returns.api`) on the URL's channel (a pinned token works on its channel only), never the legacy table; the refusal stays
  401 "Invalid api key". Without django-access nothing changes. `returns-generate-api-key` then refuses and
  names `access_token create`; the key admin becomes read-only.
- The key admin dropped its `generate_new_key` action (it never had an implementation), on both paths.
- The key admin list shows only the last four characters of a key and no longer searches by key; the change page shows the raw key read-only without django-access and the masked one with it.
