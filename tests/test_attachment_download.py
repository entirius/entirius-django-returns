# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Attachment downloads: staff get a download (never an inline page), customers get the files of their own returns.

Views are called directly (the module's test settings have no ROOT_URLCONF).
"""

import json
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django_accounts.models import Customer
from django_checkout.models import Order

from django_returns.models import OrderReturn, ReturnAttachment
from django_returns.views.order_return import download_attachment_view, download_return_file_view
from django_returns.views.return_attachment import get_order_attachment

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("_jwt_backend", "stored_files")]

CHANNEL = "shop-download"
CONTENT = b"%PDF-1.4\n%example\n"


@pytest.fixture
def attachment(customer_jwt, checkout_channel) -> ReturnAttachment:
    """A return of the customer ``returner`` with one stored file, set as its return form too."""
    customer = Customer.objects.get(user__username="returner")
    order = Order.objects.create(channel=checkout_channel(CHANNEL), customer=customer, order_body={})
    order_return = OrderReturn.objects.create(order=order, customer=customer)
    stored = ReturnAttachment.objects.create(
        name="form.pdf", order_return=order_return, attachment=SimpleUploadedFile("form.pdf", CONTENT)
    )
    order_return.return_attachment = stored
    order_return.save()
    return stored


def _staff(*permissions: str):
    user = get_user_model().objects.create_user(username="staffer", email="staffer@example.com", is_staff=True)
    user.user_permissions.add(*Permission.objects.filter(codename__in=permissions))
    return get_user_model().objects.get(pk=user.pk)  # fresh instance: no cached permissions


def _staff_get(view, user, pk):
    request = RequestFactory().get("/")
    request.user = user
    return view(request, pk=pk)


def _staff_views(attachment: ReturnAttachment) -> list[tuple]:
    return [(download_return_file_view, attachment.order_return.pk), (download_attachment_view, attachment.pk)]


@pytest.mark.parametrize("permission", ["view_returnattachment", "view_orderreturn"])
def test_staff_download_is_an_attachment(attachment, permission):
    staff = _staff(permission)
    for view, pk in _staff_views(attachment):
        response = _staff_get(view, staff, pk)
        assert response.status_code == 200
        assert response["Content-Type"] == "application/octet-stream"
        assert response["Content-Disposition"].startswith("attachment; filename=")
        assert "form" in response["Content-Disposition"]
        assert response["X-Content-Type-Options"] == "nosniff"
        assert b"".join(response.streaming_content) == CONTENT


def test_staff_download_of_an_unknown_pk_is_not_found(db):
    staff = _staff("view_returnattachment")
    assert _staff_get(download_return_file_view, staff, uuid.uuid4()).status_code == 404
    assert _staff_get(download_attachment_view, staff, 999999).status_code == 404


def test_staff_download_of_a_return_without_a_form_is_not_found(attachment):
    OrderReturn.objects.filter(pk=attachment.order_return.pk).update(return_attachment=None)
    staff = _staff("view_orderreturn")
    assert _staff_get(download_return_file_view, staff, attachment.order_return.pk).status_code == 404


def test_staff_download_of_a_missing_file_is_not_found(attachment):
    attachment.attachment.storage.delete(attachment.attachment.name)
    staff = _staff("view_returnattachment")
    for view, pk in _staff_views(attachment):
        assert _staff_get(view, staff, pk).status_code == 404


@pytest.mark.parametrize("make_user", [AnonymousUser, _staff], ids=["anonymous", "staff-without-permission"])
def test_staff_download_without_permission_is_unauthorized(attachment, make_user):
    user = make_user()
    for view, pk in [*_staff_views(attachment), (download_attachment_view, 999999)]:
        assert _staff_get(view, user, pk).status_code == 401


@pytest.fixture
def customer_get(attachment):
    """GET the attachment through the customer route (no key); ``uid`` defaults to the owner's."""
    owner_uid = str(attachment.order_return.order.customer.uid)

    def customer_get(jwt: str | None, uid: str = owner_uid):
        headers = {} if jwt is None else {"HTTP_AUTHORIZATION": f"Bearer {jwt}"}
        request = RequestFactory().get("/", **headers)
        kwargs = {"return_id": str(attachment.order_return.id), "file_id": str(attachment.pk), "uid": uid}
        return get_order_attachment(request, channel_idx=CHANNEL, version="1", **kwargs)

    return customer_get


def test_customer_download_without_a_token_is_unauthorized(customer_get):
    assert customer_get(None).status_code == 401


def test_customer_download_of_another_customers_return_is_forbidden(customer_get, make_customer_jwt):
    stranger_jwt = make_customer_jwt("stranger")
    stranger_uid = str(Customer.objects.get(user__username="stranger").uid)
    for response in (customer_get(stranger_jwt), customer_get(stranger_jwt, uid=stranger_uid)):
        assert response.status_code == 403
        assert json.loads(response.content)["meta"]["status"] == "return_and_user_unmatched"


def test_customer_download_by_a_user_without_a_customer_is_refused(customer_get):
    """The JWT backend accepts customers only: a staff token without a customer never reaches the view."""
    from rest_framework_simplejwt.tokens import RefreshToken

    user = get_user_model().objects.create_user(username="nocustomer", email="nocustomer@example.com", is_staff=True)
    assert customer_get(str(RefreshToken.for_user(user).access_token)).status_code == 401


def test_customer_download_of_a_guest_order_is_forbidden(customer_get, customer_jwt, attachment):
    Order.objects.filter(pk=attachment.order_return.order.pk).update(customer=None)
    assert customer_get(customer_jwt).status_code == 403


def test_customer_download_with_another_uid_is_forbidden(customer_get, customer_jwt):
    assert customer_get(customer_jwt, uid=str(uuid.uuid4())).status_code == 403


def test_customer_download_of_the_owners_file(customer_get, customer_jwt):
    response = customer_get(customer_jwt)
    assert response.status_code == 200
    assert response.content == CONTENT
    assert response["x-filename"] == "form.pdf"
    assert response["Content-Disposition"].startswith("attachment; filename=")
