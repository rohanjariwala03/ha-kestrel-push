# Kestrel push

Push alerts from Home Assistant to [Kestrel](https://rohanjariwala.web.app/kestrel/), the native iPhone, iPad, Apple Watch and Apple TV app for Home Assistant. Doorbell, motion and other alerts arrive like any other iPhone notification, with pictures, and the doorbell puts up a Live Activity on the Lock Screen and in the Dynamic Island.

## Install

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=rohanjariwala03&repository=ha-kestrel-push&category=integration)

1. In HACS, open ⋮ › **Custom repositories**, add `https://github.com/rohanjariwala03/ha-kestrel-push` as an **Integration**, then download **Kestrel push** and restart Home Assistant. (The button above does the first part for you.)
2. Settings › Devices & services › **Add integration** › **Kestrel push**, and choose **Kestrel relay**. There's nothing else to fill in.
3. Open Kestrel on your iPhone and allow notifications. It registers itself with Home Assistant.

Then turn alerts on from Kestrel's Cameras and Status tabs, or send your own from any automation:

```yaml
action: notify.smart_home_app
data:
  title: Garage
  message: The garage door has been open for 10 minutes.
```

Kestrel for Mac shows the same alerts as Mac notifications while it's open (in the menu bar is enough). It reads
them from Home Assistant itself, as the `smarthome_push_alert` event, so it needs Kestrel push 1.2 and a Home
Assistant admin login. Nothing goes through Apple or the relay for the Mac.

HACS tells you when there's an update. Keep it up to date along with the app, so both sides match.

## Guest passes

With Kestrel Pro, Kestrel's Settings › **Guest passes** makes a link for a cleaner, dog walker or guest. It opens a
page in any browser that works only the devices you picked (locks, garage doors and blinds, lights, switches, fans,
scenes and scripts; never thermostats, alarms or cameras) until the pass ends or you end it. The guest needs no app
and no Home Assistant login: the link is the key, and Home Assistant stores only a hash of it.

Away from home, the link needs Home Assistant to be reachable from the internet: Home Assistant Cloud, or an external
URL in Settings › System › Network.

### Kestrel Pro

Making guest passes needs a Kestrel Pro license key ($9.99, once, from
[Gumroad](https://rohanjariwala.gumroad.com/l/kestrel-pro)). Paste it in Settings › Devices & services › Kestrel push ›
**Configure**. Passes that already exist keep working without it, and Home Assistants that had Kestrel push before Pro
went on sale keep making them. Home Assistant checks the key with Gumroad when you enter it and once a day after that
(it sends only the key); if Gumroad can't be reached, nothing changes. The code is open source: Pro is on your honour.

## Privacy

Apple only accepts alerts for Kestrel signed with Kestrel's push key, so a small relay ([source](https://github.com/rohanjariwala03/smart-home/tree/main/relay)) holds that key and passes your Home Assistant's alerts on to Apple. It needs no account and stores nothing; Google Cloud, where it runs, keeps its usual request logs (time, IP address, result) for 30 days, never the alert itself. Pictures in alerts stay on your network: the alert only carries a link to them on your Home Assistant.

## Building the app yourself

Choose **My own push key** instead of the relay. On developer.apple.com, create a key with Apple Push Notifications service (Certificates, Identifiers & Profiles › Keys), then enter your Team ID, the key's ID, the contents of the `.p8` file and your bundle ID. Turn on "Development build" for apps installed from Xcode. The key stays in Home Assistant.

## License

MIT
