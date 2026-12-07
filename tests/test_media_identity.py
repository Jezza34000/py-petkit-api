"""Regression tests for media identity across event categories."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pypetkitapi.media import MediaCloud, MediaFile, MediaManager, MediaType, RecordType


class TestMediaIdentity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager = MediaManager()
        self.device_id = 123456
        self.timestamp = 1672531200
        self.event_id = f"{self.device_id}_{self.timestamp}"
        self.events = [RecordType.TOILETING, RecordType.WASTE_CHECK]
        self.toileting = self._cloud(RecordType.TOILETING, "https://example.com/video")
        self.waste = self._cloud(RecordType.WASTE_CHECK, None)

    def _cloud(self, event_type, video):
        return MediaCloud(
            event_id=self.event_id,
            event_type=event_type,
            device_id=self.device_id,
            user_id=1,
            image="https://example.com/image.jpg",
            video=video,
            filepath=f"{self.device_id}/20230101/{event_type}",
            aes_key="0000000000000000",
            timestamp=self.timestamp,
        )

    def _local(self, event_type, media_type):
        directory = "snapshot" if media_type == MediaType.IMAGE else "video"
        return MediaFile(
            event_id=self.event_id,
            device_id=self.device_id,
            timestamp=self.timestamp,
            media_type=media_type,
            event_type=event_type,
            full_file_path=(
                Path(event_type) / directory / f"{self.event_id}.{media_type}"
            ),
        )

    async def _missing(self, media_type):
        return await self.manager.list_missing_files(
            [self.toileting, self.waste], [media_type], self.events
        )

    async def test_images_are_independent_and_video_is_unaffected(self):
        self.manager._add_media_to_table(
            self._local(RecordType.TOILETING, MediaType.IMAGE)
        )
        self.assertEqual(await self._missing(MediaType.IMAGE), [self.waste])
        self.manager._add_media_to_table(
            self._local(RecordType.WASTE_CHECK, MediaType.IMAGE)
        )
        self.assertEqual(await self._missing(MediaType.IMAGE), [])
        self.assertEqual(await self._missing(MediaType.VIDEO), [self.toileting])
        self.manager._add_media_to_table(
            self._local(RecordType.TOILETING, MediaType.VIDEO)
        )
        self.manager._rebuild_index()
        self.assertEqual(len(self.manager._media_index), 3)
        self.assertEqual(await self._missing(MediaType.IMAGE), [])
        self.assertEqual(await self._missing(MediaType.VIDEO), [])

    async def test_disk_scan_distinguishes_event_directories(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            day = datetime.now().strftime("%Y%m%d")
            base = root / str(self.device_id) / day
            for event_type in self.events:
                image = base / event_type / "snapshot" / f"{self.event_id}.jpg"
                image.parent.mkdir(parents=True, exist_ok=True)
                image.write_bytes(b"test")
                await self.manager.gather_all_media_from_disk(root, self.device_id)
                expected = (
                    [self.waste] if event_type == RecordType.TOILETING else []
                )
                self.assertEqual(await self._missing(MediaType.IMAGE), expected)
            self.assertEqual(len(self.manager._media_index), 2)
