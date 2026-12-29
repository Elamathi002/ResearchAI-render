"""Helper CLI to generate strong secrets and audit .env files for leaked/weak secrets."""

import argparse
from pathlib import Path
import re
import secrets
import sys

SECRET_PATTERNS = [
    ("OpenAI API key literal", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{24,}")),
    ("Groq API key literal", re.compile(r"gsk_[A-Za-z0-9]{20,}")),
    ("Legacy Google API key literal", re.compile(r"AQ\.Ab[A-Za-z0-9_-]{10,}|AIza[0-9A-Za-z_-]{20,}")),
    ("Stripe live secret key", re.compile(r"sk_live_[A-Za-z0-9]{16,}")),
    ("Stripe webhook secret", re.compile(r"whsec_[A-Za-z0-9]{16,}")),
]

WEAK_JWT_VALUES = {
    "",
    "change-me-in-production-researchai-jwt-secret-key",
    "replace_with_a_secure_random_secret_at_least_32_chars",
    "replace_with_64_char_random_secret",
    "your_jwt_secret_key",
}


def audit_env_file(path: Path, *, allow_placeholders: bool = False) -> list[str]:
    issues: list[str] = []
    if not path.is_file():
        return [f"File not found: {path}"]
    content = path.read_text(encoding="utf-8", errors="ignore")
    for idx, line in enumerate(content.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not allow_placeholders and stripped.startswith("JWT_SECRET_KEY="):
            value = stripped.split("=", 1)[1].strip()
            if value.lower() in WEAK_JWT_VALUES or len(value) < 32:
                issues.append(f"{path}:{idx}: JWT_SECRET_KEY is weak or a placeholder.")
        for label, pat in SECRET_PATTERNS:
            if pat.search(stripped):
                issues.append(f"{path}:{idx}: Possible hardcoded {label} detected.")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="ResearchAI secret generation and audit helper")
    parser.add_argument("--print", dest="print_secrets", action="store_true", help="Print freshly generated secrets")
    parser.add_argument("--audit", nargs="*", help="Env files to audit for weak or leaked secrets")
    args = parser.parse_args()

    if args.print_secrets:
        print(f"JWT_SECRET_KEY={secrets.token_urlsafe(48)}")
        print(f"S3_SECRET_KEY={secrets.token_urlsafe(32)}")
        print(f"POSTGRES_PASSWORD={secrets.token_urlsafe(24)}")
        return 0

    targets = [Path(p) for p in (args.audit or [".env", ".env.example", ".env.production.example"])]
    all_issues: list[str] = []
    for target in targets:
        if target.exists():
            is_template = target.name.endswith(".example")
            all_issues.extend(audit_env_file(target, allow_placeholders=is_template))
    if all_issues:
        for issue in all_issues:
            print(f"ISSUE: {issue}", file=sys.stderr)
        return 1
    print("Secret audit passed: no weak JWT secrets or hardcoded key literals detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
