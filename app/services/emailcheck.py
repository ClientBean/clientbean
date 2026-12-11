"""Spots addresses that cannot receive email. It cannot prove a mailbox exists, only that its domain takes mail."""
import threading

import dns.exception
import dns.resolver
from email_validator import EmailNotValidError, validate_email

_TYPOS = {"gmial.com": "gmail.com", "gmai.com": "gmail.com", "gmail.co": "gmail.com", "gamil.com": "gmail.com",
          "hotnail.com": "hotmail.com", "hotmial.com": "hotmail.com", "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com",
          "outlok.com": "outlook.com", "outloook.com": "outlook.com"}
_cache: dict[str, dict] = {}
_lock = threading.Lock()


def _domain(domain: str) -> dict:
    resolver = dns.resolver.Resolver()
    resolver.lifetime = 4.0
    try:
        hosts = [str(r.exchange).rstrip(".") for r in resolver.resolve(domain, "MX")]
        if not any(hosts):  # a lone "." is how a domain says it takes no mail
            return {"status": "bad", "reason": f"{domain} does not accept email"}
        return {"status": "good", "reason": f"{domain} accepts email"}
    except dns.resolver.NXDOMAIN:
        return {"status": "bad", "reason": f"{domain} does not exist"}
    except dns.resolver.NoAnswer:
        for kind in ("A", "AAAA"):  # mail may fall back to the domain's own server
            try:
                resolver.resolve(domain, kind)
                return {"status": "risky", "reason": f"{domain} has no mail server listed"}
            except dns.resolver.NoAnswer:
                continue
            except dns.exception.DNSException:
                return {"status": "unknown", "reason": "Could not check it right now"}
        return {"status": "bad", "reason": f"{domain} cannot receive email"}
    except Exception:
        return {"status": "unknown", "reason": "Could not check it right now"}


def check(email: str) -> dict:
    try:
        valid = validate_email((email or "").strip(), check_deliverability=False)
    except EmailNotValidError:
        return {"status": "bad", "reason": "This is not a complete email address"}
    domain = valid.ascii_domain.lower()
    if domain in _TYPOS:
        return {"status": "bad", "reason": f"Did you mean {valid.local_part}@{_TYPOS[domain]}?"}
    with _lock:
        if domain in _cache:
            return _cache[domain]
    result = _domain(domain)
    if result["status"] != "unknown":
        with _lock:
            if len(_cache) > 5000:
                _cache.clear()
            _cache[domain] = result
    return result
