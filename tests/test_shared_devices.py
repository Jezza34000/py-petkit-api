"""Device discovery from the family list and group rosters."""

import unittest
from unittest.mock import AsyncMock

from pypetkitapi.client import PetKitClient


class TestSharedDevices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = PetKitClient("", "", "US", "UTC")
        self.client.get_session_id = AsyncMock(return_value={})
        self.client.req.request = AsyncMock()
        self.client.get_device_info = AsyncMock()
        self.client._get_pet_details = AsyncMock(return_value=[])
        self.owned = {
            "createdAt": 0,
            "deviceId": 1,
            "deviceName": "fountain",
            "deviceType": "w5",
            "groupId": 10,
            "type": 1,
            "uniqueId": "w5_1",
        }

    async def test_merge_shared_devices_once_and_keep_owned_metadata(self):
        self.client.req.request.side_effect = [
            [{"groupId": 10, "deviceList": [self.owned]}],
            {
                "devices": [
                    {"id": 1, "type": "w5"},
                    {"id": 2, "type": "d4"},
                    {"id": 2, "type": "d4"},
                ]
            },
        ]

        await self.client._get_account_data()

        devices = self.client._collect_devices()
        self.assertEqual([d.device_id for d in devices], [1, 2])
        self.assertEqual(devices[0].device_name, "fountain")

    async def test_shared_only_groups_are_independent(self):
        roster = {"devices": [{"id": 2, "type": "d4"}]}
        self.client.req.request.side_effect = [
            [{"groupId": 10, "deviceList": []}, {"groupId": 20}],
            roster,
            roster,
        ]

        await self.client._get_account_data()

        devices = self.client._collect_devices()
        self.assertEqual(
            [(d.group_id, d.device_id) for d in devices], [(10, 2), (20, 2)]
        )

    async def test_roster_timeout_keeps_owned_devices(self):
        self.client.req.request.side_effect = [
            [{"groupId": 10, "deviceList": [self.owned]}],
            TimeoutError(),
        ]

        with self.assertLogs("pypetkitapi.client", level="WARNING"):
            await self.client._get_account_data()

        self.assertEqual([d.device_id for d in self.client._collect_devices()], [1])
