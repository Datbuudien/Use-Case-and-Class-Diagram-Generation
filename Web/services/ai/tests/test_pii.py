"""Masking of personal data for the analysis export: e-mail addresses, phone numbers, URLs and personal names are
masked; domain words, title-case headings, years and prices are not."""

from __future__ import annotations

import pytest

from app.domain import pii, prompt_text


@pytest.mark.parametrize(
    ("text", "expected", "kind"),
    [
        ("Gửi về an.nguyen+lib@thuvien.edu.vn.", "Gửi về <email>.", "email"),
        ("Contact JOHN.DOE@Example.COM today", "Contact <email> today", "email"),
        ("Gọi 0912 345 678 để đặt bàn.", "Gọi <phone> để đặt bàn.", "phone"),
        ("Hotline +84 912-345-678.", "Hotline <phone>.", "phone"),
        ("Tổng đài (028) 3829 1234 hoạt động 24/7.", "Tổng đài <phone> hoạt động 24/7.", "phone"),
        ("Call 0912.345.678 or 0283 829 1234", "Call <phone> or <phone>", "phone"),
        ("Spec at https://example.com/a?b=1.", "Spec at <url>.", "url"),
    ],
)
def test_contacts_are_masked(text: str, expected: str, kind: str):
    scrubbed = pii.scrub(text)
    assert scrubbed.text == expected
    assert scrubbed.masked[kind] == expected.count(f"<{kind}>")
    assert set(scrubbed.masked) == {kind}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Vietnamese full names, with and without diacritics, wherever they stand in the sentence.
        ("Khách hàng Nguyễn Văn An đặt phòng.", "Khách hàng <name> đặt phòng."),
        ("Trần Thị Bình là thủ thư.", "<name> là thủ thư."),
        ("Nguoi duyet: Pham Minh Tuan, Le Thi Hoa.", "Nguoi duyet: <name>, <name>."),
        ("Thủ Thư Nguyễn Văn An duyệt phiếu mượn.", "Thủ Thư <name> duyệt phiếu mượn."),
        ("Bác sĩ Hồ Thị Mai khám bệnh.", "Bác sĩ <name> khám bệnh."),
        # An honorific, lower case mid-sentence or capitalised; the honorific itself stays.
        ("Liên hệ ông Minh hoặc chị Lan Anh.", "Liên hệ ông <name> hoặc chị <name>."),
        ("Ask Dr. Smith or Mrs Brown.", "Ask Dr. <name> or Mrs <name>."),
        # A phrase that introduces a name.
        ("Tên tôi là Hoa, tôi quản lý kho.", "Tên tôi là <name>, tôi quản lý kho."),
        ("Họ và tên: Đức Anh", "Họ và tên: <name>"),
        ("My name is John Carter and I run a shop.", "My name is <name> and I run a shop."),
        # A common given name with a surname.
        ("Alice Johnson approves loans.", "<name> approves loans."),
    ],
)
def test_personal_names_are_masked(text: str, expected: str):
    scrubbed = pii.scrub(text)
    assert scrubbed.text == expected
    assert scrubbed.masked["name"] == expected.count(pii.NAME_MASK)


@pytest.mark.parametrize(
    "text",
    [
        # Title-case headings and use case names.
        "Hệ Thống Quản Lý Đặt Phòng cho phép Đăng Ký Thành Viên.",
        "Khóa Tiếng Anh Giao Tiếp mở vào tháng 9.",
        "The Customer places an Order; the Bill Payment module issues an Invoice.",
        # Compounds that start with a word that is also a surname.
        "Bác sĩ xem Hồ Sơ Bệnh Án và ghi Lý Do Từ Chối.",
        "Lương Cơ Bản và Đào Tạo Nhân Viên do phòng nhân sự quản lý.",
        "Chi nhánh Hồ Chí Minh và Hà Nội.",
        # Numbers that are not phone numbers; the masks themselves.
        "In 2026 the library lends 1500 books; fines are 20000 VND, ISBN 978-3-16.",
        "Liên hệ <email> hoặc <phone>, xem <url>, gặp <name>.",
        # A lone capitalised word is never taken for a name.
        "Admin, Librarian và Member dùng UML.",
    ],
)
def test_domain_text_is_left_alone(text: str):
    scrubbed = pii.scrub(text)
    assert scrubbed.text == text
    assert sum(scrubbed.masked.values()) == 0


def test_scrub_is_idempotent_and_counts_every_mask():
    text = "Ông Nguyễn Văn An (an@example.com, 0912 345 678) và Dr. Smith đặt lịch tại https://clinic.example/booking."
    once = pii.scrub(text)
    assert once.text == "Ông <name> (<email>, <phone>) và Dr. <name> đặt lịch tại <url>."
    assert dict(once.masked) == {"email": 1, "url": 1, "phone": 1, "name": 2}
    twice = pii.scrub(once.text)
    assert twice.text == once.text
    assert sum(twice.masked.values()) == 0


def test_long_prompt_is_scrubbed_quickly():
    text = "Khách hàng Nguyễn Văn An đặt phòng và thanh toán hoá đơn. " * 140  # ~8 000 characters
    scrubbed = pii.scrub(text)
    assert scrubbed.masked["name"] == 140
    assert "Nguyễn" not in scrubbed.text


def test_stored_prompt_masks_contacts_but_keeps_names():
    # The stored prompt is fed back to the model as the requirements of a later edit: only contacts are masked there.
    stored = prompt_text.for_storage("Ông Nguyễn Văn An, 0912 345 678, an@example.com", store_raw=False)
    assert stored.text == "Ông Nguyễn Văn An, <phone>, <email>"
