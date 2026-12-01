"""Constants for HomePod Playback."""

DOMAIN = "homepod_playback"
SERVICE_TYPE = "_airplay._tcp.local."
PLAYING_FLAG = 0x100000
CONF_TARGET = "target"
CONF_MEMBERS = "members"
DISCOVERY_SECONDS = 5
# The playback flag is empirically observed, not an Apple-published contract.
# Ask for fresh TXT data so a silent device cannot leave a stale positive.
REFRESH_SECONDS = 60
# Allow two missed refresh replies and time for the third query to return.
STALE_SECONDS = 3 * REFRESH_SECONDS + 20
