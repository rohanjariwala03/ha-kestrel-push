"""Kestrel Pro: Gumroad's answer decides, an unreachable Gumroad changes nothing, and passes need Pro to be made."""

from datetime import UTC, datetime
from pathlib import Path
import sys

from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components"))
from smarthome_push import guests, pro  # noqa: E402

PASSES = "/api/smarthome_push/guests"
NEW = {"name": "Sam", "entities": ["light.porch"], "hours": 2}


async def test_verify(hass, aioclient_mock) -> None:
    aioclient_mock.post(pro.VERIFY, json={"success": True, "purchase": {"refunded": False}})
    assert await pro.verify(hass, "K", True) is True
    sent = aioclient_mock.mock_calls[-1][2]
    assert sent["license_key"] == "K" and sent["increment_uses_count"] == "true"

    aioclient_mock.clear_requests()
    aioclient_mock.post(pro.VERIFY, json={"success": True, "purchase": {"refunded": True}})
    assert await pro.verify(hass, "K", False) is False

    aioclient_mock.clear_requests()
    aioclient_mock.post(pro.VERIFY, status=404, json={"success": False, "message": "That license does not exist"})
    assert await pro.verify(hass, "K", False) is False

    aioclient_mock.clear_requests()
    aioclient_mock.post(pro.VERIFY, status=502, text="Bad gateway")
    assert await pro.verify(hass, "K", False) is None

    aioclient_mock.clear_requests()
    aioclient_mock.post(pro.VERIFY, exc=TimeoutError)
    assert await pro.verify(hass, "K", False) is None


async def test_recheck_only_turns_off_on_a_no(hass, aioclient_mock) -> None:
    entry = MockConfigEntry(domain="smarthome_push", options={pro.CONF_PRO_KEY: "K", pro.PRO_OK: True})
    entry.add_to_hass(hass)
    aioclient_mock.post(pro.VERIFY, exc=TimeoutError)
    await pro.recheck(hass, entry)
    assert entry.options[pro.PRO_OK] is True
    aioclient_mock.clear_requests()
    aioclient_mock.post(pro.VERIFY, json={"success": True, "purchase": {"disputed": True}})
    await pro.recheck(hass, entry)
    assert entry.options[pro.PRO_OK] is False


async def test_making_passes_needs_pro(hass, hass_client, monkeypatch) -> None:
    monkeypatch.setattr(pro, "LAUNCH", datetime(2020, 1, 1, tzinfo=UTC))  # this install came after the launch
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain="smarthome_push")
    entry.add_to_hass(hass)
    await guests.setup(hass, entry).load()
    owner = await hass_client()

    assert (await (await owner.get(PASSES)).json())["can_create"] is False
    assert (await owner.post(PASSES, json=NEW)).status == 402

    hass.config_entries.async_update_entry(entry, options={pro.CONF_PRO_KEY: "K", pro.PRO_OK: True})
    assert (await (await owner.get(PASSES)).json())["can_create"] is True
    assert (await owner.post(PASSES, json=NEW)).status == 200
