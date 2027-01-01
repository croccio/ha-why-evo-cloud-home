"""Constants for the Why Cloud integration."""

DOMAIN = "why_cloud"
DEFAULT_NAME = "Why Cloud"
MANUFACTURER = "1Control"
MODEL = "Why Cloud"

CONF_ADDRESS = "address"
CONF_AUTH_METHOD = "auth_method"
CONF_KEY = "key"
CONF_ALWAYS_CONNECTED = "always_connected"
CONF_PIN = "pin"

AUTH_METHOD_PIN = "pin"
AUTH_METHOD_KEY = "key"

# The remote exposes four actions numbered 0..3 in the Android Auto app.
BUTTON_COUNT = 4

# GATT layout used by the Why Cloud / Why Evo remote.
SERVICE_UUID = "D973F2E0-B19E-11E2-9E96-0800200C9A66"
WRITE_CHAR_UUID = "D973F2E1-B19E-11E2-9E96-0800200C9A66"
NOTIFY_CHAR_UUID = "D973F2E2-B19E-11E2-9E96-0800200C9A66"

CONNECT_TIMEOUT = 20.0
RESPONSE_TIMEOUT = 10.0
