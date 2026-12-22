"""Run: pip install -r requirements_test.txt, then pytest (from the repo root)."""

from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
import jwt
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components"))
from smarthome_push import apns  # noqa: E402
from smarthome_push.apns import ACTIVITY_MINUTES, Relay, activity_end, activity_start, check_key, payload  # noqa: E402


def test_payload_matches_companion_app_data() -> None:
    """The same notify `data` the app's automations send to the companion app."""
    body = payload(
        "Motion detected",
        "Outdoor 4",
        {
            "group": "motion",
            "url": "smarthome://cameras?live=outdoor",
            "actions": [{"action": "URI", "title": "Live view", "uri": "smarthome://cameras?live=outdoor"}],
            "push": {"interruption-level": "time-sensitive"},
        },
        "http://ha.local/api/camera_proxy/camera.x?authSig=y",
    )
    assert body["aps"] == {
        "alert": {"body": "Motion detected", "title": "Outdoor 4"},
        "sound": "default",
        "thread-id": "motion",
        "interruption-level": "time-sensitive",
        "category": "camera",
        "mutable-content": 1,
    }
    assert body["body"]["live"] == body["body"]["url"]
    assert payload("Hi", None, None, None) == {"aps": {"alert": {"body": "Hi"}, "sound": "default"}, "body": {}}


def test_key_check() -> None:
    """A real EC P-256 key signs; anything else is refused."""
    key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    check_key(key.decode())
    token = jwt.encode({"iss": "T"}, key, algorithm="ES256", headers={"kid": "K"})
    assert jwt.get_unverified_header(token)["kid"] == "K"
    with pytest.raises(Exception):  # noqa: B017
        check_key("not a key")


def test_snooze() -> None:
    """A tag or a group held back until its time; other alerts and expired snoozes go through."""
    from datetime import timedelta  # noqa: PLC0415

    from smarthome_push import PushData  # noqa: PLC0415

    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    push = PushData(apns=None, devices={}, store=None)
    soon, past = dt_util.utcnow() + timedelta(minutes=5), dt_util.utcnow() - timedelta(minutes=5)
    push.snoozed = {"motion": soon.isoformat(), "old_tag": past.isoformat()}
    assert push.is_snoozed("cam_tag", "motion")
    assert not push.is_snoozed("old_tag", "health")
    assert not push.is_snoozed(None, None)


def test_doorbell_live_activity() -> None:
    """Start and end bodies match DoorbellAttributes in targets/widget/_shared/Doorbell.swift."""
    start = activity_start("Someone’s at the door", "Front Door", "smarthome://cameras?live=front_door", 1000)["aps"]
    assert start["event"] == "start"
    assert start["attributes-type"] == "DoorbellAttributes"
    assert start["attributes"] == {"camera": "Front Door", "url": "smarthome://cameras?live=front_door"}
    assert start["content-state"] == {"message": "Someone’s at the door"}
    assert start["stale-date"] == 1000 + ACTIVITY_MINUTES * 60
    assert "sound" not in start["alert"]  # the doorbell's normal alert makes the sound
    end = activity_end(2000)["aps"]
    assert (end["event"], end["dismissal-date"], end["timestamp"]) == ("end", 2000, 2000)


def test_relay_passes_apples_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the relay (relay/functions/index.js) is sent, and Apple's status and reason handed back."""
    import asyncio  # noqa: PLC0415

    import httpx  # noqa: PLC0415

    sent = []
    answers = iter([httpx.Response(200, json={"reason": ""}), httpx.Response(410, json={"reason": "Unregistered"}), httpx.Response(503, text="<html>")])

    class Client:
        async def post(self, url, json, timeout):
            sent.append((url, json))
            return next(answers)

    monkeypatch.setattr(apns, "get_async_client", lambda hass: Client())
    relay = Relay(None, "https://relay")
    body = {"aps": {"alert": {"body": "Hi"}}}
    assert asyncio.run(relay.send("ab" * 32, body, "x" * 80)) == (200, "")
    assert sent[0] == ("https://relay", {"token": "ab" * 32, "body": body, "push_type": "alert", "collapse": "x" * 64})
    assert asyncio.run(relay.send("ab" * 32, body, live_activity=True)) == (410, "Unregistered")
    assert sent[1][1]["push_type"] == "liveactivity" and "collapse" not in sent[1][1]
    assert asyncio.run(relay.send("ab" * 32, body)) == (503, "")


async def test_alert_event_for_the_mac_app(hass) -> None:
    """Every alert that isn't snoozed is also fired as an event, which Kestrel for Mac shows."""
    from datetime import timedelta  # noqa: PLC0415

    from smarthome_push import PushData  # noqa: PLC0415
    from smarthome_push.const import ALERT_EVENT, DOMAIN  # noqa: PLC0415
    from smarthome_push.notify import SmartHomeNotify  # noqa: PLC0415

    from homeassistant.util import dt as dt_util  # noqa: PLC0415
    from pytest_homeassistant_custom_component.common import async_capture_events  # noqa: PLC0415

    push = hass.data[DOMAIN] = PushData(apns=None, devices={}, store=None)
    push.snoozed = {"motion": (dt_util.utcnow() + timedelta(minutes=5)).isoformat()}
    events = async_capture_events(hass, ALERT_EVENT)
    service = SmartHomeNotify()
    service.hass = hass

    await service.async_send_message("Someone's at the door", title="Doorbell", data={"url": "smarthome://cameras"})
    await service.async_send_message("Motion", title="Backyard", data={"group": "motion"})
    await hass.async_block_till_done()

    assert [e.data for e in events] == [
        {"title": "Doorbell", "message": "Someone's at the door", "url": "smarthome://cameras", "tag": None, "targets": None}
    ]
