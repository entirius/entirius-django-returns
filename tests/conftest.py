# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

import secrets

import pytest
from django.apps import apps


def import_keys_into_access() -> None:
    """With django_access installed keys are tokens: import the legacy rows as a deploy's migrate does."""
    if apps.is_installed("django_access"):
        from django_access.services.legacy import import_legacy_keys

        import_legacy_keys()


@pytest.fixture
def make_api_key(db):
    """Create an X-API-KEY the module accepts today and return its raw value.

    returns keys carry no channel and no scope, so both arguments are accepted and ignored. The key contract tests
    go through this helper only (with django_access installed it also imports the key as a legacy token), so moving
    the check onto another key store changes this function, never the assertions. Values are random and never printed.
    """
    from django_returns.models import APIKey

    def make_api_key(channel=None, scope: str | None = None) -> str:
        raw = secrets.token_hex(32)
        APIKey.objects.create(key=raw)
        import_keys_into_access()
        return raw

    return make_api_key


@pytest.fixture
def _jwt_backend(settings):
    """The v1 ``@authenticate`` resolves the customer through django.contrib.auth backends."""
    settings.AUTHENTICATION_BACKENDS = [
        "django_accounts.backends.JWTAccessBackend",
        "django.contrib.auth.backends.ModelBackend",
    ]


@pytest.fixture
def make_customer_jwt(db):
    """Create a user with a customer and return the customer's access token (JWT)."""
    from django.contrib.auth import get_user_model
    from django_accounts.models import Customer
    from rest_framework_simplejwt.tokens import RefreshToken

    def make_customer_jwt(username: str) -> str:
        user = get_user_model().objects.create_user(username=username, email=f"{username}@example.com")
        Customer.objects.create(user=user)
        return str(RefreshToken.for_user(user).access_token)

    return make_customer_jwt


@pytest.fixture
def customer_jwt(make_customer_jwt) -> str:
    return make_customer_jwt("returner")


@pytest.fixture
def checkout_channel(db):
    """Create a returns channel and the checkout channel of the same idx; returns the checkout one."""
    from django_checkout.models import Channel as CheckoutChannel
    from django_regional.models import Country, Currency, Language

    from django_returns.models import Channel

    def checkout_channel(idx: str) -> CheckoutChannel:
        language, _ = Language.objects.get_or_create(iso2="en", defaults={"iso3": "eng", "name_en": "English"})
        currency, _ = Currency.objects.get_or_create(iso3="EUR", defaults={"name_en": "Euro"})
        if not Country.objects.filter(iso2="PL").exists():  # Country.save() is blocked (seed model)
            Country.objects.bulk_create([Country(iso2="PL", iso3="POL", name_en="Poland", name_pl="Polska")])
        country = Country.objects.get(iso2="PL")
        Channel.objects.create(idx=idx, label=idx)
        return CheckoutChannel.objects.create(
            idx=idx, label=idx, min_order_price=0, default_language=language, default_currency=currency,
            default_country=country,
        )  # fmt: skip

    return checkout_channel


@pytest.fixture
def stored_files(db):
    """Delete the files the test stored as return attachments."""
    yield
    from django_returns.models import ReturnAttachment

    for attachment in ReturnAttachment.objects.all():
        attachment.attachment.delete(save=False)
