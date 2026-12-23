"""Pypetkit Client: A Python library for interfacing with PetKit"""

import asyncio
from datetime import datetime, timedelta
from enum import StrEnum
import hashlib
from http import HTTPMethod
import logging
import statistics
from typing import Any

import aiohttp
from aiohttp import ContentTypeError
import m3u8
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from pypetkitapi import utils
from pypetkitapi.bluetooth import BluetoothManager
from pypetkitapi.command import ACTIONS_MAP
from pypetkitapi.const import (
    CLIENT_NFO,
    DEFAULT_COUNTRY,
    DEFAULT_TZ,
    DEVICE_DATA,
    DEVICE_FEED_PLAN,
    DEVICE_RECORDS,
    DEVICE_STATS,
    DEVICES_FEEDER,
    DEVICES_LITTER_BOX,
    DEVICES_PURIFIER,
    DEVICES_WATER_FOUNTAIN,
    ERR_KEY,
    FEEDER_WITH_CAMERA,
    FOUNTAIN_WITH_CAMERA,
    LITTER_NO_CAMERA,
    LITTER_WITH_CAMERA,
    LIVE_DATA,
    LOGIN_DATA,
    PACKAGE_INFO,
    PACKAGE_LIST,
    PET,
    PTK_DBG,
    REGION_SERVER_LABELS,
    REQUEST_TIMEOUT,
    RES_KEY,
    T6,
    Header,
    PetkitDomain,
    PetkitEndpoint,
)
from pypetkitapi.containers import (
    AccountData,
    Device,
    DeviceModelInfo,
    IotInfo,
    LiveFeed,
    NewIotInfo,
    Pet,
    PetDetails,
    RegionInfo,
    RegionServerGroup,
    SessionInfo,
)
from pypetkitapi.exceptions import (
    PetkitAuthenticationError,
    PetkitAuthenticationUnregisteredEmailError,
    PetkitInvalidHTTPResponseCodeError,
    PetkitInvalidResponseFormat,
    PetkitRegionalServerNotFoundError,
    PetkitServerBusyError,
    PetkitSessionError,
    PetkitSessionExpiredError,
    PetkitTimeoutError,
    PypetkitError,
)
from pypetkitapi.feeder_container import Feeder, FeederRecord, FeedPlan, SoundList
from pypetkitapi.litter_container import (
    Litter,
    LitterRecord,
    LitterStats,
    PackageInfoResult,
    PackageListResult,
    PetOutGraph,
)
from pypetkitapi.purifier_container import Purifier
from pypetkitapi.utils import get_timezone_offset
from pypetkitapi.water_fountain_container import WaterFountain, WaterFountainRecord

data_handlers: dict[str, Any] = {}


def data_handler(data_type):
    """Register a data handler for a specific data type."""

    def wrapper(func):
        data_handlers[data_type] = func
        return func

    return wrapper


_LOGGER = logging.getLogger(__name__)


def _group_region_servers(payload: dict) -> list[RegionServerGroup]:
    """Group raw /v1/regionservers entries by gateway.

    Pure transformation kept separate from the HTTP fetch so it can be
    unit tested without mocking aiohttp. Always appends the China
    gateway since /v1/regionservers omits it.
    """
    countries_by_gateway: dict[str, list[str]] = {}
    for entry in payload.get("list", []):
        info = RegionInfo(**entry)
        countries_by_gateway.setdefault(info.gateway, []).append(info.id)

    groups: list[RegionServerGroup] = []
    for gateway, countries in countries_by_gateway.items():
        sorted_countries = sorted(countries)
        groups.append(
            RegionServerGroup(
                gateway=gateway,
                label=REGION_SERVER_LABELS.get(gateway, gateway),
                countries=sorted_countries,
                representative_country=sorted_countries[0],
            )
        )

    if not any(g.gateway == PetkitDomain.CHINA_SRV for g in groups):
        china_gateway = PetkitDomain.CHINA_SRV.value
        groups.append(
            RegionServerGroup(
                gateway=china_gateway,
                label=REGION_SERVER_LABELS.get(china_gateway, "China"),
                countries=["CN"],
                representative_country="CN",
            )
        )

    groups.sort(key=lambda g: g.label)
    return groups


class PetKitClient:
    """Petkit Client"""

    def __init__(
        self,
        username: str,
        password: str,
        region: str,
        timezone: str,
        session: aiohttp.ClientSession | None = None,
        **kwargs,
    ) -> None:
        """Initialize the PetKit Client."""

        if region is None or not region.strip():
            region = DEFAULT_COUNTRY
        if timezone is None or not timezone.strip():
            timezone = DEFAULT_TZ

        self.username = username
        self.password = password
        self.region = region.lower()
        self.timezone = timezone
        self._session: SessionInfo | None = None
        self.account_data: list[AccountData] = []
        self.petkit_entities: dict[
            int, Feeder | Litter | WaterFountain | Purifier | Pet
        ] = {}
        self.available_device_models: list[DeviceModelInfo] = []
        self._login_lock = asyncio.Lock()
        self.req = PrepReq(
            base_url=PetkitDomain.PASSPORT_PETKIT,
            session=session,
            timezone=self.timezone,
            on_session_expired=self._invalidate_session,
            **kwargs,
        )
        self.bluetooth_manager = BluetoothManager(self, **kwargs)
        self._debug_test = kwargs.get(PTK_DBG, False)
        from pypetkitapi import MediaManager

        from . import __version__

        self.media_manager = MediaManager(**kwargs)

        _LOGGER.debug("PetKit Client initialized (version %s)", __version__)
        if self._debug_test:
            _LOGGER.info(
                "WARNING: pypetkitapi library is in DEBUG_TEST mode. Disable it if you are not developing."
            )

            _LOGGER.info("Installed packages :")
            packages = utils.get_installed_packages()
            for pkg in packages:
                _LOGGER.info(pkg)

    def _invalidate_session(self) -> None:
        """Invalidate the current session."""
        self._session = None

    async def _get_base_url(self) -> None:
        """Get the list of API servers, filter by region, and return the matching server."""
        _LOGGER.debug("Getting API server list")
        self.req.base_url = PetkitDomain.PASSPORT_PETKIT

        if self.region.lower() == "china" or self.region.lower() == "cn":
            self.req.base_url = PetkitDomain.CHINA_SRV
            _LOGGER.debug("Using specific China server: %s", PetkitDomain.CHINA_SRV)
            return

        response = await self.req.request(
            method=HTTPMethod.GET,
            url=PetkitEndpoint.REGION_SERVERS,
        )

        # Filter the servers by region
        for region in response.get("list", []):
            server = RegionInfo(**region)
            if server.name.lower() == self.region or server.id.lower() == self.region:
                self.region = server.id.lower()
                self.req.base_url = server.gateway
                _LOGGER.debug("Found matching server: %s", server)
                return
        raise PetkitRegionalServerNotFoundError(self.region)

    @classmethod
    async def fetch_region_servers(
        cls,
        session: aiohttp.ClientSession,
        timezone: str = DEFAULT_TZ,
    ) -> list[RegionServerGroup]:
        """Return PetKit's regional gateways grouped with friendly labels.

        Use during onboarding so the user can pick one of the ~5 real
        PetKit clouds (Europe, International, Asia, Russia, China) instead
        of being shown a 200+ country dropdown. Each resulting
        :class:`RegionServerGroup` carries the underlying ``gateway``,
        the list of ``countries`` routed to it and a stable
        ``representative_country`` that callers can pass back as the
        ``region`` argument of :class:`PetKitClient`.

        Network failures raise the same exceptions as any other
        :class:`PetKitClient` call (e.g. :class:`PetkitTimeoutError`); the
        caller decides whether to surface the error or fall back to a
        country list.
        """
        req = PrepReq(
            base_url=PetkitDomain.PASSPORT_PETKIT,
            session=session,
            timezone=timezone,
        )
        response = await req.request(
            method=HTTPMethod.GET,
            url=PetkitEndpoint.REGION_SERVERS,
        )
        return _group_region_servers(response)

    async def request_login_code(self) -> bool:
        """Request a login code to be sent to the user's email."""
        _LOGGER.debug("Requesting login code for username: %s", self.username)
        response = await self.req.request(
            method=HTTPMethod.GET,
            url=PetkitEndpoint.GET_LOGIN_CODE,
            params={"username": self.username},
        )
        if response:
            _LOGGER.info("Login code sent to user's email")
            return True
        return False

    async def login(self, valid_code: str | None = None) -> None:
        """Login to the PetKit service and retrieve the appropriate server.
        :param valid_code: The valid code sent to the user's email.
        """
        # Retrieve the list of servers
        self._session = None
        await self._get_base_url()

        _LOGGER.info("Logging in to PetKit server")

        # Prepare the data to send
        client_nfo = CLIENT_NFO.copy()
        client_nfo["timezoneId"] = self.timezone
        client_nfo["timezone"] = await get_timezone_offset(self.timezone)

        data = LOGIN_DATA.copy()
        data["client"] = str(client_nfo)
        data["encrypt"] = "1"
        data["region"] = self.region
        data["username"] = self.username

        if valid_code:
            _LOGGER.debug("Login method: using valid code")
            data["validCode"] = valid_code
        else:
            _LOGGER.debug("Login method: using password")
            data["password"] = hashlib.md5(self.password.encode()).hexdigest()

        # Send the login request
        response = await self.req.request(
            method=HTTPMethod.POST,
            url=PetkitEndpoint.LOGIN,
            data=data,
        )
        session_data = response["session"]
        self._session = SessionInfo(**session_data)
        expiration_date = datetime.now() + timedelta(seconds=self._session.expires_in)
        _LOGGER.debug("Login successful (token expiration %s)", expiration_date)

    async def refresh_session(self) -> None:
        """Refresh the session."""
        _LOGGER.debug("Refreshing session")
        response = await self.req.request(
            method=HTTPMethod.POST,
            url=PetkitEndpoint.REFRESH_SESSION,
            data=LOGIN_DATA,
            headers=await self.get_session_id(),
        )
        session_data = response["session"]
        self._session = SessionInfo(**session_data)
        self._session.refreshed_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S.%f")
        _LOGGER.debug("Session refreshed at %s", self._session.refreshed_at)

    async def validate_session(self) -> None:
        """Check if the session is still valid and refresh or re-login if necessary."""
        async with self._login_lock:
            if self._session is None:
                _LOGGER.debug("No token, logging in")
                await self.login()
                return

            created = datetime.strptime(
                self._session.created_at, "%Y-%m-%dT%H:%M:%S.%f%z"
            )
            is_expired = datetime.now(tz=created.tzinfo) - created >= timedelta(
                seconds=self._session.expires_in
            )

            if is_expired:
                _LOGGER.debug("Token expired, re-logging in")
                await self.login()

    async def get_session_id(self) -> dict:
        """Return the session ID."""
        await self.validate_session()
        if self._session is None:
            raise PetkitSessionError("No session ID available")
        return {"F-Session": self._session.id, "X-Session": self._session.id}

    async def get_iot_device_info(self) -> NewIotInfo:
        """Fetch IoT/MQTT connection information for the current account.

        The official Petkit app uses this to connect to an MQTT broker for near real-time
        device event notifications.
        """
        _LOGGER.debug("Fetching IoT device info (v2)")
        response = await self.req.request(
            method=HTTPMethod.GET,
            url=PetkitEndpoint.IOT_DEVICE_INFO_V2,
            headers=await self.get_session_id(),
        )
        _LOGGER.debug(
            "IoT device info raw response keys: %s",
            list(response.keys()) if isinstance(response, dict) else type(response),
        )
        return NewIotInfo.model_validate(response)

    async def get_iot_mqtt_config(self) -> IotInfo:
        """Return the preferred IoT/MQTT configuration.

        The v2 endpoint may return either:
          - Nested: {"ali": {...}, "petkit": {...}}
          - Flat: {"deviceName": ..., "mqttHost": ..., ...}  (same as v1)
        We handle both shapes, preferring petkit > ali > flat.
        """
        for endpoint_name, endpoint_url in [
            ("v2", PetkitEndpoint.IOT_DEVICE_INFO_V2),
            ("v1", PetkitEndpoint.IOT_DEVICE_INFO),
        ]:
            try:
                response = await self.req.request(
                    method=HTTPMethod.GET,
                    url=endpoint_url,
                    headers=await self.get_session_id(),
                )
            except PypetkitError as err:
                _LOGGER.debug("IoT %s endpoint request failed: %s", endpoint_name, err)
                continue
            except (aiohttp.ClientError, TimeoutError) as err:
                _LOGGER.debug("IoT %s endpoint network error: %s", endpoint_name, err)
                continue

            if not isinstance(response, dict):
                continue

            _LOGGER.debug(
                "IoT %s raw response keys: %s", endpoint_name, list(response.keys())
            )

            # Nested shape: {ali: {...}, petkit: {...}}
            if "ali" in response or "petkit" in response:
                nested = NewIotInfo.model_validate(response)
                if nested.petkit is not None:
                    return nested.petkit
                if nested.ali is not None:
                    return nested.ali

            # Flat shape: {deviceName: ..., mqttHost: ..., ...}
            if "deviceName" in response or "mqttHost" in response:
                return IotInfo.model_validate(response)

        raise PypetkitError("No IoT MQTT configuration available from any endpoint")

    async def get_sound_list(self, device_id: int) -> list[SoundList] | None:
        """Fetch a sound list.
        :param device_id: ID of the device.
        :return: list[SoundList] container, or None if unavailable.
        """
        entity = self.petkit_entities.get(device_id)
        if entity is None or entity.device_nfo is None:
            raise PypetkitError(
                f"Device with ID {device_id} not found, or has no device_nfo."
            )
        device_type = entity.device_nfo.device_type
        _LOGGER.debug(
            "Fetching sound list on demand for device %s (%s)", device_id, device_type
        )
        response = await self.req.request(
            method=HTTPMethod.POST,
            url=f"{device_type}/{SoundList.get_endpoint(device_type)}",
            params=SoundList.query_param(entity.device_nfo, entity),
            headers=await self.get_session_id(),
        )

        if not isinstance(response, list):
            _LOGGER.error("Unexpected response type %s for sound list", type(response))
            return None
        entity.sound_list = [SoundList.model_validate(item) for item in response]
        return entity.sound_list

    async def get_live_feed(self, device_id: int) -> LiveFeed | None:
        """Fetch live feed data on demand for a specific device.

        This function is callable on demand and returns the LiveFeed container
        at call time

        :param device_id: ID of the device.
        :return: LiveFeed container, or None if unavailable.
        """
        entity = self.petkit_entities.get(device_id)
        if entity is None or entity.device_nfo is None:
            raise PypetkitError(
                f"Device with ID {device_id} not found, or has no device_nfo."
            )
        device_type = entity.device_nfo.device_type
        _LOGGER.debug(
            "Fetching live feed on demand for device %s (%s)", device_id, device_type
        )
        response = await self.req.request(
            method=HTTPMethod.GET,
            url=f"{device_type}/{LiveFeed.get_endpoint(device_type)}",
            params=LiveFeed.query_param(entity.device_nfo, entity),
            headers=await self.get_session_id(),
        )

        if not isinstance(response, dict):
            _LOGGER.error("Unexpected response type %s for live feed", type(response))
            return None

        return LiveFeed.model_validate(response)

    async def get_device_info(self) -> list[DeviceModelInfo]:
        """Fetch all available models of devices from the brand.
        Flattens the nested JSON structure.
        """
        _LOGGER.debug("Fetching available device models")

        response = await self.req.request(
            method=HTTPMethod.GET,
            url=PetkitEndpoint.GET_DEVICE_INFO,
            headers=await self.get_session_id(),
        )

        flattened_devices: list[DeviceModelInfo] = []

        if isinstance(response, list):
            for group in response:
                devices = group.get("devices", [])
                flattened_devices.extend(
                    DeviceModelInfo(**device_data) for device_data in devices
                )
        else:
            _LOGGER.warning("Unexpected response format for device info")

        self.available_device_models = flattened_devices
        return self.available_device_models

    async def _get_pet_details(self) -> list[PetDetails]:
        """Fetch pet details from the PetKit API."""
        _LOGGER.debug("Fetching user details")
        response = await self.req.request(
            method=HTTPMethod.GET,
            url=PetkitEndpoint.DETAILS,
            headers=await self.get_session_id(),
        )
        user_details = response.get("user", {})
        dogs = user_details.get("dogs", [])
        return [PetDetails(**dog) for dog in dogs]

    async def _get_shared_devices(self, account: AccountData) -> list[Device]:
        """Fetch shared devices from the device roster endpoint.

        The ``group/family/list`` endpoint only returns devices **owned** by
        the authenticated account.  Devices that have been *shared* with the
        account are absent from that response but appear in
        ``discovery/device_roster_v2``.  This helper converts the roster
        response into ``Device`` objects so the rest of the pipeline can
        handle them identically.
        """
        today = datetime.now().strftime("%Y%m%d")
        _LOGGER.debug("Fetching shared devices for group %s", account.group_id)
        try:
            response = await self.req.request(
                method=HTTPMethod.POST,
                url=PetkitEndpoint.DEVICE_ROSTER,
                headers=await self.get_session_id(),
                data=f"day={today}&groupId={account.group_id}",
            )
        except (PypetkitError, aiohttp.ClientError, TimeoutError):
            _LOGGER.warning(
                "Failed to fetch shared devices for group %s",
                account.group_id,
                exc_info=True,
            )
            return []

        raw_devices = response.get("devices", [])
        devices: list[Device] = []
        for dev in raw_devices:
            device = self._parse_shared_device(dev, account.group_id or 0)
            if device is not None:
                devices.append(device)
        return devices

    @staticmethod
    def _parse_shared_device(dev: dict, group_id: int) -> Device | None:
        """Parse a single shared device dict into a Device, or None on failure."""
        try:
            device = Device(
                deviceType=dev["type"],
                deviceId=dev["id"],
                groupId=group_id,
                uniqueId=dev.get("deviceTypeAndId", str(dev["id"])),
                createdAt=dev.get("createdAt", 0),
                type=dev.get("deviceTypeId", 0),
                typeCode=dev.get("typeCode", 0),
            )
        except (KeyError, TypeError, ValueError):
            _LOGGER.warning("Failed to parse shared device: %s", dev, exc_info=True)
            return None
        _LOGGER.debug(
            "Found shared device: type=%s id=%s",
            device.device_type,
            device.device_id,
        )
        return device

    async def _get_account_data(self) -> None:
        """Get the account data from the PetKit service."""
        _LOGGER.debug("Fetching account data")
        response = await self.req.request(
            method=HTTPMethod.GET,
            url=PetkitEndpoint.FAMILY_LIST,
            headers=await self.get_session_id(),
        )
        self.account_data = [AccountData(**account) for account in response]

        # The family list only includes owned devices, even in mixed groups.
        for account in self.account_data:
            owned = account.device_list or []
            known_ids = {device.device_id for device in owned}
            added = []
            for device in await self._get_shared_devices(account):
                if device.device_id not in known_ids:
                    known_ids.add(device.device_id)
                    added.append(device)

            if added:
                account.device_list = [*owned, *added]
                _LOGGER.info(
                    "Discovered %d shared device(s) in group %s",
                    len(added),
                    account.group_id,
                )

        await self.get_device_info()

        for account in self.account_data:
            if account.device_list:
                for device in account.device_list:
                    for model_info in self.available_device_models:
                        if (
                            model_info.device_type_id == device.type
                            and model_info.type_code == device.type_code
                        ):
                            _LOGGER.debug(
                                "Found a match for type_id=%s type_code=%s => %s",
                                model_info.device_type_id,
                                model_info.type_code,
                                model_info.label_name.title(),
                            )
                            device.modele_name = model_info.label_name.title()
                            break

        # Add pets to device_list
        for account in self.account_data:
            if account.pet_list:
                for pet in account.pet_list:
                    self.petkit_entities[pet.pet_id] = pet
                    pet.device_nfo = Device(
                        deviceType=PET,
                        deviceId=pet.pet_id,
                        createdAt=pet.created_at,
                        deviceName=pet.pet_name,
                        groupId=0,
                        type=0,
                        typeCode=0,
                        uniqueId=str(pet.sn),
                    )

        # Fetch pet details and update pet information
        pet_details_list = await self._get_pet_details()
        for pet_details in pet_details_list:
            pet_id = pet_details.id
            if pet_id in self.petkit_entities:
                self.petkit_entities[pet_id].pet_details = pet_details

    async def _safe_gather(self, tasks: list[Any], label: str) -> bool:
        if not tasks:
            return True

        results = await asyncio.gather(*tasks, return_exceptions=True)
        has_errors = False

        for result in results:
            if isinstance(result, Exception):
                has_errors = True
                _LOGGER.error(
                    "Task failure in %s: %s",
                    label,
                    repr(result),
                    exc_info=result,
                )
        return not has_errors

    async def get_devices_data(self, device_id: int | None = None) -> None:
        """Get the devices data from the PetKit servers."""
        start_time = datetime.now()
        if not self.account_data:
            await self._get_account_data()

        device_list = self._collect_devices()
        main_tasks, record_tasks, media_tasks = self._prepare_tasks(
            device_list, device_id
        )

        results = [
            await self._safe_gather(main_tasks, "main_tasks"),
            await self._safe_gather(record_tasks, "record_tasks"),
            await self._safe_gather(media_tasks, "media_tasks"),
        ]
        await self._execute_stats_tasks()

        end_time = datetime.now()
        elapsed = end_time - start_time

        if all(results):
            _LOGGER.debug("Petkit data fetched successfully in: %s", elapsed)
        else:
            _LOGGER.warning(
                "Petkit data fetch completed with errors in: %s (check above for details)",
                elapsed,
            )

    def _collect_devices(self) -> list[Device]:
        """Collect all devices from account data.
        :return: List of devices.
        """
        device_list = []
        for account in self.account_data:
            _LOGGER.debug("List devices data for account: %s", account)
            if account.device_list:
                _LOGGER.debug("Devices in account: %s", account.device_list)
                device_list.extend(account.device_list)
                _LOGGER.debug("Found %s devices", len(account.device_list))
        return device_list

    def _prepare_tasks(
        self, device_list: list[Device], device_id: int | None
    ) -> tuple[list, list, list]:
        """Prepare main and record tasks based on device types.
        :param device_list: List of devices.
        :return: Tuple of main tasks, record tasks and media tasks.
        """
        main_tasks: list = []
        record_tasks: list = []
        media_tasks: list = []

        for device in device_list:
            device_type = device.device_type

            if device_id is not None and device.device_id != device_id:
                continue

            if device_type in DEVICES_FEEDER:
                main_tasks.append(self._fetch_device_data(device, Feeder))
                record_tasks.append(self._fetch_device_data(device, FeederRecord))
                record_tasks.append(self._fetch_device_data(device, FeedPlan))
                self._add_feeder_task_by_type(media_tasks, device_type, device)

            elif device_type in DEVICES_LITTER_BOX:
                main_tasks.append(self._fetch_device_data(device, Litter))
                record_tasks.append(self._fetch_device_data(device, LitterRecord))
                self._add_lb_task_by_type(
                    record_tasks, media_tasks, device_type, device
                )

            elif device_type in DEVICES_WATER_FOUNTAIN:
                main_tasks.append(self._fetch_device_data(device, WaterFountain))
                record_tasks.append(
                    self._fetch_device_data(device, WaterFountainRecord)
                )
                self._add_fountain_task_by_type(
                    record_tasks, media_tasks, device_type, device
                )

            elif device_type in DEVICES_PURIFIER:
                main_tasks.append(self._fetch_device_data(device, Purifier))

        return main_tasks, record_tasks, media_tasks

    def _add_lb_task_by_type(
        self,
        record_tasks: list,
        media_tasks: list,
        device_type: str,
        device: Device,
    ) -> None:
        """Add specific tasks for litter box devices.
        :param record_tasks: List of record tasks.
        :param media_tasks: List of media tasks.
        :param device_type: Device type.
        :param device: Device data.
        """
        if device_type in LITTER_NO_CAMERA:
            record_tasks.append(self._fetch_device_data(device, LitterStats))
        if device_type in LITTER_WITH_CAMERA:
            record_tasks.append(self._fetch_device_data(device, PetOutGraph))
            media_tasks.append(self._fetch_media(device))
        if device_type == T6:
            record_tasks.append(self._fetch_device_data(device, PackageInfoResult))
            record_tasks.append(self._fetch_device_data(device, PackageListResult))

    def _add_feeder_task_by_type(
        self, media_tasks: list, device_type: str, device: Device
    ) -> None:
        """Add specific tasks for feeder box devices.
        :param media_tasks: List of media tasks.
        :param device_type: Device type.
        :param device: Device data.
        """
        if device_type in FEEDER_WITH_CAMERA:
            media_tasks.append(self._fetch_media(device))

    def _add_fountain_task_by_type(
        self,
        record_tasks: list,
        media_tasks: list,
        device_type: str,
        device: Device,
    ) -> None:
        """Add specific tasks fountain devices.
        :param record_tasks: List of record tasks.
        :param media_tasks: List of media tasks.
        :param device_type: Device type.
        :param device: Device data.
        """
        if device_type in FOUNTAIN_WITH_CAMERA:
            media_tasks.append(self._fetch_media(device))

    async def _execute_stats_tasks(self) -> None:
        """Execute tasks to populate pet stats."""
        stats_tasks: list = [
            self.populate_pet_stats(entity)
            for device_id, entity in self.petkit_entities.items()
            if isinstance(entity, Litter)
        ]
        stats_tasks += [
            self.populate_pet_feeder_stats(entity)
            for device_id, entity in self.petkit_entities.items()
            if isinstance(entity, Feeder)
        ]
        await self._safe_gather(stats_tasks, "stats_tasks")

    async def _fetch_media(self, device: Device) -> None:
        """Fetch media data from the PetKit servers.
        :param device: Device data.
        """
        _LOGGER.debug("Fetching media data for device: %s", device.device_id)

        device_entity = self.petkit_entities.get(device.device_id)
        if device_entity is None:
            _LOGGER.warning(
                "Cannot fetch media for device %s: device entity not initialized",
                device.device_id,
            )
            return
        device_entity.medias = await self.media_manager.gather_all_media_from_cloud(
            [device_entity]
        )

    async def _fetch_device_data(
        self,
        device: Device,
        data_class: type[
            Feeder
            | Litter
            | WaterFountain
            | Purifier
            | FeederRecord
            | FeedPlan
            | LitterRecord
            | WaterFountainRecord
            | PetOutGraph
            | LitterStats
            | PackageInfoResult
            | PackageListResult
        ],
    ) -> None:
        """Fetch the device data from the PetKit servers.
        :param device: Device data.
        :param data_class: Data class
        """
        device_type = device.device_type

        _LOGGER.debug("Reading device type : %s (id=%s)", device_type, device.device_id)

        endpoint = data_class.get_endpoint(device_type)

        if endpoint is None:
            _LOGGER.debug("Endpoint not found for device type: %s", device_type)
            return

        # Specific device ask for data from the device
        device_cont = None
        if self.petkit_entities.get(device.device_id, None):
            device_cont = self.petkit_entities[device.device_id]

        query_param = data_class.query_param(device, device_cont)

        response = await self.req.request(
            method=HTTPMethod.POST,
            url=f"{device_type}/{endpoint}",
            params=query_param,
            headers=await self.get_session_id(),
        )

        # Workaround for the litter box T6 and Fountain AI W7H (LitterRecord wraps items in {"list": [...]})
        if (
            isinstance(response, dict)
            and response.get("list", None)
            and data_class in (LitterRecord, WaterFountainRecord)
        ):
            response = response.get("list", [])

        # Workaround for old FEEDER (Fresh Element): API returns a bare list of feed
        # records instead of a dict with a "feed" key like newer models.
        device_data: Any
        if isinstance(response, list) and data_class is FeederRecord:
            device_data = FeederRecord(feed=response)
        # Check if the response is a list or a dict
        elif isinstance(response, list):
            device_data = [data_class(**item) for item in response]
        elif isinstance(response, dict):
            device_data = data_class(**response)
        else:
            _LOGGER.error("Unexpected response type: %s", type(response))
            return

        # Dispatch to the appropriate data handler
        handler = data_handlers.get(data_class.data_type)
        if handler:
            await handler(self, device, device_data, device_type)
        else:
            _LOGGER.error("Unknown data type: %s", data_class.data_type)

    @data_handler(DEVICE_DATA)
    async def _handle_device_data(
        self,
        device: Device,
        device_data: Feeder | Litter | WaterFountain | Purifier,
        device_type: str,
    ):
        """Handle device data."""
        self.petkit_entities[device.device_id] = device_data
        self.petkit_entities[device.device_id].device_nfo = device
        _LOGGER.debug("Device data fetched OK for %s", device_type)

    @data_handler(DEVICE_RECORDS)
    async def _handle_device_records(
        self, device: Device, device_data, device_type: str
    ):
        """Handle device records."""
        entity = self.petkit_entities.get(device.device_id)
        if entity and isinstance(entity, (Feeder, Litter, WaterFountain)):
            entity.device_records = device_data
            _LOGGER.debug("Device records fetched OK for %s", device_type)
        else:
            _LOGGER.warning(
                "Cannot assign device_records to entity of type %s",
                type(entity),
            )

    @data_handler(DEVICE_FEED_PLAN)
    async def _handle_feed_plan(self, device: Device, device_data, device_type: str):
        """Attach GET ``{prefix}/feed`` onto the feeder entity."""
        entity = self.petkit_entities.get(device.device_id)
        if entity and isinstance(entity, Feeder):
            entity.feed_plan = device_data
            _LOGGER.debug("Feed plan fetched OK for %s", device_type)
        else:
            _LOGGER.warning(
                "Cannot assign feed_plan to entity of type %s",
                type(entity),
            )

    @data_handler(DEVICE_STATS)
    async def _handle_device_stats(self, device: Device, device_data, device_type: str):
        """Handle device stats."""
        entity = self.petkit_entities.get(device.device_id)
        if isinstance(entity, Litter):
            if device_type in LITTER_NO_CAMERA:
                entity.device_stats = device_data
            if device_type in LITTER_WITH_CAMERA:
                entity.device_pet_graph_out = device_data
            _LOGGER.debug("Device stats fetched OK for %s", device_type)
        else:
            _LOGGER.warning(
                "Cannot assign device_stats or device_pet_graph_out to entity of type %s",
                type(entity),
            )

    @data_handler(LIVE_DATA)
    async def _handle_live_data(self, device: Device, device_data, device_type: str):
        """Handle device records."""
        entity = self.petkit_entities.get(device.device_id)
        if entity and isinstance(entity, (Feeder, Litter)):
            entity.live_feed = device_data
            _LOGGER.debug("Device live feed data fetched OK for %s", device_type)
        else:
            _LOGGER.warning(
                "Cannot assign live_data to entity of type %s",
                type(entity),
            )

    @data_handler(PACKAGE_INFO)
    async def _handle_package_info(self, device: Device, device_data, device_type: str):
        """Handle T6 package info."""
        entity = self.petkit_entities.get(device.device_id)
        if isinstance(entity, Litter):
            entity.package_info = device_data
            _LOGGER.debug("T6 packageInfo fetched OK for %s", device.device_id)

    @data_handler(PACKAGE_LIST)
    async def _handle_package_list(self, device: Device, device_data, device_type: str):
        """Handle T6 package list."""
        entity = self.petkit_entities.get(device.device_id)
        if isinstance(entity, Litter):
            entity.package_list = device_data
            _LOGGER.debug("T6 packageList fetched OK for %s", device.device_id)

    async def get_pets_list(self) -> list[Pet]:
        """Extract and return the list of pets.
        :return: List of pets.
        """
        return [
            entity
            for entity in self.petkit_entities.values()
            if isinstance(entity, Pet)
        ]

    @staticmethod
    def get_safe_value(value: int | None, default: int = 0) -> int:
        """Return the value if not None, otherwise return the default.
        :param value: Value to check.
        :param default: Default value.
        :return: Value or default.
        """
        return value if value is not None else default

    @staticmethod
    def calculate_duration(start: int | None, end: int | None) -> int:
        """Calculate the duration, ensuring both start and end are not None.
        :param start: Start time.
        :param end: End time.
        :return: Duration.
        """
        if start is None or end is None:
            return 0
        return end - start

    async def populate_pet_stats(self, litter_data: Litter) -> None:
        """Collect data from litter data to populate pet stats.
        :param litter_data: Litter data.
        """
        if not litter_data.device_nfo:
            _LOGGER.warning(
                "No device info for %s can't populate pet infos", litter_data
            )
            return

        pets_list = await self.get_pets_list()
        for pet in pets_list:
            if litter_data.device_nfo.device_type in LITTER_NO_CAMERA:
                await self.init_pet_stats(pet, litter_data)
                await self._process_litter_no_camera(pet, litter_data)
            elif litter_data.device_nfo.device_type in LITTER_WITH_CAMERA:
                await self.init_pet_stats(pet, litter_data)
                await self._process_litter_camera(pet, litter_data)

    async def populate_pet_feeder_stats(self, feeder_data: Feeder) -> None:
        """Collect data from feeder data to populate pet stats.

        Feeders with pet recognition attribute each meal to a pet, in
        `device_records.eat[].items[].pet_id`. That attribution already arrives on
        every poll and was simply never surfaced.
        :param feeder_data: Feeder data.
        """
        if not feeder_data.device_nfo:
            _LOGGER.warning(
                "No device info for %s can't populate pet infos", feeder_data
            )
            return

        if not self._feeder_has_pet_recognition(feeder_data):
            return

        pets_list = await self.get_pets_list()
        for pet in pets_list:
            await self.init_pet_feeder_stats(pet)
            await self._process_feeder_records(pet, feeder_data)

    @staticmethod
    def _feeder_has_pet_recognition(feeder_data: Feeder) -> bool:
        """Return True only for camera feeders exposing the AI/pet-recognition mode."""
        device_nfo = feeder_data.device_nfo
        if device_nfo is None:
            return False
        return (
            device_nfo.device_type in FEEDER_WITH_CAMERA and device_nfo.type_code == 2
        )

    @staticmethod
    async def init_pet_feeder_stats(pet: Pet) -> None:
        """Initialize pet feeder stats.
        Allow pet stats to be displayed in HA even if no data is available.
        :param pet: Pet data.
        """
        if (
            getattr(pet, "last_meal_time", None) is None
            and getattr(pet, "last_meal_duration", None) is None
            and getattr(pet, "last_feeder_used", None) is None
            and getattr(pet, "meals_today", None) is None
        ):
            pet.last_meal_time = 0
            pet.last_meal_duration = 0
            pet.last_feeder_used = "Unknown"
            pet.meals_today = 0

    async def _process_feeder_records(self, pet: Pet, feeder_data: Feeder) -> None:
        """Process feeder eat records to extract per-pet meal stats.
        :param pet: Pet data.
        :param feeder_data: Feeder data.
        """
        records = getattr(feeder_data, "device_records", None)
        if records is None or not getattr(records, "eat", None):
            return

        device_name = getattr(feeder_data.device_nfo, "device_name", None)
        meals_today = 0

        for group in records.eat or []:
            for item in getattr(group, "items", None) or []:
                # The AI does not recognise every visit; unattributed items carry
                # no pet_id and must not be counted against any pet.
                if item.pet_id is None or str(item.pet_id) != str(pet.pet_id):
                    continue
                meals_today += 1

                start = item.eat_start_time
                if start is None:
                    continue
                if pet.last_meal_time is None or start > pet.last_meal_time:
                    self.set_if_not_none(pet, "last_meal_time", start)
                    # `duration` is a constant in the payload, not the meal length,
                    # so derive it from the start/end pair instead.
                    self.set_if_not_none(
                        pet,
                        "last_meal_duration",
                        self.calculate_duration(start, item.eat_end_time),
                    )
                    self.set_if_not_none(
                        pet,
                        "last_feeder_used",
                        device_name.capitalize() if device_name is not None else None,
                    )

        pet.meals_today = meals_today

    @staticmethod
    async def init_pet_stats(pet: Pet, litter_data: Litter) -> None:
        """Initialize pet stats.
        Allow pet stats to be displayed in HA even if no data is available.
        :param pet: Pet data.
        :param litter_data: Litter data.
        """
        if (
            getattr(pet, "last_litter_usage", None) is None
            and getattr(pet, "last_device_used", None) is None
            and getattr(pet, "last_duration_usage", None) is None
            and getattr(pet, "last_measured_weight", None) is None
        ):
            pet.last_litter_usage = 0
            pet.last_device_used = "Unknown"
            pet.last_duration_usage = 0
            pet.last_measured_weight = 0

        # Initialize yowling_detected if voice == 1
        if (
            getattr(pet, "yowling_detected", None) is None
            and litter_data.settings
            and getattr(litter_data.settings, "voice", None) == 1
        ):
            pet.yowling_detected = 0

        # Initialize PH-related fields if ph_detection == 1
        if (
            getattr(pet, "abnormal_ph_detected", None) is None
            and getattr(pet, "measured_ph", None) is None
            and getattr(pet, "soft_stool_detected", None) is None
            and getattr(pet, "last_urination", None) is None
            and getattr(pet, "last_defecation", None) is None
            and litter_data.settings
            and getattr(litter_data.settings, "ph_detection", None) == 1
        ):
            pet.abnormal_ph_detected = 0
            pet.measured_ph = 7
            pet.soft_stool_detected = 0
            pet.last_urination = 0
            pet.last_defecation = 0

    @staticmethod
    def set_if_not_none(obj: Pet, attr: str, value: str | int | None) -> None:
        """Set the attribute of an object if the value is not None.
        :param obj: Object to set the attribute on.
        :param attr: Attribute to set.
        :param value: Value to set.
        """
        if value is not None:
            setattr(obj, attr, value)

    async def _process_litter_no_camera(self, pet: Pet, litter_data: Litter) -> None:
        """Process litter T3/T4 records (litter without camera).
        :param pet: Pet data.
        :param litter_data: Litter data.
        """
        for stat in (
            s for s in litter_data.device_records or [] if isinstance(s, LitterRecord)
        ):
            if stat.pet_id == pet.pet_id and (
                pet.last_litter_usage is None
                or getattr(stat, "timestamp", 0) > pet.last_litter_usage
            ):
                self.set_if_not_none(pet, "last_litter_usage", stat.timestamp)
                self.set_if_not_none(
                    pet,
                    "last_measured_weight",
                    getattr(stat.content, "pet_weight", None) if stat.content else None,
                )
                self.set_if_not_none(
                    pet,
                    "last_duration_usage",
                    (
                        self.calculate_duration(
                            stat.content.time_in, stat.content.time_out
                        )
                        if stat.content
                        else None
                    ),
                )
                device_name = getattr(litter_data.device_nfo, "device_name", None)
                self.set_if_not_none(
                    pet,
                    "last_device_used",
                    device_name.capitalize() if device_name is not None else None,
                )

    async def _process_litter_camera(self, pet: Pet, litter_data: Litter) -> None:
        """Process litter T5/T6/T7 records (litter WITH camera).
        :param pet: Pet data.
        :param litter_data: Litter data.
        """
        device_records = getattr(litter_data, "device_records", None)
        device_pet_graph = getattr(litter_data, "device_pet_graph_out", None)

        if not isinstance(device_records, list):
            device_records = []
        if not isinstance(device_pet_graph, list):
            device_pet_graph = []

        # Get last_litter_usage, last_measured_weight, last_duration_usage from PetOutGraph
        for value in device_pet_graph:
            if value.pet_id == pet.pet_id and (
                pet.last_litter_usage is None
                or (value.time or 0) > pet.last_litter_usage
            ):
                self.set_if_not_none(
                    pet, "last_litter_usage", getattr(value, "time", None)
                )
                self.set_if_not_none(
                    pet,
                    "last_measured_weight",
                    getattr(value.content, "pet_weight", None),
                )
                self.set_if_not_none(
                    pet, "last_duration_usage", getattr(value, "toilet_time", None)
                )
                device_name = getattr(litter_data.device_nfo, "device_name", None)
                self.set_if_not_none(
                    pet,
                    "last_device_used",
                    device_name.capitalize() if device_name else None,
                )
                self.set_if_not_none(pet, "last_event_id", value.event_id or None)

        # Get yowling_detected, anormal_ph_detected, measured_ph, soft_stool_detected, last_urination and last_defecation from LitterRecord

        for value in device_records:
            if value.pet_id == pet.pet_id and value.event_id == pet.last_event_id:
                # yowling_detected
                pet.yowling_detected = value.content.pet_voice if value.content else 0

                # anormal_ph_detected : bool
                if (
                    value.sub_content
                    and value.sub_content[0]
                    and value.sub_content[0].content
                ):
                    pet.abnormal_ph_detected = value.sub_content[0].content.ph_state

                # measured_ph : float | None
                if (
                    value.sub_content
                    and value.sub_content[0]
                    and value.sub_content[0].content
                    and value.sub_content[0].content.detection_info
                ):
                    pet.measured_ph = statistics.mean(
                        item["ph"]
                        for item in value.sub_content[0].content.detection_info
                    )
                else:
                    pet.measured_ph = None

                # soft_stool_detected : bool
                if (
                    value.sub_content
                    and value.sub_content[0]
                    and value.sub_content[0].content
                ):
                    pet.soft_stool_detected = value.sub_content[0].content.soft_stools

                # last_urination : str | None
                if (
                    value.sub_content
                    and value.sub_content[0]
                    and value.sub_content[0].content
                    and getattr(value.sub_content[0].content, "urine_bolus", None) == 1
                    and value.timestamp is not None
                ):
                    pet.last_urination = value.timestamp

                # last_defecation : str | None
                if (
                    value.sub_content
                    and value.sub_content[0]
                    and value.sub_content[0].content
                    and getattr(value.sub_content[0].content, "hard_stools", None) == 1
                    and value.timestamp is not None
                ):
                    pet.last_defecation = value.timestamp

    async def get_cloud_video(self, video_url: str) -> dict[str, str | int] | None:
        """Get the video m3u8 link from the cloud.
        :param video_url: URL of the video.
        :return: Video data.
        """
        response = await self.req.request(
            method=HTTPMethod.POST,
            url=video_url,
            headers=await self.get_session_id(),
        )
        if not isinstance(response, list) or not response:
            _LOGGER.debug(
                "No video data found from cloud, looks like you don't have a care+ subscription ? or video is not uploaded yet."
            )
            return None
        return response[0]

    async def extract_segments_m3u8(
        self, m3u8_url: str
    ) -> tuple[Any, str | None, list[str | None]]:
        """Extract segments from the m3u8 file.
        :param: m3u8_url: URL of the m3u8 file
        :return: aes_key, key_iv, segment_lst
        """
        # Extract segments from m3u8 file
        response = await self.req.request(
            method=HTTPMethod.GET,
            url=m3u8_url,
            headers=await self.get_session_id(),
        )
        m3u8_obj = m3u8.loads(response[RES_KEY])

        if not m3u8_obj.segments or not m3u8_obj.keys:
            return None, None, []

        # Extract segments from m3u8 file
        segment_lst = [segment.uri for segment in m3u8_obj.segments]
        # Extract key_uri and key_iv from m3u8 file
        key_uri = m3u8_obj.keys[0].uri
        key_iv = str(m3u8_obj.keys[0].iv)

        if not key_uri or not key_iv:
            return None, None, []

        # Extract aes_key from video segments
        response = await self.req.request(
            method=HTTPMethod.GET,
            url=key_uri,
            full_url=True,
            headers=await self.get_session_id(),
        )
        return response[RES_KEY], key_iv, segment_lst

    async def send_api_request(
        self,
        device_id: int,
        action: StrEnum,
        setting: dict | int | None = None,
    ) -> bool:
        """Control the device using the PetKit API.
        :param device_id: ID of the device.
        :param action: Action to perform.
        :param setting: Setting to apply.
        :return: True if the command was successful, False otherwise.
        """
        device = self.petkit_entities.get(device_id, None)
        if not device:
            raise PypetkitError(f"Device with ID {device_id} not found.")
        if device.device_nfo is None:
            raise PypetkitError(f"Device with ID {device_id} has no device_nfo.")

        _LOGGER.debug(
            "Control API device=%s id=%s action=%s param=%s",
            device.device_nfo.device_type,
            device_id,
            action,
            setting,
        )

        # Check if the device type is supported
        if device.device_nfo.device_type:
            device_type = device.device_nfo.device_type
        else:
            raise PypetkitError(
                "Device type is not available, and is mandatory for sending commands."
            )
        # Check if the action is supported
        if action not in ACTIONS_MAP:
            raise PypetkitError(f"Action {action} not supported.")

        action_info = ACTIONS_MAP[action]
        _LOGGER.debug(action)
        _LOGGER.debug(action_info)
        if device_type not in action_info.supported_device:
            _LOGGER.error(
                "Device type %s not supported for action %s.", device_type, action
            )
            return False

        # Get the endpoint
        if callable(action_info.endpoint):
            endpoint = action_info.endpoint(device)
            _LOGGER.debug("Endpoint from callable")
        else:
            endpoint = action_info.endpoint
            _LOGGER.debug("Endpoint field")
        url = f"{device.device_nfo.device_type}/{endpoint}"

        # Get the parameters
        if setting is not None:
            params = action_info.params(device, setting)
        else:
            params = action_info.params(device)

        res = await self.req.request(
            method=HTTPMethod.POST,
            url=url,
            data=params,
            headers=await self.get_session_id(),
        )
        _LOGGER.debug("Command execution success, API response : %s", res)
        return True


class PrepReq:
    """Prepare the request to the PetKit API."""

    def __init__(
        self, base_url: str, session: aiohttp.ClientSession, timezone: str, **kwargs
    ) -> None:
        """Initialize the request."""
        self.base_url = base_url
        self.session = session
        self.timezone = timezone
        self.base_headers: dict[str, str] = {}
        self._debug_test = kwargs.pop(PTK_DBG, False)
        self.on_session_expired = kwargs.pop("on_session_expired", None)

    async def _generate_header(self) -> dict[str, str]:
        """Create header for interaction with API endpoint."""
        return {
            "Accept": Header.ACCEPT.value,
            "Accept-Language": Header.ACCEPT_LANG.value,
            "Accept-Encoding": Header.ENCODING.value,
            "Content-Type": Header.CONTENT_TYPE.value,
            "User-Agent": Header.AGENT.value,
            "X-Img-Version": Header.IMG_VERSION.value,
            "X-Locale": Header.LOCALE.value,
            "X-Client": Header.CLIENT.value,
            "X-Hour": Header.HOUR.value,
            "X-TimezoneId": self.timezone,
            "X-Api-Version": Header.API_VERSION.value,
            "X-Timezone": await get_timezone_offset(self.timezone),
        }

    @staticmethod
    def _log_retry_attempt(retry_state: RetryCallState) -> None:
        """Retry attempt log"""
        attempt = retry_state.attempt_number
        max_attempts = 5
        wait = retry_state.next_action.sleep
        exc = retry_state.outcome.exception()
        _LOGGER.debug(
            "Retry %d/%d on %s (wait for %.1fs) — %s: %s",
            attempt,
            max_attempts,
            retry_state.fn.__name__,
            wait,
            type(exc).__name__,
            exc,
        )

    @retry(
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1, min=1, max=16),
        retry=(
            retry_if_exception_type(PetkitServerBusyError)
            | retry_if_exception_type(aiohttp.ClientConnectorError)
            | retry_if_exception_type(aiohttp.ClientOSError)
            | retry_if_exception_type(aiohttp.ServerDisconnectedError)
            | retry_if_exception_type(aiohttp.ClientResponseError)
            | retry_if_exception_type(asyncio.TimeoutError)
        ),
        reraise=True,
        before_sleep=_log_retry_attempt,
    )
    async def _request_with_retry(
        self,
        method: str,
        url: str,
        full_url: bool = False,
        params: dict | str | None = None,
        data: dict | str | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict:
        """Internal retried method — lets raw network exceptions propagate up
        to tenacity so the retry mechanism works correctly.
        """
        if not self.base_headers:
            self.base_headers = await self._generate_header()

        _url = url if full_url else "/".join(s.strip("/") for s in [self.base_url, url])
        _headers = {**self.base_headers, **(headers or {})}
        _LOGGER.debug("Request: %s %s", method, _url)

        async with self.session.request(
            method,
            _url,
            params=params,
            data=data,
            headers=_headers,
            timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
        ) as resp:
            return await self._handle_response(resp, _url)

    async def request(
        self,
        method: str,
        url: str,
        full_url: bool = False,
        params: dict | str | None = None,
        data: dict | str | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict:
        """Public entry point. Calls _request_with_retry() and wraps
        any residual network exceptions (after retries are exhausted)
        into PetkitTimeoutError for a consistent API towards callers.

        :param method: HTTP method.
        :param url: URL of the API endpoint.
        :param full_url: Use full URL.
        :param params: Parameters to send.
        :param data: Data to send.
        :param headers: Headers to send.
        :return: Response from the API.
        """
        _url = url if full_url else "/".join(s.strip("/") for s in [self.base_url, url])
        try:
            return await self._request_with_retry(
                method=method,
                url=url,
                full_url=full_url,
                params=params,
                data=data,
                headers=headers,
            )
        except (
            aiohttp.ClientConnectorError,
            aiohttp.ClientOSError,
            aiohttp.ServerDisconnectedError,
            TimeoutError,
            asyncio.TimeoutError,
        ) as e:
            _LOGGER.warning("Network error reaching %s: %s", _url, e)
            raise PetkitTimeoutError(f"Request to {_url} failed: {e}") from e

    async def _handle_response(
        self, response: aiohttp.ClientResponse, url: str
    ) -> dict:
        """Handle the response from the PetKit API.
        :param response: Response from the API.
        :param url: URL of the API endpoint.
        :return: Data from the API.
        """
        try:
            response.raise_for_status()
        except aiohttp.ClientResponseError as e:
            if e.status in (502, 503, 504):
                raise PetkitServerBusyError(
                    f"Server temporary error {e.status} on {url}"
                ) from e

            raise PetkitInvalidHTTPResponseCodeError(
                f"Request failed with status code {e.status}"
            ) from e

        try:
            if response.content_type == "application/json":
                response_json = await response.json()
            else:
                return {RES_KEY: await response.text()}
        except ContentTypeError:
            raise PetkitInvalidResponseFormat(
                "Response is not in JSON format"
            ) from None
        # Check for errors in the response
        if ERR_KEY in response_json:
            error_code = int(response_json[ERR_KEY].get("code", 0))
            error_msg = response_json[ERR_KEY].get("msg", "Unknown error")

            match error_code:
                case 1:
                    raise PetkitServerBusyError(f"Server busy: {error_msg}")
                case 5:
                    if self.on_session_expired:
                        self.on_session_expired()
                    raise PetkitSessionExpiredError(
                        f"Session expired: {error_msg}. WARNING : Make sure you're not using your main PetKit app account. Use a separate one for Home Assistant. Refer to the documentation for more details."
                    )
                case 122:
                    raise PetkitAuthenticationError(
                        f"Authentication failed: {error_msg}"
                    )
                case 125:
                    raise PetkitAuthenticationUnregisteredEmailError
                case 703:
                    raise PypetkitError(
                        f"Device not found : {error_code}, details : {error_msg} url : {url}"
                    )
                case _:
                    raise PypetkitError(
                        f"Request failed code : {error_code}, details : {error_msg} url : {url}"
                    )

        # Check for success in the response
        if RES_KEY in response_json:
            return response_json[RES_KEY]

        raise PypetkitError("Unexpected response format")
