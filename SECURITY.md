# Security Policy

## Reporting a vulnerability

Please report security issues privately through GitHub's private vulnerability
reporting ("Report a vulnerability" on the repository's Security tab) instead of
opening a public issue. Include the affected component, version or commit, and
steps to reproduce. Do not include real credentials, tokens, or camera serials.

## Security notes for users

- **Local server authentication is off by default.** With `admin_token` empty the
  server accepts requests from anyone who can reach it. Keep it on a trusted LAN,
  or set `admin_token` (or `VICO_ADMIN_TOKEN`) and use share links for other people.
- Even without `admin_token`, writes sent by a browser from another web site are
  refused. That is not a substitute for a token: anyone on the LAN can still use Roost.
- With `admin_token` set, the web UI trades the token for a session cookie
  (`HttpOnly`, `SameSite=Strict`, 30 days). Signing out ends that session on the
  server, changing `admin_token` ends every admin session, and revoking a share link
  ends the sessions made with it. `sessions.json` stores hashes, not usable cookies.
- Browser writes must come from Roost's own address, with or without a token. Behind a
  reverse proxy, forward the original `Host` header or set `public_base_url`. Forward
  `X-Forwarded-Proto` too, so the cookie is marked `Secure` over HTTPS.
- Browsers may keep images and clips they already loaded for up to 30 days, even
  after signing out. Clear the browser's cache on shared computers.
- Set `device_token` if you want camera uploads (events, snapshots, clips) to
  require a token.
- Share links carry their token in the URL. Revoke links you no longer need with
  `POST /api/shares/<id>/revoke`.
- Do not expose the server, RTSP, or telnet directly to the internet. Use a VPN
  such as WireGuard if you need remote access.
- The zero-flash SD card option `telnet=1` starts an unauthenticated root telnet
  service on the camera. Disable it when you are done inspecting.
- The optional Dropbear SSH server is built with password authentication disabled.
  Use key-only access.
- `tools/fetch_ota.py` caches a session token in `.vicohome-token.json` with mode
  0600. Do not share or commit that file.
- Flashing modified firmware can brick a device. Keep a recovery path available.
