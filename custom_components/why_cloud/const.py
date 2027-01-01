"""Constants for the Why Cloud integration."""

DOMAIN = "why_cloud"
DEFAULT_NAME = "Why Cloud"
MANUFACTURER = "1Control"
MODEL = "Why Cloud"

CONF_ADDRESS = "address"
CONF_AUTH_METHOD = "auth_method"
CONF_KEY = "key"
CONF_PIN = "pin"

AUTH_METHOD_PIN = "pin"
AUTH_METHOD_KEY = "key"

# The remote exposes four actions numbered 0..3 in the Android Auto app.
BUTTON_COUNT = 4

# GATT layout used by the Why Cloud / Why Evo remote.
SERVICE_UUID = "D973F2E0-B19E-11E2-9E96-0800200C9A66"
WRITE_CHAR_UUID = "D973F2E1-B19E-11E2-9E96-0800200C9A66"
NOTIFY_CHAR_UUID = "D973F2E2-B19E-11E2-9E96-0800200C9A66"

# Connection retry policy, matching the official app's BLE manager:
# wait for an advertisement, retry up to 3 times with a short delay.
ADVERTISEMENT_WAIT_TIMEOUT = 3.0
CONNECT_ATTEMPT_TIMEOUT = 8.0
CONNECT_RETRY_DELAY = 2.0
CONNECT_ATTEMPTS = 3
CONNECT_TOTAL_TIMEOUT = 20.0
RESPONSE_TIMEOUT = 10.0
