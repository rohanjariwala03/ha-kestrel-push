"""Guest passes: a link works only its own devices, only allowed actions, only until it expires or is revoked."""

from datetime import timedelta
from pathlib import Path
import sys
from urllib.parse import urlparse

from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components"))
from smarthome_push import guests  # noqa: E402

PASSES = "/api/smarthome_push/guests"


async def test_guest_pass(hass, hass_client, hass_client_no_auth) -> None:
    assert await async_setup_component(hass, "http", {})
    await guests.setup(hass, MockConfigEntry(domain="smarthome_push")).load()  # set up before Pro: grandfathered
    hass.states.async_set("light.porch", "off", {"friendly_name": "Porch <b>light</b>"})
    hass.states.async_set("lock.front", "locked")
    turned_on = async_mock_service(hass, "light", "turn_on")
    unlocked = async_mock_service(hass, "lock", "unlock")
    owner, guest = await hass_client(), await hass_client_no_auth()

    # Only domains a guest may use, and a sane length.
    assert (await owner.post(PASSES, json={"name": "Sam", "entities": ["climate.home"], "hours": 2})).status == 400
    assert (await owner.post(PASSES, json={"name": "Sam", "entities": ["light.porch"], "hours": 9999})).status == 400

    made = await (await owner.post(PASSES, json={"name": "Sam", "entities": ["light.porch"], "hours": 2})).json()
    link = urlparse(made["url"]).path
    assert "secret" not in made and made["entities"] == ["light.porch"]
    listed = await (await owner.get(PASSES)).json()
    assert [p["id"] for p in listed["passes"]] == [made["id"]]
    assert link.rsplit("/", 1)[1] not in str(hass.data[guests.KEY].passes)  # only the hash is kept

    # The guest page needs no login, and a device name can't break out of its <script>.
    page = await guest.get(link)
    assert page.status == 200
    text = await page.text()
    assert "Porch \\u003cb>light" in text and "<b>light" not in text
    states = await (await guest.get(f"{link}/states")).json()
    assert states["devices"][0]["state"] == "off"

    assert (await guest.post(f"{link}/light.porch", json={"action": "on"})).status == 200
    assert len(turned_on) == 1 and turned_on[0].data["entity_id"] == "light.porch"
    # Not on the pass, not an allowed action, not a pass at all.
    assert (await guest.post(f"{link}/lock.front", json={"action": "unlock"})).status == 403
    assert not unlocked
    assert (await guest.post(f"{link}/light.porch", json={"action": "toggle"})).status == 403
    assert (await guest.get("/api/smarthome_push/guest/not-a-pass/states")).status == 404

    # Managing passes takes a login.
    assert (await guest.get(PASSES)).status == 401

    # It ends on time...
    for p in hass.data[guests.KEY].passes.values():
        p["expires"] = (dt_util.utcnow() - timedelta(minutes=1)).isoformat()
    assert (await guest.get(f"{link}/states")).status == 404
    assert (await guest.post(f"{link}/light.porch", json={"action": "on"})).status == 404
    assert len(turned_on) == 1

    # ...or when revoked.
    other = await (await owner.post(PASSES, json={"name": "Cleaner", "entities": ["lock.front"], "hours": 4})).json()
    other_link = urlparse(other["url"]).path
    assert (await guest.post(f"{other_link}/lock.front", json={"action": "unlock"})).status == 200
    assert (await owner.delete(f"{PASSES}/{other['id']}")).status == 200
    assert (await guest.get(f"{other_link}/states")).status == 404
