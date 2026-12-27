"""A page with the day's birds for anybody who has its address: pictures, names and counts.

It shows nothing else. There is no live video, no recording, no camera status and no way into Roost from it. The
address has a random part that nobody can guess, and a new one can be made at any time.
"""
from __future__ import annotations

import html
import json
import re
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

MOST = 60


class PublicPage:
    DEFAULTS = {"on": False, "token": "", "title": "Birds at the feeder", "times": True, "recap": True}

    def __init__(self, state):
        self.state, self.db = state, state.db
        self.path = Path(state.data) / "public.json"
        self.values = dict(self.DEFAULTS)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.values = {k: saved.get(k, v) for k, v in self.DEFAULTS.items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as exc:
            print(f"roost: ignoring unreadable public.json: {exc}", flush=True)

    def save(self, data: dict, write) -> dict:
        new = dict(self.values)
        for k in ("on", "times", "recap"):
            if k in data:
                if not isinstance(data[k], bool):
                    raise ValueError(f"{k} must be true or false")
                new[k] = data[k]
        if "title" in data:
            new["title"] = re.sub(r"[\x00-\x1f]", "", str(data["title"])).strip()[:60] or self.DEFAULTS["title"]
        if new["on"] and not new["token"] or data.get("new_address") is True:
            new["token"] = secrets.token_urlsafe(16)
        write(self.path, new)
        self.values = new
        return self.describe()

    def describe(self) -> dict:
        base = str(self.state.web_address() or "").rstrip("/")
        return {**{k: v for k, v in self.values.items() if k != "token"}, "path": f"/p/{self.values['token']}" if self.values["token"] else "", "base": base}

    def allowed(self, token: str) -> bool:
        return self.values["on"] and bool(self.values["token"]) and secrets.compare_digest(token.encode(), self.values["token"].encode())

    def visits(self) -> tuple[list[dict], datetime]:
        """Today's birds, or yesterday's while there are none yet."""
        now = datetime.now(self.db.tz)
        for back in (0, 1):
            day = (now - timedelta(days=back)).replace(hour=0, minute=0, second=0, microsecond=0)
            with self.db.lock, self.db._connect() as conn:
                rows = [self.db._row(r) for r in conn.execute(
                    "SELECT * FROM visits WHERE empty = 0 AND COALESCE(species, '') != '' AND ts >= ? AND ts < ? ORDER BY ts DESC", (day.timestamp(), (day + timedelta(days=1)).timestamp()))]
            if rows:
                return rows, day
        return [], now

    def picture(self, visit_id: int) -> Path | None:
        """Only pictures that are on the page."""
        v = next((v for v in self.visits()[0] if v["id"] == visit_id and v.get("snapshot_path")), None)
        return self.state.small(Path(v["snapshot_path"]).name) if v else None

    def film(self) -> Path | None:
        path = self.state.movies.recap_file(self.visits()[1].date())
        return path if self.values["recap"] and path.is_file() else None

    def page(self) -> bytes:
        rows, day = self.visits()
        token, title = self.values["token"], html.escape(self.values["title"])
        counts: dict[str, int] = {}
        for v in rows:
            for b in [v, *v["also"]]:
                counts[b["species"]] = counts.get(b["species"], 0) + 1
        # The best picture of every kind first, then what came last.
        best: dict[str, dict] = {}
        for v in rows:
            if v.get("snapshot_path") and (v["species"] not in best or (v["favorite"], v.get("shot") or 0) > (best[v["species"]]["favorite"], best[v["species"]].get("shot") or 0)):
                best[v["species"]] = v
        first = sorted(best.values(), key=lambda v: -counts[v["species"]])
        shown = first + [v for v in rows if v.get("snapshot_path") and v not in first]
        label = "Today" if day.date() == datetime.now(self.db.tz).date() else "Yesterday"

        def card(v: dict) -> str:
            names = " + ".join(b["species"] + (f" ×{b['count']}" if b["count"] > 1 else "") for b in [v, *v["also"]])
            clock = datetime.fromtimestamp(v["ts"], self.db.tz).strftime("%I:%M %p").lstrip("0") if self.values["times"] else ""
            return f'<figure><img src="/p/{token}/{v["id"]}.jpg" alt="{html.escape(names)}" loading="lazy" width="640" height="360"><figcaption><b>{html.escape(names)}</b>{f"<span>{clock}</span>" if clock else ""}</figcaption></figure>'

        chips = "".join(f"<li>{html.escape(k)} <b>{n}</b></li>" for k, n in sorted(counts.items(), key=lambda x: -x[1]))
        film = f'<video src="/p/{token}/recap.mp4" controls playsinline preload="metadata"></video>' if self.film() else ""
        body = (f"<ul>{chips}</ul>{film}<div class=grid>{''.join(card(v) for v in shown[:MOST])}</div>" if rows else "<p class=none>No birds yet. Come back a little later.</p>")
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><meta name="color-scheme" content="light dark"><title>{title}</title>
<style>:root{{--bg:#f4f6f8;--card:#fff;--text:#1b1f24;--muted:#667080;--accent:#0b7468;--soft:#e3f8f5}}@media(prefers-color-scheme:dark){{:root{{--bg:#0d1114;--card:#171c20;--text:#eef2f5;--muted:#93a0ad;--accent:#6fe3d4;--soft:#12332f}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 -apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}}main{{max-width:1080px;margin:0 auto;padding:32px 18px 48px}}h1{{font-size:clamp(26px,5vw,38px);margin:0}}header p{{margin:4px 0 18px;color:var(--muted)}}
ul{{list-style:none;display:flex;flex-wrap:wrap;gap:8px;padding:0;margin:0 0 20px}}li{{background:var(--soft);color:var(--accent);padding:6px 12px;border-radius:99px;font-size:14px}}video{{width:100%;border-radius:18px;background:#000;display:block;margin-bottom:20px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:16px}}figure{{margin:0;background:var(--card);border-radius:18px;overflow:hidden;box-shadow:0 1px 2px rgba(0,0,0,.06),0 8px 24px rgba(0,0,0,.05)}}img{{width:100%;height:auto;aspect-ratio:16/9;object-fit:cover;display:block}}figcaption{{padding:12px 14px;display:flex;gap:10px;justify-content:space-between;align-items:baseline}}figcaption span{{color:var(--muted);font-size:14px;white-space:nowrap}}.none{{color:var(--muted)}}footer{{margin-top:32px;color:var(--muted);font-size:13px}}</style></head>
<body><main><header><h1>{title}</h1><p>{label}, {day:%B} {day.day} · {len(rows)} {'visit' if len(rows) == 1 else 'visits'}</p></header>{body}<footer>Made with Roost, a self-hosted bird camera</footer></main></body></html>""".encode()
