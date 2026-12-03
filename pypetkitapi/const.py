"""Constants for the pypetkitapi library."""

from enum import IntEnum, StrEnum

DEFAULT_COUNTRY = "DE"
DEFAULT_TZ = "Europe/Berlin"
PTK_DBG = "enable_dbg"

RES_KEY = "result"
ERR_KEY = "error"
SUCCESS_KEY = "success"

DEVICE_RECORDS = "deviceRecords"
DEVICE_DATA = "deviceData"
DEVICE_STATS = "deviceStats"
DEVICE_FEED_PLAN = "feedPlan"
PET_DATA = "petData"
LIVE_DATA = "liveData"
PACKAGE_INFO = "packageInfo"
PACKAGE_LIST = "packageList"

REQUEST_TIMEOUT = 30

# Bluetooth
BLE_CONNECT_ATTEMPT = 32
BLE_POLL_INTERVAL_SECS = 4
BLE_START_TRAME = [250, 252, 253]
BLE_END_TRAME = [251]

# PetKit Models
COZY = "cozy"
FEEDER = "feeder"
FEEDER_MINI = "feedermini"
D3 = "d3"
D4 = "d4"
D4S = "d4s"
D4H = "d4h"
D4SH = "d4sh"
T3 = "t3"
T4 = "t4"
T5 = "t5"
T6 = "t6"
T7 = "t7"
W4 = "w4"
W5 = "w5"
CTW2 = "ctw2"
CTW3 = "ctw3"
W7H = "w7h"
K2 = "k2"
K3 = "k3"
PET = "pet"

# oldPetId the PetKit app sends when re-assigning a litter record that has no pet
NO_PET_ID = -3

# Litter
DEVICES_LITTER_BOX = [T3, T4, T5, T6, T7]
LITTER_WITH_CAMERA = [T5, T6, T7]
LITTER_NO_CAMERA = [T3, T4]
# Feeder
FEEDER_WITH_CAMERA = [D4H, D4SH]
# Devices that support temporary camera open (5-minute live streaming)
TEMP_CAMERA_TYPES = [D4H, D4SH, T5, T6]
DEVICES_FEEDER = [FEEDER, FEEDER_MINI, D3, D4, D4S, D4H, D4SH]
# Water Fountain
DEVICES_WATER_FOUNTAIN = [W4, W5, CTW2, CTW3, W7H]
FOUNTAIN_WITH_CAMERA_NO_CAMERA = [W4, W5, CTW2, CTW3]
FOUNTAIN_WITH_CAMERA = [W7H]
# Purifier
DEVICES_PURIFIER = [K2, K3]
# All devices
ALL_DEVICES = [
    *DEVICES_LITTER_BOX,
    *DEVICES_FEEDER,
    *DEVICES_WATER_FOUNTAIN,
    *DEVICES_PURIFIER,
]


class PetkitDomain(StrEnum):
    """Petkit URL constants"""

    PASSPORT_PETKIT = "https://passport.petkt.com/"
    CHINA_SRV = "https://api.petkit.cn/6/"


# Friendly English labels for the regional gateways returned by
# /v1/regionservers, plus the China gateway (which is reached
# directly via PetkitDomain.CHINA_SRV and is not listed by that
# endpoint). Keys must match the `gateway` field byte-for-byte.
REGION_SERVER_LABELS: dict[str, str] = {
    "https://api.eu-pet.com/latest/": "Europe",
    "https://api.petkt.com/latest/": "International (Americas, global)",
    "https://api.petktasia.com/latest/": "Asia",
    "https://api-ru.petkit.cn/latest/": "Russia",
    PetkitDomain.CHINA_SRV.value: "China",
}


class Client(StrEnum):
    """Platform constants"""

    PLATFORM_TYPE = "android"
    OS_VERSION = "16.1"
    MODEL_NAME = "23127PN0CG"
    SOURCE = "app.petkit-android"
    PHONE_BRAND = "Xiaomi"


class Header(StrEnum):
    """Header constants"""

    ACCEPT = "*/*"
    ACCEPT_LANG = "en-US;q=1, it-US;q=0.9"
    ENCODING = "gzip, deflate"
    API_VERSION = "13.2.1"
    CONTENT_TYPE = "application/x-www-form-urlencoded"
    AGENT = "okhttp/3.14.9"
    CLIENT = f"{Client.PLATFORM_TYPE}({Client.OS_VERSION};{Client.MODEL_NAME})"
    LOCALE = "en-US"
    IMG_VERSION = "1"
    HOUR = "24"


CLIENT_NFO = {
    "locale": Header.LOCALE.value,
    "name": Client.MODEL_NAME.value,
    "osVersion": Client.OS_VERSION.value,
    "phoneBrand": Client.PHONE_BRAND.value,
    "platform": Client.PLATFORM_TYPE.value,
    "source": Client.SOURCE.value,
    "version": Header.API_VERSION.value,
}

LOGIN_DATA = {
    "oldVersion": Header.API_VERSION.value,
}


class MediaType(StrEnum):
    """Record Type constants"""

    VIDEO = "mp4"
    IMAGE = "jpg"


class VideoType(StrEnum):
    """Record Type constants"""

    HIGHLIGHT = "highlight"
    PLAYBACK = "playback"


class RecordType(StrEnum):
    """Record Type constants"""

    EAT = "eat"
    FEED = "feed"
    MOVE = "move"
    PET = "pet"  # Used for litterbox and feeder
    TOILETING = "toileting"
    WASTE_CHECK = "waste_check"
    DISH_BEFORE = "dish_before"
    DISH_AFTER = "dish_after"
    DRINK_OVER = "drink_over"  # W7H specific
    PET_DETECT = "pet_detect"  # W7H specific


RecordTypeLST = [
    RecordType.EAT,
    RecordType.FEED,
    RecordType.MOVE,
    RecordType.PET,
    RecordType.TOILETING,
    RecordType.WASTE_CHECK,
    RecordType.DISH_BEFORE,
    RecordType.DISH_AFTER,
    RecordType.DRINK_OVER,
    RecordType.PET_DETECT,
]


class BluetoothState(IntEnum):
    """Possible states of a Bluetooth connection.
    Same value as returned by Petkit API
    """

    CONNECTING = 0
    CONNECTED = 1
    ERROR = -1
    NOT_CONNECTED = 2


class PetkitEndpoint(StrEnum):
    """Petkit Endpoint constants"""

    REGION_SERVERS = "v1/regionservers"
    LOGIN = "user/login"
    GET_LOGIN_CODE = "user/sendcodeforquicklogin"
    REFRESH_SESSION = "user/refreshsession"
    DETAILS = "user/details2"
    IOT_DEVICE_INFO = "user/iotDeviceInfo"
    IOT_DEVICE_INFO_V2 = "user/iotDeviceInfo_v2"
    UNREAD_STATUS = "user/unreadStatus"
    FAMILY_LIST = "group/family/list"
    DEVICE_ROSTER = "discovery/device_roster_v2"
    REFRESH_HOME_V2 = "refreshHomeV2"

    # Common to many device
    DEVICE_DETAIL = "device_detail"
    DEVICE_DATA = "deviceData"
    GET_DEVICE_INFO = "device/getPetkitDevices"
    GET_DEVICE_RECORD = "getDeviceRecord"
    GET_DEVICE_RECORD_RELEASE = "getDeviceRecordRelease"
    UPDATE_SETTING = "updateSettings"
    UPDATE_SETTING_OLD = "update"
    MATCH_PET = "matchPet"  # Assign a pet to an eating / drinking session

    # Bluetooth
    BLE_AS_RELAY = "ble/ownSupportBleDevices"
    BLE_CONNECT = "ble/connect"
    BLE_POLL = "ble/poll"
    BLE_CANCEL = "ble/cancel"
    BLE_CONTROL_DEVICE = "ble/controlDevice"

    # Fountain & Litter Box
    CONTROL_DEVICE = "controlDevice"
    GET_WORK_RECORD = "getWorkRecord"
    PURIFICATION_RESET = "purificationReset"  # For T6 (and T7) N60

    # Fountain video AI
    RESET_FILTER_FOUNTAIN = "filterReset"
    RESET_PUMP_CYCLE = "resetCyclePump"
    RESET_LIFT_VALVE = "resetLiftValve"
    CLEAR_CWT_WARNING = "cwtLightWarnClear"

    # Litter Box
    DEODORANT_RESET = "deodorantReset"  # For N50 only
    STATISTIC = "statistic"
    STATISTIC_RELEASE = "statisticRelease"
    GET_PET_OUT_GRAPH = "getPetOutGraph"
    T6_PACKAGE_INFO = "packageInfo"  # Last pack time + last replacement time
    T6_PACKAGE_LIST = "packageList"  # Full packing/replacement history
    UPDATE_RECORD = "data_update_record"
    UPDATE_DETECT_RECORD = "data_update_detect_record"

    # Video features
    LIVE = "start/live"
    GET_M3U8 = "getM3u8"
    CLOUD_VIDEO = "cloud/video"
    GET_DOWNLOAD_M3U8 = "getDownloadM3u8"
    TEMP_OPEN_CAMERA = "temporary/open/camera"

    # Feeders
    REPLENISHED_FOOD = "added"
    FRESH_ELEMENT_CALIBRATION = "food_reset"
    FRESH_ELEMENT_CANCEL_FEED = "cancel_realtime_feed"
    DESICCANT_RESET_OLD = "desiccant_reset"
    DESICCANT_RESET_NEW = "desiccantReset"
    CALL_PET = "callPet"
    CANCEL_FEED = "cancelRealtimeFeed"
    MANUAL_FEED_OLD = "save_dailyfeed"  # For Feeder/FeederMini
    MANUAL_FEED_NEW = "saveDailyFeed"  # For all other feeders
    DAILY_FEED_AND_EAT = "dailyFeedAndEat"  # D3
    FEED_STATISTIC = "feedStatistic"  # D4
    DAILY_FEED = "dailyFeeds"  # D4S
    FEED = "feed"  # POST {prefix}/feed — the recurring feeding plan
    REMOVE_DAILY_FEED_OLD = "remove_dailyfeed"  # feeder/, feedermini/
    REMOVE_DAILY_FEED = "removeDailyFeed"
    RESTORE_DAILY_FEED_OLD = "restore_dailyfeed"  # feeder/, feedermini/
    RESTORE_DAILY_FEED = "restoreDailyFeed"
    SAVE_FEED_OLD = "save_feed"  # feeder/, feedermini/ (D2) — matches PetKit app
    SAVE_FEED = "saveFeed"  # D3, D4, …
    SUSPEND_FEED_OLD = "suspend_feed"  # For Feeder/FeederMini
    SUSPEND_FEED_NEW = "suspendFeed"  # For D3/D4/D4S/D4H/D4SH
    RESTORE_FEED_OLD = "restore_feed"  # For Feeder/FeederMini
    RESTORE_FEED_NEW = "restoreFeed"  # For D3/D4/D4S/D4H/D4SH
    SAVE_REPEATS_OLD = "save_repeats"  # For Feeder/FeederMini
    SAVE_REPEATS_NEW = "saveRepeats"  # For D3/D4/D4S/D4H/D4SH
    EAT_STATISTIC = "eatStatistic"  # For D4S/D4H/D4SH
    FEED_AND_EAT_STATISTIC = "feedAndEatStatistic"  # For D3

    # Feeders - Sounds (D3, D4H, D4SH)
    SOUND_LIST = "soundList"
    PLAY_SOUND = "playSound"
    ADD_SOUND = "addSound"
    UPDATE_SOUND = "updateSound"
    REMOVE_SOUND = "removeSound"

    # Schedule
    SCHEDULE = "schedule/schedules"
    SCHEDULE_SAVE = "schedule/save"
    SCHEDULE_REMOVE = "schedule/remove"
    SCHEDULE_COMPLETE = "schedule/complete"
    SCHEDULE_HISTORY = "schedule/userHistorySchedules"

    # Pet
    PET_UPDATE_SETTING = "updatepetprops"


# Valid feeding amounts per device type for MANUAL_FEED command
MANUAL_FEED_VALID_VALUES: dict[str, list[int]] = {
    D4: [10, 20, 30, 40, 50],
    D4H: [10, 20, 30, 40, 50],
    FEEDER_MINI: [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50],
    D3: list(range(5, 201)),
}

# Default valid values for all other (FEEDER, D4S, D4SH,...)
MANUAL_FEED_DEFAULT_VALID_VALUES: list[int] = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

# Dual hopper device types (use amount1 / amount2)
DUAL_HOPPER_DEVICES: list[str] = [D4S, D4SH]

# Single hopper device types (use amount)
SINGLE_HOPPER_DEVICES: list[str] = [FEEDER, FEEDER_MINI, D3, D4, D4H]

# Cloud type id written on each plan item's ``deviceType``.
FEEDER_TYPE_IDS: dict[str, int] = {
    FEEDER: 4,
    FEEDER_MINI: 6,
    D3: 9,
    D4: 11,
    D4S: 20,
    D4SH: 25,
    D4H: 26,
}
