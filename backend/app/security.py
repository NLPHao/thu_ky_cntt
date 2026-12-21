"""Module bảo mật: kiểm tra đuôi email Trường ĐH Nha Trang, băm mật khẩu PBKDF2 và cấp Token phiên đăng nhập."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

# Khóa ký token (đọc từ môi trường hoặc sinh ổn định theo máy cục bộ nếu chưa đặt)
_TOKEN_SECRET = os.environ.get("AUTH_SECRET_KEY", "ntu-cntt-virtual-secretary-local-secret-2026").encode("utf-8")
TOKEN_TTL_SECONDS = 60 * 60 * 12  # 12 giờ


# Tài khoản giảng viên ảo phục vụ kiểm thử gửi/nhận email thông báo lịch hẹn thực tế qua Gmail
ALLOWED_TEST_STAFF_EMAILS = {"haontt6262@gmail.com"}


def validate_ntu_email_and_infer_role(email: str) -> tuple[bool, str, str]:
    """
    Kiểm tra quy tắc email Trường Đại học Nha Trang:
    - Sinh viên Khoa CNTT: đuôi 'cntt@ntu.edu.vn' (ví dụ: an.nv.65cntt@ntu.edu.vn)
    - Giảng viên / Cán bộ Khoa: đuôi '@ntu.edu.vn' (không kết thúc bằng 'cntt@ntu.edu.vn')
      hoặc email giảng viên kiểm thử nằm trong ALLOWED_TEST_STAFF_EMAILS.

    Returns:
        tuple[is_valid, inferred_role ('student' | 'staff'), error_message]
    """
    normalized = email.strip().lower()
    if normalized in ALLOWED_TEST_STAFF_EMAILS:
        return True, "staff", ""

    if "@" not in normalized or not normalized.endswith("@ntu.edu.vn"):
        return (
            False,
            "",
            "Chỉ chấp nhận email Trường Đại học Nha Trang (đuôi @ntu.edu.vn hoặc cntt@ntu.edu.vn).",
        )

    local_part = normalized.split("@", 1)[0]
    if not local_part:
        return False, "", "Địa chỉ email không hợp lệ."

    if normalized.endswith("cntt@ntu.edu.vn"):
        return True, "student", ""

    return True, "staff", ""


def hash_password(password: str, salt: str | None = None) -> str:
    """Băm mật khẩu bằng PBKDF2-HMAC-SHA256 kèm salt ngẫu nhiên."""
    chosen_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        chosen_salt.encode("utf-8"),
        120_000,
    ).hex()
    return f"pbkdf2_sha256${chosen_salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Kiểm tra mật khẩu khớp với chuỗi băm PBKDF2."""
    if not stored_hash or "$" not in stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt, expected = parts
    candidate = hash_password(password, salt=salt).split("$")[-1]
    return hmac.compare_digest(candidate, expected)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(user: dict[str, Any]) -> str:
    """Tạo Bearer Token ký HMAC-SHA256 chứa thông tin phiên đăng nhập."""
    payload = {
        "uid": user["id"],
        "email": user["email"],
        "role": user["role"],
        "full_name": user["full_name"],
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    payload_b64 = _b64url_encode(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    sig = hmac.new(_TOKEN_SECRET, payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Giải mã và xác thực chữ ký + hạn dùng của Bearer Token."""
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(_TOKEN_SECRET, payload_b64.encode("ascii"), hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:  # noqa: BLE001
        return None


def generate_otp_code() -> str:
    """Sinh mã xác nhận 6 chữ số ngẫu nhiên an toàn bằng secrets."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp_code(email: str, code: str) -> str:
    """Băm mã OTP kèm địa chỉ email bằng HMAC-SHA256 để lưu an toàn trong SQL."""
    msg = f"{email.strip().lower()}:{code.strip()}".encode("utf-8")
    return hmac.new(_TOKEN_SECRET, msg, hashlib.sha256).hexdigest()


def verify_otp_code(email: str, code: str, expected_hash: str) -> bool:
    """Kiểm tra mã OTP người dùng nhập khớp với mã băm đã lưu."""
    if not code or not expected_hash:
        return False
    candidate = hash_otp_code(email, code)
    return hmac.compare_digest(candidate, expected_hash)
