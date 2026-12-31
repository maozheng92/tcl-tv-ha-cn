"""Constants for the TCL TV LAN media_player integration."""

from homeassistant.const import Platform

DOMAIN = "tcl_tv"
PLATFORMS = [Platform.MEDIA_PLAYER, Platform.REMOTE]

CONF_CLIENT_ID = "client_id"
CONF_MAC = "mac"
CONF_ACTIVE_MAC = "active_mac"
CONF_MODEL = "model"
CONF_SOFTWARE_VERSION = "software_version"

# Optional IR power-on (Configure): remote + learned device/command.
# Calls remote.send_command; codes listed like ir_television (Broadlink /
# Harmony / Xiaomi Home storage files). Empty options → Wake-on-LAN.
CONF_POWER_ON_REMOTE = "power_on_remote"
CONF_POWER_ON_COMMAND = "power_on_command"
CONF_POWER_ON_DEVICE = "power_on_device"

# Manual input sources: [{name, hidden, buttons, interval, 识别关键字?}].
# T-Cast has no HDMI inventory; each source is an ordered T-Cast key and/or
# button sequence (configured as type → items → repeat counts).
CONF_SOURCES = "sources"
CONF_SOURCE_NAME = "name"
CONF_SOURCE_ORDER = "source_order"

# Optional RapidOCR API (Configure): screenshot after power-on / select_source
# and match OSD text to configured source names for media_player.source.
CONF_OCR_URL = "ocr_url"
CONF_OCR_DELAY = "ocr_delay"
CONF_OCR_POWER_ON_DELAY = "ocr_power_on_delay"

# Fired by HA HomeKit TelevisionMediaPlayer when the iOS Control Center
# Remote sends a D-pad / menu key (homeassistant.components.homekit).
EVENT_HOMEKIT_TV_REMOTE_KEY_PRESSED = "homekit_tv_remote_key_pressed"

# Name the TV shows for this controller (159 handshake field 1).
CLIENT_NAME = "HomeAssistant"

RECONNECT_INTERVAL = 5.0
VOLUME_POLL_INTERVAL = 10.0
