"""TV as a media_player: power, volume, mute, HDMI sources, and apps."""
from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    BrowseMedia,
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.components.media_player.errors import BrowseError
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import TclTvConfigEntry
from .const import EVENT_HOMEKIT_TV_REMOTE_KEY_PRESSED
from .entity import TclTvEntity, tv_errors
from .hub import TclTvHub
from .protocol import KEYS, TclTvError, TvApp, resolve_app_package, resolve_key
from .sources import resolve_reported_source


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TclTvConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([TclTvMediaPlayer(entry.runtime_data, entry, "media_player")])


class TclTvMediaPlayer(TclTvEntity, RestoreEntity, MediaPlayerEntity):
    """Power state is "the control session is up"; there is no other signal.

    Input sources are user-defined HDMI / AV names. Installed apps live in
    Media Browser (and ``play_media`` with type ``app``), matching Sony Bravia.
    """

    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_source: str | None = None
    _attr_source_list: list[str] | None = None
    # Static flags: HomeKit rebuilds the TV accessory (and resets Home.app
    # names) whenever supported_features or source_list changes.
    # Same mask as official braviatv. HomeKit snapshots it at pairing.
    _attr_supported_features = (
        MediaPlayerEntityFeature.PAUSE
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.PREVIOUS_TRACK
        | MediaPlayerEntityFeature.NEXT_TRACK
        | MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.PLAY
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.PLAY_MEDIA
        | MediaPlayerEntityFeature.BROWSE_MEDIA
    )

    def __init__(self, hub: TclTvHub, entry: TclTvConfigEntry, key: str) -> None:
        super().__init__(hub, entry, key)
        self._apply_hub_source()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.hub.media_player_entity_id = self.entity_id
        last = await self.async_get_last_state()
        if last is not None and not self.hub.selected_source:
            restored = last.attributes.get("source")
            if isinstance(restored, str) and restored.strip():
                self.hub.selected_source = restored.strip()
        self._apply_hub_source()
        self.async_on_remove(
            self.hass.bus.async_listen(
                EVENT_HOMEKIT_TV_REMOTE_KEY_PRESSED,
                self._async_homekit_tv_remote_key,
            )
        )

    @callback
    def _async_hub_updated(self) -> None:
        self._apply_hub_source()
        self.async_write_ha_state()

    def _apply_hub_source(self) -> None:
        # Sony Bravia: source is always a title from source_list. HomeKit TV
        # only moves Active Identifier when attributes.source is in source_list.
        names = list(self.hub.visible_source_names)
        if self._attr_source_list != names:
            self._attr_source_list = names
        self._attr_source = resolve_reported_source(self.hub.selected_source, names)

    @property
    def source(self) -> str | None:
        return self._attr_source

    @property
    def source_list(self) -> list[str] | None:
        return self._attr_source_list

    @property
    def state(self) -> MediaPlayerState | None:
        if not self.hub.probed:
            return MediaPlayerState.OFF
        return MediaPlayerState.ON if self.hub.connected else MediaPlayerState.OFF

    @property
    def volume_level(self) -> float | None:
        if not self.hub.connected or self.hub.volume is None:
            return None
        return self.hub.volume / 100

    @property
    def is_volume_muted(self) -> bool | None:
        if not self.hub.connected:
            return None
        return self.hub.muted

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = self.hub.info
        attrs: dict[str, Any] = {}
        # HA strips media_player.source while state is off. HomeKit reads
        # attributes.source, so keep the canonical source_list name here.
        if self._attr_source:
            attrs["source"] = self._attr_source
        if info is not None:
            attrs["tcl_model"] = info.model
            attrs["tcl_app_version"] = info.app_version
            attrs["tcl_software_version"] = info.software_version
        if self.hub.apps:
            attrs["tcl_apps"] = [
                {"name": app.name, "package": app.package} for app in self.hub.apps
            ]
        if self.hub.power_on_remote and self.hub.power_on_command:
            attrs["power_on_remote"] = self.hub.power_on_remote
            attrs["power_on_command"] = self.hub.power_on_command
            if self.hub.power_on_device:
                attrs["power_on_device"] = self.hub.power_on_device
        if self.hub.ocr_url:
            attrs["source_ocr"] = list(self.hub.ocr_texts)
        return attrs

    async def async_turn_on(self) -> None:
        await self.hub.async_turn_on()

    async def async_turn_off(self) -> None:
        with tv_errors():
            await self.hub.async_turn_off()

    async def async_set_volume_level(self, volume: float) -> None:
        with tv_errors():
            await self.hub.require_client().set_volume(round(volume * 100))
            await self.hub.async_refresh_volume()

    async def async_volume_up(self) -> None:
        await self._volume_key("volume_up")

    async def async_volume_down(self) -> None:
        await self._volume_key("volume_down")

    async def async_mute_volume(self, mute: bool) -> None:
        with tv_errors():
            await self.hub.async_set_mute(mute)

    async def async_media_play(self) -> None:
        await self._send_named_key("play")

    async def async_media_pause(self) -> None:
        await self._send_named_key("pause")

    async def async_media_play_pause(self) -> None:
        await self._send_named_key("play_pause")

    async def async_media_stop(self) -> None:
        await self._send_named_key("stop")

    async def async_media_next_track(self) -> None:
        await self._send_named_key("next_track")

    async def async_media_previous_track(self) -> None:
        await self._send_named_key("previous_track")

    async def _volume_key(self, key: str) -> None:
        with tv_errors():
            await self.hub.require_client().send_key(KEYS[key])
            await self.hub.async_refresh_volume()

    async def _send_named_key(self, name: str) -> None:
        code = resolve_key(name)
        if code is None:
            return
        with tv_errors():
            await self.hub.require_client().send_key(code)

    async def _async_homekit_tv_remote_key(self, event: Event) -> None:
        """Map iOS Control Center Remote D-pad keys onto T-Cast 149 codes."""
        data = event.data or {}
        allowed = {self.entity_id, self.hub.remote_entity_id}
        allowed.discard(None)
        if data.get("entity_id") not in allowed:
            return
        key_name = data.get("key_name")
        if not isinstance(key_name, str):
            return
        code = resolve_key(key_name)
        if code is None:
            return
        try:
            await self.hub.require_client().send_key(code)
        except TclTvError:
            return

    async def async_select_source(self, source: str) -> None:
        names = list(self.source_list or [])
        if source not in names:
            raise ServiceValidationError(
                f"Unknown source {source!r}; choose one of: {', '.join(names) or '(none)'}"
            )
        await self.hub.async_press_source_buttons(source)

    async def async_play_media(
        self, media_type: str, media_id: str, **kwargs: Any
    ) -> None:
        if media_type not in (MediaType.APP, "app", MediaType.APPS, "apps"):
            raise ServiceValidationError(
                f"Unsupported media type {media_type!r}; use app"
            )
        package = resolve_app_package(self.hub.apps, media_id)
        if package is None:
            raise ServiceValidationError(
                f"Unknown app {media_id!r}; browse Applications on this media player"
            )
        with tv_errors():
            await self.hub.require_client().launch_app(package)

    async def async_browse_media(
        self,
        media_content_type: str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        if (
            (media_content_type is None and media_content_id is None)
            or media_content_id in ("", "apps")
            or media_content_type in (MediaType.APPS, "apps")
        ):
            return BrowseMedia(
                title="Applications",
                media_class=MediaClass.APP,
                media_content_id="apps",
                media_content_type=MediaType.APPS,
                can_play=False,
                can_expand=True,
                children=[_app_item(app) for app in self.hub.apps],
                children_media_class=MediaClass.APP,
            )
        raise BrowseError("Media not found")


def _app_item(app: TvApp) -> BrowseMedia:
    thumbnail = app.icon if app.icon.startswith("http") else None
    return BrowseMedia(
        title=app.name,
        media_class=MediaClass.APP,
        media_content_id=app.package,
        media_content_type=MediaType.APP,
        can_play=True,
        can_expand=False,
        thumbnail=thumbnail,
    )
