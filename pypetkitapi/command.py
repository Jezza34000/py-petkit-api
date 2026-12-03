"""Command module for PyPetkit"""

from collections.abc import Callable
from dataclasses import dataclass, field
import datetime as dt
from enum import IntEnum, StrEnum
import json
from typing import Any

from pypetkitapi.const import (
    ALL_DEVICES,
    COZY,
    D3,
    D4H,
    D4S,
    D4SH,
    DEVICES_FEEDER,
    DUAL_HOPPER_DEVICES,
    FEEDER,
    FEEDER_MINI,
    FEEDER_TYPE_IDS,
    K2,
    K3,
    MANUAL_FEED_DEFAULT_VALID_VALUES,
    MANUAL_FEED_VALID_VALUES,
    NO_PET_ID,
    PET,
    T3,
    T4,
    T5,
    T6,
    T7,
    TEMP_CAMERA_TYPES,
    W7H,
    PetkitEndpoint,
)


class DeviceCommand(StrEnum):
    """Device Command"""

    POWER = "power_device"
    CONTROL_DEVICE = "control_device"
    UPDATE_SETTING = "update_setting"
    OPEN_CAMERA = "open_camera"
    MATCH_PET = "match_pet"


class FountainCommand(StrEnum):
    """Device Command"""

    CONTROL_DEVICE = "control_device"
    RESET_FILTER = "reset_filter"


class FeederCommand(StrEnum):
    """Specific Feeder Command"""

    CALL_PET = "call_pet"
    CALIBRATION = "food_reset"
    MANUAL_FEED = "manual_feed"
    MANUAL_FEED_DUAL = "manual_feed_dual"
    CANCEL_MANUAL_FEED = "cancelRealtimeFeed"
    FOOD_REPLENISHED = "food_replenished"
    RESET_DESICCANT = "desiccant_reset"
    REMOVE_DAILY_FEED = "remove_daily_feed"
    RESTORE_DAILY_FEED = "restore_daily_feed"
    SAVE_FEED = "save_feed"
    SUSPEND_FEED = "suspend_feed"
    RESTORE_FEED = "restore_feed"
    SAVE_REPEATS = "save_repeats"
    SET_PLAN_REPEATS = "set_plan_repeats"
    PLAY_SOUND = "play_sound"


class LitterCommand(StrEnum):
    """Specific LitterCommand"""

    RESET_N50_DEODORIZER = "reset_deodorizer"
    # T5/T6 N60 does not have this command, must use control_device
    RESET_N60_DEODORIZER = (
        "reset_n60_deodorizer"  # T6/T7 purificationReset (T5 uses control_device)
    )


class PetCommand(StrEnum):
    """Specific PetCommand"""

    UPDATE_USAGE_RECORD = "update_usage_record"
    UPDATE_DETECT_RECORD = "update_detect_record"
    PET_UPDATE_SETTING = "pet_update_setting"


class LBCommand(IntEnum):
    """LitterBoxCommand"""

    CLEANING = 0
    DUMPING = 1
    ODOR_REMOVAL = 2  # For T4=K3 spray, for T5/T6=N60 fan
    RESETTING = 3
    LEVELING = 4
    CALIBRATING = 5
    RESET_DEODOR = 6
    LIGHT = 7
    RESET_N50_DEODOR = 8
    MAINTENANCE = 9
    RESET_N60_DEODOR = 10


class PurMode(IntEnum):
    """Purifier working mode"""

    AUTO_MODE = 0
    SILENT_MODE = 1
    STANDARD_MODE = 2
    STRONG_MODE = 3


class DeviceAction(StrEnum):
    """Device action for LitterBox and Purifier"""

    # LitterBox only
    CONTINUE = "continue_action"
    END = "end_action"
    START = "start_action"
    STOP = "stop_action"
    # Purifier K2 only
    MODE = "mode_action"
    # All devices
    POWER = "power_action"


class FountainAction(StrEnum):
    """Actions specific to BLE fountains.
    These actions are executed over BLE relay through the cloud.
    """

    MODE_NORMAL = "Normal"
    MODE_SMART = "Smart"
    MODE_STANDARD = "Standard"
    MODE_INTERMITTENT = "Intermittent"
    PAUSE = "Pause"
    CONTINUE = "Continue"
    POWER_OFF = "Power Off"
    POWER_ON = "Power On"
    RESET_FILTER = "Reset Filter"
    DO_NOT_DISTURB = "Do Not Disturb"
    DO_NOT_DISTURB_OFF = "Do Not Disturb Off"
    LIGHT_LOW = "Light Low"
    LIGHT_MEDIUM = "Light Medium"
    LIGHT_HIGH = "Light High"
    LIGHT_ON = "Light On"
    LIGHT_OFF = "Light Off"


class FountainActionWIFI(IntEnum):
    """Actions specific to WIFI fountains.
    These actions are executed over the cloud.
    Apply only for W7H
    """

    DRAIN_AND_FLUSH = 1
    REFILL = 2
    DRAIN = 3
    DEEP_CLEAN = 4


FOUNTAIN_COMMAND = {
    FountainAction.PAUSE: [220, 1, 3, 0, 1, 0, 2],
    FountainAction.CONTINUE: [220, 1, 3, 0, 1, 1, 2],
    FountainAction.RESET_FILTER: [222, 1, 0, 0],
    FountainAction.POWER_OFF: [220, 1, 3, 0, 0, 1, 1],
    FountainAction.POWER_ON: [220, 1, 3, 0, 1, 1, 1],
    FountainAction.MODE_NORMAL: [220, 1, 3, 0, 1, 1, 1],
    FountainAction.MODE_SMART: [220, 1, 3, 0, 1, 2, 1],
    FountainAction.MODE_STANDARD: [220, 1, 3, 0, 1, 1, 1],
    FountainAction.MODE_INTERMITTENT: [220, 1, 3, 0, 1, 2, 1],
}

# On the W5, CMD 220 carries [power, mode] (mode 1 = normal, 2 = smart). The
# mode byte below is a default: pause/resume and power on/off resend the
# fountain's current mode (see FOUNTAIN_KEEP_MODE) so they don't change it.
FOUNTAIN_COMMAND_W5 = {
    **FOUNTAIN_COMMAND,
    FountainAction.PAUSE: [220, 1, 2, 0, 0, 1],
    FountainAction.CONTINUE: [220, 1, 2, 0, 1, 1],
    FountainAction.POWER_OFF: [220, 1, 2, 0, 0, 1],
    FountainAction.POWER_ON: [220, 1, 2, 0, 1, 1],
    FountainAction.MODE_NORMAL: [220, 1, 2, 0, 1, 1],
    FountainAction.MODE_SMART: [220, 1, 2, 0, 1, 2],
    FountainAction.MODE_STANDARD: [220, 1, 2, 0, 1, 1],
    FountainAction.MODE_INTERMITTENT: [220, 1, 2, 0, 1, 2],
}

FOUNTAIN_KEEP_MODE = {
    FountainAction.PAUSE,
    FountainAction.CONTINUE,
    FountainAction.POWER_OFF,
    FountainAction.POWER_ON,
}


@dataclass
class CmdData:
    """Command Info"""

    endpoint: str | Callable
    params: Callable
    supported_device: list[str] = field(default_factory=list)


def get_endpoint_manual_feed(device):
    """Get the endpoint for the device"""
    if device.device_nfo.device_type in [FEEDER_MINI, FEEDER]:
        return PetkitEndpoint.MANUAL_FEED_OLD  # Old endpoint snakecase
    return PetkitEndpoint.MANUAL_FEED_NEW  # New endpoint camelcase


def get_endpoint_reset_desiccant(device):
    """Get the endpoint for the device"""
    if device.device_nfo.device_type in [FEEDER_MINI, FEEDER]:
        return PetkitEndpoint.DESICCANT_RESET_OLD  # Old endpoint snakecase
    return PetkitEndpoint.DESICCANT_RESET_NEW  # New endpoint camelcase


def get_endpoint_save_feed(device):
    """Full feeding plan save — feeder + Mini use snake_case, as the app does."""
    if device.device_nfo.device_type in [FEEDER_MINI, FEEDER]:
        return PetkitEndpoint.SAVE_FEED_OLD
    return PetkitEndpoint.SAVE_FEED


def _feeder_family_type_id(device) -> int:
    """Cloud type_id written on plan items' ``deviceType`` (4/6/9/…)."""
    nfo = getattr(device, "device_nfo", None)
    if nfo is not None:
        raw = getattr(nfo, "type", None)
        if raw:
            try:
                return int(raw)
            except (TypeError, ValueError):
                pass
        device_type = getattr(nfo, "device_type", None)
        if device_type:
            return FEEDER_TYPE_IDS.get(device_type, 0)
    return 0


def _coerce_int(value, default: int = 0) -> int:
    """Best-effort int; cloud models leave unused amount fields ``None``."""
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_repeats(raw) -> list[int]:
    """Weekday ints from an OEM ``repeats`` value (csv or single, 1=Sunday)."""
    out: list[int] = []
    for token in str(raw or "").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            value = int(token)
        except ValueError:
            continue
        if 1 <= value <= 7:
            out.append(value)
    return out


# (wire key, model attribute) for the fields a plan item carries.
_PLAN_ITEM_FIELDS = (
    ("amount", "amount"),
    ("amount1", "amount1"),
    ("amount2", "amount2"),
    ("id", "id"),
    ("name", "name"),
    ("petAmount", "pet_amount"),
    ("time", "time"),
)


def _as_item_dict(item: Any) -> dict:
    """Accept a raw dict, a ``FeedItem``, or any attribute bag."""
    if isinstance(item, dict):
        return item
    out: dict = {}
    for wire, snake in _PLAN_ITEM_FIELDS:
        value = getattr(item, snake, None)
        if value is None and snake != wire:
            value = getattr(item, wire, None)
        out[wire] = value
    return out


def _normalize_plan_item(
    item: Any, dev_id: int, family_type_id: int, *, id_from_time: bool = True
) -> dict:
    """One plan item shaped the way the app writes it.

    ``deviceId`` is the real device id and ``deviceType`` the family type id;
    the app sets both before saving. On the per-day families (D3 and later) a
    new item carries id 0 and the app rewrites it from ``time``; the Feeder and
    Mini plans keep whatever id the caller allocated, so ``id_from_time`` is
    off for them. ``petAmount`` is echoed back untouched; the app never
    clears it.
    """
    item = _as_item_dict(item)
    time_sec = _coerce_int(item.get("time"))
    item_id = _coerce_int(item.get("id"))
    if id_from_time and not item_id:
        item_id = time_sec
    return {
        "amount": _coerce_int(item.get("amount")),
        "amount1": _coerce_int(item.get("amount1")),
        "amount2": _coerce_int(item.get("amount2")),
        "deviceId": dev_id,
        "deviceType": family_type_id,
        "id": item_id,
        "name": item.get("name") or "",
        "petAmount": item.get("petAmount") or [],
        "time": time_sec,
    }


def build_save_feed_params(device, feed_daily_list: list[dict]) -> dict:
    """Build the POST body/query params for SAVE_FEED.

    D3-class feeders persist the 7-day ``feedDailyList`` JSON. Legacy ``feeder``
    and ``feedermini`` collapse it to one flat ``items`` array plus a shared
    weekday mask; the app's plan save sends ``deviceId``/``items``/``repeats``/
    ``suspended`` for those.
    """
    dev_id = int(device.id)
    family_type_id = _feeder_family_type_id(device)

    if device.device_nfo.device_type not in (FEEDER, FEEDER_MINI):
        days_out = []
        for day in feed_daily_list:
            out_day = dict(day)
            out_day["items"] = [
                _normalize_plan_item(it, dev_id, family_type_id)
                for it in day.get("items") or []
            ]
            days_out.append(out_day)
        return {
            "deviceId": device.id,
            "feedDailyList": json.dumps(days_out),
        }

    # Shape A carries one meal list and one weekday mask. The mask is the set of
    # days the caller tagged with a ``repeats`` value — NOT the days that happen
    # to hold items, and never ``suspended``, which is the whole-plan pause the
    # app sends alongside. Clearing every meal leaves ``repeats`` untouched
    # (the app's plan editor posts items=[] with the mask intact).
    mask: set[int] = set()
    suspended = 0
    items_raw: list | None = None
    for day in feed_daily_list:
        mask.update(_parse_repeats(day.get("repeats")))
        if _coerce_int(day.get("suspended")):
            suspended = 1
        slot = day.get("items") or []
        if slot and items_raw is None:
            items_raw = slot

    repeats_str = ",".join(str(w) for w in sorted(mask)) if mask else "1,2,3,4,5,6,7"
    items_out = [
        _normalize_plan_item(it, dev_id, family_type_id, id_from_time=False)
        for it in items_raw or []
    ]

    return {
        "deviceId": str(dev_id),
        "items": json.dumps(items_out),
        "repeats": repeats_str,
        "suspended": str(suspended),
    }


def build_set_plan_repeats_params(device, setting: dict | str) -> dict:
    """Re-save the D1/Mini plan on a new weekday mask.

    The one plan-level ``repeats`` is what the app's Repeat row edits, and
    it saves the whole plan through ``save_feed`` afterwards. The API also
    exposes ``{prefix}/save_repeats``, but the app does not use it, so this
    goes through ``save_feed`` the way the app does.

    ``setting`` is ``{"repeats": "2,4,6"}`` or the csv itself, in **cloud**
    weekday numbering (1=Sunday). Callers holding ISO weekdays convert first.
    """
    raw = setting.get("repeats") if isinstance(setting, dict) else setting
    mask = sorted(set(_parse_repeats(raw)))
    if not mask:
        # The app refuses an empty selection with a "choose a repeat" prompt;
        # an empty repeats would silently disable every meal.
        raise ValueError(
            "repeats must name at least one weekday, 1=Sunday to 7=Saturday"
        )

    plan = getattr(device, "feed_plan", None)
    items = getattr(plan, "items", None) if plan is not None else None
    if items is None:
        raise ValueError(
            "no feeding plan loaded for this device; fetch it before "
            "changing the weekday mask"
        )

    dev_id = int(device.id)
    family_type_id = _feeder_family_type_id(device)
    items_out = [
        _normalize_plan_item(it, dev_id, family_type_id, id_from_time=False)
        for it in items
    ]
    return {
        "deviceId": str(dev_id),
        "items": json.dumps(items_out),
        "repeats": ",".join(str(w) for w in mask),
        "suspended": str(_coerce_int(getattr(plan, "suspended", 0))),
    }


def get_endpoint_remove_daily_feed(device):
    """Skip-today cancel — feeder + Mini use snake_case."""
    if device.device_nfo.device_type in [FEEDER_MINI, FEEDER]:
        return PetkitEndpoint.REMOVE_DAILY_FEED_OLD
    return PetkitEndpoint.REMOVE_DAILY_FEED


def get_endpoint_restore_daily_feed(device):
    """Skip-today restore — feeder + Mini use snake_case."""
    if device.device_nfo.device_type in [FEEDER_MINI, FEEDER]:
        return PetkitEndpoint.RESTORE_DAILY_FEED_OLD
    return PetkitEndpoint.RESTORE_DAILY_FEED


def get_endpoint_update_setting(device):
    """Get the endpoint for the device"""
    if device.device_nfo.device_type in [FEEDER_MINI, K3]:
        return PetkitEndpoint.UPDATE_SETTING_OLD
    return PetkitEndpoint.UPDATE_SETTING


def get_endpoint_suspend_feed(device):
    """Get the suspend feed endpoint for the device."""
    if device.device_nfo.device_type in [FEEDER_MINI, FEEDER]:
        return PetkitEndpoint.SUSPEND_FEED_OLD
    return PetkitEndpoint.SUSPEND_FEED_NEW


def get_endpoint_restore_feed(device):
    """Get the restore feed endpoint for the device."""
    if device.device_nfo.device_type in [FEEDER_MINI, FEEDER]:
        return PetkitEndpoint.RESTORE_FEED_OLD
    return PetkitEndpoint.RESTORE_FEED_NEW


def get_daily_feed_id(setting):
    """Get the scheduled feed id for remove/restore daily feed.

    Accepts a dict ({"feed_id": ...}), which is what send_api_request is typed
    to pass, or any object exposing a feed_id attribute.
    """
    if isinstance(setting, dict):
        return setting["feed_id"]
    return setting.feed_id


def get_daily_feed_day(setting) -> str:
    """Get the ``day`` (yyyyMMdd) for remove/restore daily feed.

    The daily record carries the day it belongs to, in the device's timezone.
    Callers pass it as ``day`` (dict key or attribute, int or string); without
    one the local date is used, which can be off by one around midnight when
    the device sits in another timezone.
    """
    if isinstance(setting, dict):
        day = setting.get("day")
    else:
        day = getattr(setting, "day", None)
    if day is None:
        return dt.datetime.now().strftime("%Y%m%d")
    return str(day)


_REQUIRED = object()


def get_setting_value(setting, key: str, default: Any = _REQUIRED) -> Any:
    """Get ``key`` from a command setting.

    Accepts a dict, which is what send_api_request is typed to pass, or any
    object exposing the key as an attribute.

    Raises:
        ValueError: If the key is missing and has no default.
    """
    if isinstance(setting, dict):
        value = setting.get(key, default)
    else:
        value = getattr(setting, key, default)
    if value is _REQUIRED:
        raise ValueError(f"setting is missing '{key}'")
    return value


def get_old_pet_id(setting) -> int:
    """Get ``oldPetId`` for UPDATE_USAGE_RECORD.

    A missing or None ``old_pet_id`` (a record with no pet) is sent as
    NO_PET_ID (-3), which is what the PetKit app sends for such a record.
    """
    old_pet_id = get_setting_value(setting, "old_pet_id", None)
    return NO_PET_ID if old_pet_id is None else old_pet_id


def get_endpoint_save_repeats(device):
    """Get the save repeats endpoint for the device."""
    if device.device_nfo.device_type in [FEEDER_MINI, FEEDER]:
        return PetkitEndpoint.SAVE_REPEATS_OLD
    return PetkitEndpoint.SAVE_REPEATS_NEW


def validate_manual_feed_amount(
    device,
    setting: dict[str, int],
) -> None:
    """Validate the manual feed amount and parameter keys for the given device type.

    Raises:
        ValueError: If the amount is not valid for the device type.
        ValueError: If the wrong amount key is used for the device type
                    (amount vs amount1/amount2).
    """
    device_type = device.device_nfo.device_type

    # --- Vérification des clés (hopper simple vs dual) ---
    is_dual = device_type in DUAL_HOPPER_DEVICES
    has_single_key = "amount" in setting
    has_dual_keys = "amount1" in setting or "amount2" in setting

    if is_dual and has_single_key:
        raise ValueError(
            f"Device type '{device_type}' is a dual hopper feeder: "
            f"use 'amount1' and/or 'amount2', not 'amount'."
        )
    if not is_dual and has_dual_keys:
        raise ValueError(
            f"Device type '{device_type}' is a single hopper feeder: "
            f"use 'amount', not 'amount1'/'amount2'."
        )

    # --- Vérification de la valeur ---
    amount: int = (
        setting.get("amount") or setting.get("amount1") or setting.get("amount2") or 0
    )
    valid_values = MANUAL_FEED_VALID_VALUES.get(
        device_type, MANUAL_FEED_DEFAULT_VALID_VALUES
    )
    if amount not in valid_values:
        raise ValueError(
            f"Feeding amount '{amount}' is not valid for device type '{device_type}'. "
            f"Valid values are: {valid_values}"
        )


def build_manual_feed_params(
    device,
    setting: dict[str, int],
) -> dict[str, str]:
    """Build and validate the manual feed params for the given device type."""
    validate_manual_feed_amount(device, setting)
    return {
        "day": dt.datetime.now().strftime("%Y%m%d"),
        "deviceId": device.id,
        "name": "",
        "time": "-1",
        **setting,
    }


def build_cancel_manual_feed_params(device) -> dict[str, str]:
    """Build the cancel manual feed params for the given device type.

    D4H, D4S and D4SH identify which feed to cancel by id. That id is carried
    on Feeder.manual_feed, which is None whenever no manual feed is pending.
    """
    params = {
        "day": dt.datetime.now().strftime("%Y%m%d"),
        "deviceId": device.id,
    }
    manual_feed = device.manual_feed
    if (
        device.device_nfo.device_type in [D4H, D4S, D4SH]
        and manual_feed is not None
        and manual_feed.id is not None
    ):
        params["id"] = manual_feed.id
    return params


ACTIONS_MAP = {
    DeviceCommand.UPDATE_SETTING: CmdData(
        endpoint=get_endpoint_update_setting,
        params=lambda device, setting: {
            "id": device.id,
            "kv": json.dumps(setting),
        },
        supported_device=ALL_DEVICES,
    ),
    DeviceCommand.CONTROL_DEVICE: CmdData(
        endpoint=PetkitEndpoint.CONTROL_DEVICE,
        params=lambda device, command: {
            "id": device.id,
            "kv": json.dumps(command),
            "type": list(command.keys())[0].split("_")[0],
        },
        supported_device=[K2, K3, T3, T4, T5, T6, T7, COZY, W7H],
    ),
    DeviceCommand.OPEN_CAMERA: CmdData(
        endpoint=PetkitEndpoint.TEMP_OPEN_CAMERA,
        params=lambda device: {
            "deviceId": device.id,
        },
        supported_device=TEMP_CAMERA_TYPES,
    ),
    FeederCommand.REMOVE_DAILY_FEED: CmdData(
        endpoint=get_endpoint_remove_daily_feed,
        params=lambda device, setting: {
            "deviceId": device.id,
            "day": get_daily_feed_day(setting),
            "id": get_daily_feed_id(setting),
        },
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.RESTORE_DAILY_FEED: CmdData(
        endpoint=get_endpoint_restore_daily_feed,
        params=lambda device, setting: {
            "deviceId": device.id,
            "day": get_daily_feed_day(setting),
            "id": get_daily_feed_id(setting),
        },
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.MANUAL_FEED: CmdData(
        endpoint=get_endpoint_manual_feed,
        params=build_manual_feed_params,
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.CANCEL_MANUAL_FEED: CmdData(
        endpoint=lambda device: (
            PetkitEndpoint.FRESH_ELEMENT_CANCEL_FEED
            if device.device_nfo.device_type == FEEDER
            else PetkitEndpoint.CANCEL_FEED
        ),
        params=build_cancel_manual_feed_params,
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.FOOD_REPLENISHED: CmdData(
        endpoint=PetkitEndpoint.REPLENISHED_FOOD,
        params=lambda device: {
            "deviceId": device.id,
            "noRemind": "3",
        },
        supported_device=[D4H, D4S, D4SH],
    ),
    FeederCommand.CALIBRATION: CmdData(
        endpoint=PetkitEndpoint.FRESH_ELEMENT_CALIBRATION,
        params=lambda device, value: {
            "deviceId": device.id,
            "action": value,
        },
        supported_device=[FEEDER],
    ),
    FeederCommand.RESET_DESICCANT: CmdData(
        endpoint=get_endpoint_reset_desiccant,
        params=lambda device: {
            "deviceId": device.id,
        },
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.SAVE_FEED: CmdData(
        endpoint=get_endpoint_save_feed,
        params=build_save_feed_params,
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.SET_PLAN_REPEATS: CmdData(
        endpoint=get_endpoint_save_feed,
        params=build_set_plan_repeats_params,
        supported_device=[FEEDER, FEEDER_MINI],
    ),
    FeederCommand.SUSPEND_FEED: CmdData(
        endpoint=get_endpoint_suspend_feed,
        params=lambda device: {
            "deviceId": device.id,
        },
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.RESTORE_FEED: CmdData(
        endpoint=get_endpoint_restore_feed,
        params=lambda device: {
            "deviceId": device.id,
        },
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.SAVE_REPEATS: CmdData(
        endpoint=get_endpoint_save_repeats,
        params=lambda device, setting: {
            "deviceId": device.id,
            **setting,
        },
        supported_device=DEVICES_FEEDER,
    ),
    FeederCommand.PLAY_SOUND: CmdData(
        endpoint=PetkitEndpoint.PLAY_SOUND,
        params=lambda device, sound_id: {
            "soundId": sound_id,
            "deviceId": device.id,
        },
        supported_device=[D3, D4H, D4SH],
    ),
    FeederCommand.CALL_PET: CmdData(
        endpoint=PetkitEndpoint.CALL_PET,
        params=lambda device: {
            "deviceId": device.id,
        },
        supported_device=[D3],
    ),
    LitterCommand.RESET_N50_DEODORIZER: CmdData(
        endpoint=PetkitEndpoint.DEODORANT_RESET,
        params=lambda device: {
            "deviceId": device.id,
        },
        supported_device=[T4, T5],
    ),
    LitterCommand.RESET_N60_DEODORIZER: CmdData(
        endpoint=PetkitEndpoint.PURIFICATION_RESET,
        params=lambda device: {
            "deviceId": device.id,
        },
        supported_device=[T6, T7],
    ),
    PetCommand.UPDATE_USAGE_RECORD: CmdData(
        endpoint=PetkitEndpoint.UPDATE_RECORD,
        params=lambda pet, setting: {
            "petId": pet.pet_id,
            "batch": 0,
            # The litter box's cloud type id (device_nfo.type); 15 is the T4's
            "type": get_setting_value(setting, "type", 15),
            "oldPetId": get_old_pet_id(setting),
            "deviceId": get_setting_value(setting, "device_id"),
            "timeOut": get_setting_value(setting, "time_out"),
        },
        supported_device=[PET],
    ),
    PetCommand.UPDATE_DETECT_RECORD: CmdData(
        endpoint=PetkitEndpoint.UPDATE_DETECT_RECORD,
        params=lambda pet, setting: {
            "deviceId": get_setting_value(setting, "device_id"),
            "eventId": get_setting_value(setting, "event_id"),
            "petId": pet.pet_id,
            "type": get_setting_value(setting, "type"),
        },
        supported_device=[PET],
    ),
    PetCommand.PET_UPDATE_SETTING: CmdData(
        endpoint=PetkitEndpoint.PET_UPDATE_SETTING,
        params=lambda pet, setting: {
            "petId": pet.pet_id,
            "kv": json.dumps(setting),
        },
        supported_device=[PET],
    ),
    DeviceCommand.MATCH_PET: CmdData(
        endpoint=PetkitEndpoint.MATCH_PET,
        params=lambda device, setting: {
            "deviceId": device.id,
            "eventId": get_setting_value(setting, "event_id"),
            "eventType": get_setting_value(setting, "event_type", 6),
            "petId": get_setting_value(setting, "pet_id"),
        },
        supported_device=[D4H, W7H],
    ),
    FountainCommand.RESET_FILTER: CmdData(
        endpoint=PetkitEndpoint.RESET_FILTER_FOUNTAIN,
        params=lambda device: {
            "deviceId": device.id,
        },
        supported_device=[W7H],
    ),
}
