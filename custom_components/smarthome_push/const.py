"""Constants for Kestrel push."""

DOMAIN = "smarthome_push"
# Fired for every alert that isn't snoozed; Kestrel for Mac shows it.
ALERT_EVENT = f"{DOMAIN}_alert"
CONF_TEAM_ID = "team_id"
CONF_KEY_ID = "key_id"
CONF_KEY = "key"
CONF_BUNDLE_ID = "bundle_id"
CONF_SANDBOX = "sandbox"
DEFAULT_BUNDLE_ID = "com.rohanjariwala.kestrel"
CONF_RELAY = "relay"
# Kestrel's push relay (relay/ in github.com/rohanjariwala03/smart-home): holds Kestrel's push key, so no Apple developer account is needed.
RELAY_URL = "https://us-central1-kestrel-6cc42.cloudfunctions.net/push"
