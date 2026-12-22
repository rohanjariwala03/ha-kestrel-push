"""Kestrel Pro: a Gumroad license key, entered in the integration's options (Configure).

Pro turns on making guest passes; passes that already exist keep working without it. Home Assistant checks the key
with Gumroad when it's entered and once a day after that. Only Gumroad saying no (refunded, disputed, key disabled)
turns Pro off; Gumroad being unreachable doesn't. Installs set up before Pro went on sale keep it, key or not.
"""

from __future__ import annotations

from datetime import UTC, datetime

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

VERIFY = "https://api.gumroad.com/v2/licenses/verify"
GUMROAD_PRODUCT_ID = "PgbBg7rL8zmqdXiKIknoWA=="  # Gumroad › Kestrel Pro › Content › License key
BUY_URL = "https://rohanjariwala.gumroad.com/l/kestrel-pro"
LAUNCH = datetime(2026, 12, 23, tzinfo=UTC)  # 1.3.0 released 2026-12-22: installs before this keep Pro
CONF_PRO_KEY = "pro_key"
PRO_OK = "pro_ok"


async def verify(hass: HomeAssistant, key: str, count: bool) -> bool | None:
    """Whether Gumroad stands behind this key; None when Gumroad couldn't be asked."""
    try:
        async with async_get_clientsession(hass).post(
            VERIFY,
            data={"product_id": GUMROAD_PRODUCT_ID, "license_key": key, "increment_uses_count": str(count).lower()},
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            if resp.status >= 500:
                return None
            got = await resp.json(content_type=None)  # an unknown key is a 404 with success: false
    except (aiohttp.ClientError, TimeoutError, ValueError):
        return None
    purchase = got.get("purchase") or {}
    return bool(got.get("success")) and not any(purchase.get(k) for k in ("refunded", "chargebacked", "disputed"))


def is_pro(entry: ConfigEntry) -> bool:
    return entry.created_at < LAUNCH or bool(entry.options.get(PRO_OK))


async def recheck(hass: HomeAssistant, entry: ConfigEntry, _now: datetime | None = None) -> None:
    """The daily check: a key Gumroad no longer stands behind stops counting."""
    key = entry.options.get(CONF_PRO_KEY)
    if key and entry.options.get(PRO_OK) and await verify(hass, key, False) is False:
        hass.config_entries.async_update_entry(entry, options={**entry.options, PRO_OK: False})
