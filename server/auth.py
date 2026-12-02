"""SQLite-backed user registration, password hashing, and HMAC session tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

NICKNAME_MIN_LEN = 2
NICKNAME_MAX_LEN = 24
PASSWORD_MIN_LEN = 6
PASSWORD_MAX_LEN = 128
DEFAULT_TOKEN_TTL_SECONDS = 30 * 24 * 3600


@dataclass(frozen=True)
class UserRecord:
    """Registered user stored in SQLite."""

    id: int
    nickname: str
    created_at: int


def validate_nickname(raw: str) -> tuple[bool, str | None, str]:
    """Validate and normalize a nickname. Returns (ok, error_message, cleaned)."""
    clean = raw.strip()
    if len(clean) < NICKNAME_MIN_LEN or len(clean) > NICKNAME_MAX_LEN:
        return (
            False,
            f"Il nickname deve avere tra {NICKNAME_MIN_LEN} e {NICKNAME_MAX_LEN} caratteri.",
            clean,
        )
    if not all(ch.isprintable() for ch in clean):
        return False, "Il nickname contiene caratteri non validi.", clean
    return True, None, clean


def validate_password(password: str) -> tuple[bool, str | None]:
    """Validate password length constraints."""
    if len(password) < PASSWORD_MIN_LEN:
        return False, f"La password deve avere almeno {PASSWORD_MIN_LEN} caratteri."
    if len(password) > PASSWORD_MAX_LEN:
        return False, f"La password non può superare {PASSWORD_MAX_LEN} caratteri."
    return True, None


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, hash_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return hmac.compare_digest(actual, expected)


class UserStore:
    """Manages registered users in a local SQLite database."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nickname TEXT NOT NULL,
                    nickname_lower TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """
            )

    def is_nickname_registered(self, nickname: str) -> bool:
        """Return True if nickname (case-insensitive) belongs to a registered user."""
        clean = nickname.strip().lower()
        if not clean:
            return False
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM users WHERE nickname_lower = ?",
                (clean,),
            ).fetchone()
        return row is not None

    def register(self, nickname: str, password: str) -> tuple[bool, str | None, UserRecord | None]:
        """Register a new user account. Returns (ok, error_message, UserRecord)."""
        ok_nick, nick_err, clean = validate_nickname(nickname)
        if not ok_nick:
            return False, nick_err, None

        ok_pwd, pwd_err = validate_password(password)
        if not ok_pwd:
            return False, pwd_err, None

        now = int(time.time())
        pwd_hash = _hash_password(password)
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO users (nickname, nickname_lower, password_hash, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (clean, clean.lower(), pwd_hash, now),
                )
                user_id = int(cur.lastrowid)
        except sqlite3.IntegrityError:
            return False, "Questo nickname è già registrato.", None

        return True, None, UserRecord(id=user_id, nickname=clean, created_at=now)

    def authenticate(self, nickname: str, password: str) -> tuple[bool, str | None, UserRecord | None]:
        """Verify credentials and return the UserRecord with canonical nickname casing."""
        clean = nickname.strip()
        if not clean or not password:
            return False, "Inserisci nickname e password.", None

        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, nickname, password_hash, created_at FROM users WHERE nickname_lower = ?",
                (clean.lower(),),
            ).fetchone()

        if row is None or not _verify_password(password, row["password_hash"]):
            return False, "Nickname o password non validi.", None

        return (
            True,
            None,
            UserRecord(id=int(row["id"]), nickname=str(row["nickname"]), created_at=int(row["created_at"])),
        )

    def get_user_by_id(self, user_id: int) -> UserRecord | None:
        """Fetch a registered user by primary key."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, nickname, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return UserRecord(id=int(row["id"]), nickname=str(row["nickname"]), created_at=int(row["created_at"]))


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


class TokenManager:
    """Signs and verifies HMAC-SHA256 session tokens."""

    def __init__(self, secret_path: Path, env_secret: str | None = None) -> None:
        if env_secret:
            self._secret = env_secret.encode("utf-8")
        else:
            path = Path(secret_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                raw = path.read_text(encoding="utf-8").strip()
            else:
                raw = secrets.token_hex(32)
                path.write_text(raw, encoding="utf-8")
            self._secret = raw.encode("utf-8")

    def create_token(
        self,
        user_id: int,
        nickname: str,
        ttl_seconds: int = DEFAULT_TOKEN_TTL_SECONDS,
    ) -> str:
        payload = {"uid": user_id, "nick": nickname, "exp": int(time.time()) + ttl_seconds}
        payload_b64 = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        sig = hmac.new(self._secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
        return f"{payload_b64}.{_b64u_encode(sig)}"

    def verify_token(self, token: str) -> tuple[int, str] | None:
        """Verify token signature and expiration. Returns (user_id, nickname) or None."""
        if not token or "." not in token:
            return None
        try:
            payload_b64, sig_b64 = token.split(".", 1)
            expected_sig = hmac.new(self._secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
            actual_sig = _b64u_decode(sig_b64)
            if not hmac.compare_digest(expected_sig, actual_sig):
                return None
            payload = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
            if int(payload.get("exp", 0)) <= int(time.time()):
                return None
            return int(payload["uid"]), str(payload["nick"])
        except Exception:
            return None
