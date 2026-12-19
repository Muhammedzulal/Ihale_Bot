"""Kimlik doğrulama ve yetkilendirme servisi (OOP).

Harici bağımlılık gerektirmeyen güvenli PBKDF2-SHA256 parola hashleme,
HMAC-SHA256 imzalı Bearer token (JWT-benzeri) doğrulaması, oturum iptali (logout)
ve kaba kuvvet (brute-force) giriş hız sınırlaması sağlar.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import sqlite3
import threading
import time
from typing import Optional

from . import config, db

log = logging.getLogger(__name__)
_DEFAULT_INSECURE_SECRET = "dev-insecure-change-me-in-production"


class AuthError(ValueError):
    """Kimlik doğrulama veya yetkilendirme hatası."""


class AuthService:
    """Şirket kayıt, giriş, parola doğrulama, hız sınırlama ve token yönetimi."""

    PBKDF2_ITERATIONS = 260_000
    MAX_LOGIN_ATTEMPTS = 10
    RATE_WINDOW_SEC = 300

    def __init__(self, secret_key: str | None = None, expire_hours: int | None = None):
        self._secret_override = secret_key
        self._expire_override = expire_hours
        self._lock = threading.Lock()
        self._failed_logins: dict[str, list[float]] = {}
        self._revoked_tokens: dict[str, int] = {}  # sig -> exp
        self._warned_secret = False

    @property
    def secret_key(self) -> str:
        return self._secret_override or config.SECRET_KEY

    @property
    def expire_hours(self) -> int:
        return self._expire_override or config.TOKEN_EXPIRE_HOURS

    def clear_security_state(self) -> None:
        """Testler için hız sınırı ve iptal edilmiş token önbelleğini temizler."""
        with self._lock:
            self._failed_logins.clear()
            self._revoked_tokens.clear()

    def _check_rate_limit(self, key: str) -> None:
        now = time.time()
        with self._lock:
            hits = [t for t in self._failed_logins.get(key, []) if now - t < self.RATE_WINDOW_SEC]
            if hits:
                self._failed_logins[key] = hits
            else:
                self._failed_logins.pop(key, None)
            if len(hits) >= self.MAX_LOGIN_ATTEMPTS:
                raise AuthError("Çok fazla başarısız giriş denemesi. Lütfen birkaç dakika sonra tekrar deneyin.")

    def _record_login_failure(self, key: str) -> None:
        now = time.time()
        with self._lock:
            hits = [t for t in self._failed_logins.get(key, []) if now - t < self.RATE_WINDOW_SEC]
            hits.append(now)
            self._failed_logins[key] = hits

    def _clear_login_failures(self, key: str) -> None:
        with self._lock:
            self._failed_logins.pop(key, None)

    @classmethod
    def hash_password(cls, password: str) -> str:
        salt = secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), cls.PBKDF2_ITERATIONS)
        return f"pbkdf2_sha256${cls.PBKDF2_ITERATIONS}${salt}${dk.hex()}"

    @classmethod
    def verify_password(cls, password: str, stored_hash: str) -> bool:
        try:
            algo, iters_s, salt, digest_hex = stored_hash.split("$", 3)
            if algo != "pbkdf2_sha256":
                return False
            dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
            return hmac.compare_digest(dk.hex(), digest_hex)
        except (ValueError, TypeError):
            return False

    @staticmethod
    def _b64url_encode(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    @staticmethod
    def _b64url_decode(s: str) -> bytes:
        pad = "=" * (-len(s) % 4)
        return base64.urlsafe_b64decode(s + pad)

    def create_token(self, sirket: dict) -> str:
        if self.secret_key == _DEFAULT_INSECURE_SECRET and not self._warned_secret:
            log.warning("Varsayılan güvensiz IHALEBOT_SECRET_KEY kullanılıyor! Canlı ortamda .env içinde değiştirin.")
            self._warned_secret = True
        header = self._b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
        payload_obj = {
            "sub": sirket["id"],
            "email": sirket["eposta"],
            "role": sirket.get("rol", "company"),
            "jti": secrets.token_hex(8),
            "iat": int(time.time()),
            "exp": int(time.time()) + self.expire_hours * 3600,
        }
        payload = self._b64url_encode(json.dumps(payload_obj, separators=(",", ":")).encode())
        signing_input = f"{header}.{payload}".encode("ascii")
        sig = hmac.new(self.secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
        return f"{header}.{payload}.{self._b64url_encode(sig)}"

    def revoke_token(self, token: str) -> None:
        """Geçerli token'ı süresi dolana kadar iptal listesine ekler (çıkış işlemi)."""
        data = self.verify_token(token)
        sig = token.strip().split(".")[2]
        now = int(time.time())
        with self._lock:
            self._revoked_tokens = {k: v for k, v in self._revoked_tokens.items() if v > now}
            self._revoked_tokens[sig] = int(data.get("exp", now + 3600))

    def verify_token(self, token: str) -> dict:
        try:
            header, payload, sig = token.strip().split(".")
        except ValueError as e:
            raise AuthError("Geçersiz oturum belirteci") from e
        signing_input = f"{header}.{payload}".encode("ascii")
        expected = hmac.new(self.secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
        try:
            actual = self._b64url_decode(sig)
        except Exception as e:  # noqa: BLE001
            raise AuthError("Bozuk oturum belirteci") from e
        if not hmac.compare_digest(expected, actual):
            raise AuthError("Oturum imzası doğrulanamadı")
        with self._lock:
            if sig in self._revoked_tokens:
                raise AuthError("Oturum kapatılmış, lütfen tekrar giriş yapın")
        try:
            data = json.loads(self._b64url_decode(payload).decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            raise AuthError("Oturum içeriği okunamadı") from e
        if int(data.get("exp", 0)) < int(time.time()):
            raise AuthError("Oturum süresi doldu, lütfen tekrar giriş yapın")
        return data

    def register(self, ad: str, eposta: str, sifre: str, **profile_kwargs) -> tuple[dict, str]:
        if len(sifre or "") < 6:
            raise AuthError("Şifre en az 6 karakter olmalıdır")
        if "@" not in (eposta or ""):
            raise AuthError("Geçerli bir e-posta adresi girin")
        pw_hash = self.hash_password(sifre)
        try:
            with db.connect() as conn:
                repo = db.CompanyRepository(conn)
                sirket = repo.create(ad=ad, eposta=eposta, sifre_hash=pw_hash, **profile_kwargs)
        except sqlite3.IntegrityError as e:
            raise AuthError("Bu e-posta adresi ile kayıtlı bir şirket zaten var") from e
        return sirket, self.create_token(sirket)

    def login(self, eposta: str, sifre: str) -> tuple[dict, str]:
        key = (eposta or "").strip().lower()
        self._check_rate_limit(key)
        with db.connect() as conn:
            repo = db.CompanyRepository(conn)
            raw = repo.get_by_email(eposta, include_hash=True)
            if not raw or not self.verify_password(sifre, raw.get("sifre_hash", "")):
                self._record_login_failure(key)
                raise AuthError("E-posta veya şifre hatalı")
            if not raw.get("aktif", 1):
                raise AuthError("Bu şirket hesabı pasif durumda")
            sirket = repo.get_by_id(raw["id"])
        self._clear_login_failures(key)
        return sirket, self.create_token(sirket)

    def get_company_from_token(self, token: str) -> Optional[dict]:
        data = self.verify_token(token)
        with db.connect() as conn:
            return db.CompanyRepository(conn).get_by_id(int(data["sub"]))


auth_service = AuthService()
