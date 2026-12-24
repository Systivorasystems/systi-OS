import re
from urllib.parse import urlsplit

# Many businesses share these hosts, so they never identify one business.
SHARED_DOMAINS = {"facebook.com", "instagram.com", "linkedin.com", "linktr.ee", "google.com"}
LEGAL_WORDS = {"pvt", "private", "ltd", "limited", "llc", "inc", "co"}


def domain(url: str) -> str:
    url = (url or "").strip().lower()
    if not url:
        return ""
    try:
        host = urlsplit(url if "//" in url else f"//{url}").hostname or ""
    except ValueError:
        return ""
    host = host.removeprefix("www.")
    return "" if host in SHARED_DOMAINS else host


def phone(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = "92" + digits[1:]  # local Pakistani format
    return digits if len(digits) >= 7 else ""


def name(value: str) -> str:
    words = re.sub(r"[^\w\s]", " ", (value or "").casefold()).split()
    return " ".join(w for w in words if w not in LEGAL_WORDS)
