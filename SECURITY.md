# Security

**Found a problem?** Please [report it privately](https://github.com/ClientBean/clientbean/security/advisories/new), not in a public issue.

## 1. Network & Service Isolation

- One process serves the dashboard and the API on `127.0.0.1:4747`. It refuses other hostnames, which blocks DNS rebinding.
- In the cloud it also listens on `127.0.0.1` only, and is reached through an SSH tunnel.
- Reply tracking is off until you turn it on. It opens your inbox read-only and reads only sender, subject and date.
- Keys are stored in `~/.clientbean/.env`, readable only by you, and are never sent back to the browser.

## 2. Authentication & Session Management

- **First-run Admin Setup**: `POST /auth/setup` is active *only* when the `users` table has zero rows (`needs_setup: true`), avoiding hardcoded default passwords.
- **Password Hashing**: `bcrypt` salted hashing (`hash_password`, `verify_password`).
- **Session Tokens**: HS256 JWT tokens signed with `JWT_SECRET_KEY` (stored in `.env` with `0600` permissions).
- **OpenClaw Service Bridge**: Local CLI orchestration authenticates with constant-time comparison (`hmac.compare_digest`) against `OPENCLAW_BRIDGE_TOKEN` in the `X-OpenClaw-Token` header.
- **Protected Routes**: All business endpoints (`/dashboard/*`, `/campaigns/*`, `/companies/*`, `/leads/*`, `/research/*`, `/outreach/*`, `/settings/*`, `/providers/*`, `/demand/*`) require authentication via `get_current_actor`. Only `/`, `/health`, `/auth/status`, `/auth/setup` (when uninitialized), and `/auth/login` are public.

## 3. SSRF & DNS Rebinding Protections (`app/services/url_security.py`)

Website verification performs untrusted outbound HTTP fetches and is hardened against SSRF and DNS rebinding:
1. **Protocol & Port Whitelist**: Only `http://` and `https://` on ports `80` or `443` without embedded credentials (`user:pass@`).
2. **Blocked Ranges**: Rejects IPv4/IPv6 private, loopback (`127.0.0.0/8`, `::1`), link-local / Azure IMDS (`169.254.0.0/16`, `fe80::/10`), CGNAT (`100.64.0.0/10`), benchmarking (`198.18.0.0/15`), multicast, unspecified (`0.0.0.0`), IPv4-mapped IPv6 (`::ffff:127.0.0.1`), and reserved hostnames (`localhost`, `.local`, `.internal`, `metadata.google.internal`).
3. **DNS Rebinding Mitigation (`SSRFSafeNetworkBackend`)**: `resolve_and_validate_host()` validates every returned address and pins the TCP connection inside `httpcore` to the validated IP while preserving TLS SNI and hostname certificate verification.
4. **Redirect Revalidation**: `follow_redirects=False` with manual hop-by-hop redirection (max 5 hops), revalidating every `Location` destination before connecting.
5. **Streaming Byte Cap & Content-Type Check**: Enforces `text/html` / `application/xhtml+xml` and terminates streaming downloads exceeding `1,000,000` bytes.

## 4. Email & Outreach Safety Gates

- AI draft generation always saves records with `status = 'draft'`.
- OpenClaw agents have no email-approval or email-sending commands.
- Editing an already-approved draft automatically resets `status` to `'draft'` and clears `approved_at`.
- `POST /outreach/drafts/{id}/send` enforces **all** of:
  1. `confirm_send == true` in request body.
  2. `draft.status == 'approved'` and `draft.approved_at` is set.
  3. Recipient email is present and **not** in `suppression_list`.
  4. Valid SMTP or Resend provider credentials are configured in `.env`.

## 5. Additional Controls

- **SQL Injection Prevention**: Parameterized SQLAlchemy ORM queries throughout.
- **Rate Limiting**: Sliding-window rate limiters on `/auth/*` (20 req/min per IP) and `/campaigns/{id}/run|retry` (15 req/min per actor).
- **Security Headers & CORS**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and strict `CORS_ORIGINS`.
- **Audit Logging**: Authentication events, campaign lifecycle, draft edits/approvals/sends, suppression changes, and settings updates are persisted in `audit_logs`.
