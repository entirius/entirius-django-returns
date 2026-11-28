# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""A customer attachment is checked for its type before anything of the request is stored.

The type is the last extension of the file name, case-insensitive, against RETURNS_ALLOWED_ATTACHMENT_EXTENSIONS; a
type with a known signature must also start with it. A refused request answers 400 ``4017``. Views are called
directly (the module's test settings have no ROOT_URLCONF).
"""

import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django_accounts.models import Customer
from django_checkout.models import Order

from django_returns.models import OrderReturn, ReturnAttachment
from django_returns.views.order_return import detail_return

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("_jwt_backend", "stored_files")]

CHANNEL = "shop-upload"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
PDF = b"%PDF-1.4\n%example\n"


@pytest.fixture
def order_return(customer_jwt, checkout_channel) -> OrderReturn:
    customer = Customer.objects.get(user__username="returner")
    order = Order.objects.create(channel=checkout_channel(CHANNEL), customer=customer, order_body={})
    return OrderReturn.objects.create(order=order, customer=customer)


@pytest.fixture
def upload(customer_jwt, make_api_key, order_return):
    """POST files to the return as its customer; returns ``(status, data)``."""
    headers = {"HTTP_X_API_KEY": make_api_key(), "HTTP_AUTHORIZATION": f"Bearer {customer_jwt}"}

    def upload(*files: tuple[str, bytes]) -> tuple[int, object]:
        data = {f"file{index}": SimpleUploadedFile(name, content) for index, (name, content) in enumerate(files)}
        request = RequestFactory().post("/returns/", data=data, **headers)
        response = detail_return(request, channel_idx=CHANNEL, version="1", return_id=str(order_return.id))
        return response.status_code, json.loads(response.content)["data"]

    return upload


@pytest.mark.parametrize("name", ["page.html", "photo.png.exe", "script.svg", "noextension"])
def test_upload_refuses_a_disallowed_extension(upload, name):
    assert upload((name, PNG)) == (400, "4017")
    assert not ReturnAttachment.objects.exists()


@pytest.mark.parametrize(("name", "content"), [("photo.png", b"<html></html>"), ("form.pdf", PNG)])
def test_upload_refuses_content_not_matching_the_type(upload, name, content):
    assert upload((name, content)) == (400, "4017")
    assert not ReturnAttachment.objects.exists()


def test_upload_stores_nothing_when_one_file_is_refused(upload):
    assert upload(("form.pdf", PDF), ("page.html", b"<p>example</p>")) == (400, "4017")
    assert not ReturnAttachment.objects.exists()


@pytest.mark.parametrize(("name", "content"), [("photo.PNG", PNG), ("form.pdf", PDF), ("notes.txt", b"example")])
def test_upload_stores_an_allowed_file(upload, order_return, name, content):
    assert upload((name, content)) == (200, "Successfully added 1 attachments")
    stored = ReturnAttachment.objects.get(order_return=order_return)
    assert stored.name == name
    assert stored.attachment.read() == content
