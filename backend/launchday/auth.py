"""Email and password accounts: scrypt password hashes and opaque session tokens (standard library only)."""
import hashlib
import hmac
import secrets

SESSION_COOKIE = "firstlaunch_session"
SESSION_DAYS = 30
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}
# Compared against when an email has no account, so a login takes the same time either way.
_UNKNOWN = "scrypt$16384$8$1$" + "00" * 16 + "$" + "00" * 32


def normalize_email(value: str) -> str | None:
    """Lower-cased address, or None when it is clearly not one. Delivery is never checked."""
    email = value.strip().lower()
    local, _, domain = email.partition("@")
    if (len(email) > 254 or not local or "." not in domain or "@" in domain
            or any(c.isspace() or ord(c) < 32 for c in email)):
        return None
    return email


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${key.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    _, n, r, p, salt, key = (stored or _UNKNOWN).split("$")
    candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    return stored is not None and hmac.compare_digest(candidate.hex(), key)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
