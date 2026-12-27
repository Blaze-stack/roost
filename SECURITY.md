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
- **Remote access** is off until you turn it on under User > Remote Access, and it
  cannot be on without a password. Use it with an outbound tunnel such as Cloudflare
  Tunnel. Do not forward a router port to Roost, and never expose RTSP or telnet.
  - The password is stored as a scrypt hash in `remote.json`. Delete that file and
    restart Roost to reset a forgotten one.
  - After 10 wrong passwords in 10 minutes, an address has to wait.
  - Camera uploads through the tunnel need `device_token` or a signed-in operator.
  - Traffic from a Cloudflare tunnel is refused while there is no password. Other
    tunnels cannot be recognised until their address is saved, so set a password first.
  - The camera's own calls under `/api/camera/` are signed with a key only it and this Roost know,
    and follow the Remote Access switch like everything else. No other address accepts anything from
    a camera without the device token. Firmware can be stored, built, downloaded and installed by
    admins only. A built firmware holds the camera's key, so do not share it.
- The zero-flash SD card option `telnet=1` starts an unauthenticated root telnet
  service on the camera. Disable it when you are done inspecting.
- The optional Dropbear SSH server is built with password authentication disabled.
  Use key-only access.
- `tools/fetch_ota.py` caches a session token in `.vicohome-token.json` with mode
  0600. Do not share or commit that file.
- Flashing modified firmware can brick a device. Keep a recovery path available.
