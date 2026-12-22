"""Guest passes (Kestrel Pro, see pro.py): a link that works only the devices it names, until it expires.

The owner makes passes from the app (admin-only views). A guest opens the link in any browser: the page, its
states and its actions take no Home Assistant login, so the link's secret is the only key. Only its sha256 is
stored, every request checks the pass hasn't expired or been revoked, and only the pass's own entities with a
short list of actions per domain can be used.
"""

from __future__ import annotations

from datetime import timedelta
import hashlib
import json
import secrets
from typing import Any

from aiohttp import web
import voluptuous as vol

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import pro
from .const import DOMAIN

# What a guest may do, per domain: action -> service. Thermostats, alarms and cameras are left out on purpose.
ACTIONS: dict[str, dict[str, str]] = {
    "light": {"on": "turn_on", "off": "turn_off"},
    "switch": {"on": "turn_on", "off": "turn_off"},
    "fan": {"on": "turn_on", "off": "turn_off"},
    "input_boolean": {"on": "turn_on", "off": "turn_off"},
    "lock": {"lock": "lock", "unlock": "unlock"},
    "cover": {"open": "open_cover", "close": "close_cover", "stop": "stop_cover"},
    "scene": {"run": "turn_on"},
    "script": {"run": "turn_on"},
}
MAX_HOURS = 24 * 30
NEW_PASS = vol.Schema(
    {
        vol.Required("name"): vol.All(str, vol.Length(1, 40)),
        vol.Required("entities"): vol.All([vol.Match(r"^(%s)\.[a-z0-9_]+$" % "|".join(ACTIONS))], vol.Length(1, 50)),
        vol.Required("hours"): vol.All(vol.Coerce(float), vol.Range(0.5, MAX_HOURS)),
    }
)

KEY = f"{DOMAIN}_guests"
GuestStore = dict[str, dict[str, Any]]  # sha256(secret) -> {id, name, entities, expires, created}


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class Guests:
    """The passes, kept in .storage, with expired ones dropped on load and when listed."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.store: Store[GuestStore] = Store(hass, 1, f"{DOMAIN}.guests")
        self.passes: GuestStore = {}

    async def load(self) -> None:
        self.passes = await self.store.async_load() or {}
        self.prune()

    def prune(self) -> None:
        now = dt_util.utcnow().isoformat()
        gone = [h for h, p in self.passes.items() if p["expires"] <= now]
        for h in gone:
            del self.passes[h]
        if gone:
            self.save()

    def save(self) -> None:
        self.store.async_delay_save(lambda: self.passes, 1)

    def find(self, secret: str) -> dict[str, Any] | None:
        """The live pass for this link's secret, if any."""
        found = self.passes.get(_hash(secret))
        return found if found and found["expires"] > dt_util.utcnow().isoformat() else None


def setup(hass: HomeAssistant, entry: ConfigEntry) -> Guests:
    guests = hass.data[KEY] = Guests(hass, entry)
    for view in (PassesView, PassView, GuestPageView, GuestStatesView, GuestActionView):
        hass.http.register_view(view())
    return guests


def _guests(request: web.Request) -> Guests | None:
    return request.app["hass"].data.get(KEY)


def _public(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p[k] for k in ("id", "name", "entities", "expires", "created")}


class PassesView(HomeAssistantView):
    """GET: the passes. POST {name, entities, hours}: a new pass, with its link (shown once)."""

    url = "/api/smarthome_push/guests"
    name = "api:smarthome_push:guests"

    async def get(self, request: web.Request) -> web.Response:
        if not request["hass_user"].is_admin:
            return self.json_message("Only an administrator can manage guest passes", 403)
        guests = _guests(request)
        if guests is None:
            return self.json_message("Kestrel push is not set up", 503)
        guests.prune()
        return self.json({"passes": [_public(p) for p in guests.passes.values()], "can_create": pro.is_pro(guests.entry)})

    async def post(self, request: web.Request) -> web.Response:
        if not request["hass_user"].is_admin:
            return self.json_message("Only an administrator can manage guest passes", 403)
        guests = _guests(request)
        if guests is None:
            return self.json_message("Kestrel push is not set up", 503)
        if not pro.is_pro(guests.entry):
            return self.json_message("Making guest passes needs Kestrel Pro", 402)
        try:
            body = NEW_PASS(await request.json())
        except (ValueError, vol.Invalid) as err:
            return self.json_message(f"Expected {{name, entities, hours}}: {err}", 400)
        secret = secrets.token_urlsafe(24)
        now = dt_util.utcnow()
        made = {
            "id": secrets.token_hex(6),
            "name": body["name"],
            "entities": body["entities"],
            "created": now.isoformat(),
            "expires": (now + timedelta(hours=body["hours"])).isoformat(),
        }
        guests.passes[_hash(secret)] = made
        guests.save()
        return self.json({**_public(made), **_link(request.app["hass"], f"/api/smarthome_push/guest/{secret}")})


def _link(hass: HomeAssistant, path: str) -> dict[str, Any]:
    """The pass's link: on the address that works away from home (Nabu Casa or the external URL) if there is one."""
    try:
        return {"url": get_url(hass, allow_internal=False) + path, "home_only": False}
    except NoURLAvailableError:
        pass
    try:
        return {"url": get_url(hass) + path, "home_only": True}
    except NoURLAvailableError:
        return {"url": path, "home_only": True}


class PassView(HomeAssistantView):
    """DELETE: revoke a pass; its link stops working at once."""

    url = "/api/smarthome_push/guests/{pass_id}"
    name = "api:smarthome_push:guest_pass"

    async def delete(self, request: web.Request, pass_id: str) -> web.Response:
        if not request["hass_user"].is_admin:
            return self.json_message("Only an administrator can manage guest passes", 403)
        guests = _guests(request)
        if guests is None:
            return self.json_message("Kestrel push is not set up", 503)
        for h, p in list(guests.passes.items()):
            if p["id"] == pass_id:
                del guests.passes[h]
                guests.save()
                return self.json({"revoked": True})
        return self.json_message("No such pass", 404)


def _states(hass: HomeAssistant, p: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for entity_id in p["entities"]:
        state = hass.states.get(entity_id)
        out.append(
            {
                "entity_id": entity_id,
                "name": state.attributes.get("friendly_name", entity_id) if state else entity_id,
                "state": state.state if state else "unavailable",
                "actions": list(ACTIONS[entity_id.split(".")[0]]),
            }
        )
    return out


class GuestStatesView(HomeAssistantView):
    """The pass's devices and their states, for the guest page."""

    url = "/api/smarthome_push/guest/{secret}/states"
    name = "api:smarthome_push:guest_states"
    requires_auth = False

    async def get(self, request: web.Request, secret: str) -> web.Response:
        guests = _guests(request)
        p = guests.find(secret) if guests else None
        if p is None:
            return self.json_message("This guest pass has expired or was revoked", 404)
        return self.json({"name": p["name"], "expires": p["expires"], "devices": _states(request.app["hass"], p)})


class GuestActionView(HomeAssistantView):
    """POST {action}: one allowed action on one of the pass's devices."""

    url = "/api/smarthome_push/guest/{secret}/{entity_id}"
    name = "api:smarthome_push:guest_action"
    requires_auth = False

    async def post(self, request: web.Request, secret: str, entity_id: str) -> web.Response:
        guests = _guests(request)
        p = guests.find(secret) if guests else None
        if p is None:
            return self.json_message("This guest pass has expired or was revoked", 404)
        if entity_id not in p["entities"]:
            return self.json_message("Not on this pass", 403)
        try:
            action = str((await request.json())["action"])
        except (ValueError, KeyError, TypeError):
            return self.json_message("Expected {action}", 400)
        domain = entity_id.split(".")[0]
        service = ACTIONS[domain].get(action)
        if service is None:
            return self.json_message("Not allowed", 403)
        hass: HomeAssistant = request.app["hass"]
        await hass.services.async_call(
            domain, service, {"entity_id": entity_id}, blocking=True, context=Context()
        )
        return self.json({"done": True})


class GuestPageView(HomeAssistantView):
    """The page a guest opens: the pass's devices, with buttons, refreshed every few seconds."""

    url = "/api/smarthome_push/guest/{secret}"
    name = "api:smarthome_push:guest_page"
    requires_auth = False

    async def get(self, request: web.Request, secret: str) -> web.Response:
        guests = _guests(request)
        p = guests.find(secret) if guests else None
        if p is None:
            return web.Response(text=PAGE.replace("__DATA__", "null"), content_type="text/html", status=404)
        data = {"name": p["name"], "expires": p["expires"], "devices": _states(request.app["hass"], p)}
        # The JSON sits in a <script> block: escape "<" so a device name can't close it.
        page = PAGE.replace("__DATA__", json.dumps(data).replace("<", "\\u003c"))
        return web.Response(
            text=page,
            content_type="text/html",
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"},
        )


LABELS = {"on": "Turn on", "off": "Turn off", "lock": "Lock", "unlock": "Unlock", "open": "Open", "close": "Close", "stop": "Stop", "run": "Run"}

PAGE = (
    """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Guest pass</title>
<style>
:root{color-scheme:light dark;--bg:#f2f2f7;--card:#fff;--dim:#6c6c70;--gold:#e8b44a}
@media(prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--dim:#8e8e93}}
body{margin:0;font:16px/1.4 system-ui,-apple-system,sans-serif;background:var(--bg)}
main{max-width:520px;margin:0 auto;padding:24px 16px}
h1{font-size:28px;margin:0 0 4px}.dim{color:var(--dim);font-size:14px}
.card{background:var(--card);border-radius:14px;padding:14px 16px;margin-top:12px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.name{flex:1;min-width:140px;font-weight:600}.state{display:block;font-weight:400;color:var(--dim);font-size:14px}
button{font:inherit;font-size:15px;border:0;border-radius:999px;padding:8px 14px;background:var(--bg);color:inherit}
button.on{background:var(--gold);color:#2a1a11;font-weight:600}button:disabled{opacity:.5}
footer{margin-top:24px;font-size:13px;color:var(--dim)}
</style></head><body><main id="app"></main>
<script>
const LABELS = """
    + json.dumps(LABELS)
    + """;
const CURRENT = {on: "on", off: "off", locked: "lock", unlocked: "unlock", open: "open", closed: "close"}; // state -> its button
let data = __DATA__;
const el = (tag, props, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
function render() {
  const app = document.getElementById("app");
  app.replaceChildren();
  if (!data) { app.append(el("h1", {textContent: "This guest pass has ended"}), el("p", {className: "dim", textContent: "Ask your host for a new link."})); return; }
  const until = new Date(data.expires).toLocaleString([], {weekday: "short", hour: "numeric", minute: "2-digit"});
  app.append(el("h1", {textContent: "Hi " + data.name}), el("div", {className: "dim", textContent: "Your pass works until " + until + "."}));
  for (const d of data.devices) {
    const name = el("div", {className: "name", textContent: d.name}, el("span", {className: "state", textContent: d.state}));
    const card = el("div", {className: "card"}, name);
    for (const a of d.actions) {
      const b = el("button", {textContent: LABELS[a] || a, className: CURRENT[d.state] === a ? "on" : ""});
      b.onclick = async () => {
        b.disabled = true;
        const r = await fetch(location.pathname + "/" + d.entity_id, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({action: a})}).catch(() => null);
        if (!r || !r.ok) alert(r && r.status === 404 ? "This guest pass has ended." : "That didn't work. Try again.");
        await refresh();
      };
      card.append(b);
    }
    app.append(card);
  }
  app.append(el("footer", {textContent: "Shared with Kestrel. This page only works the devices above."}));
}
async function refresh() {
  const r = await fetch(location.pathname + "/states", {cache: "no-store"}).catch(() => null);
  if (r && r.status === 404) data = null; else if (r && r.ok) data = await r.json();
  render();
}
render();
setInterval(refresh, 5000);
</script></body></html>"""
)
