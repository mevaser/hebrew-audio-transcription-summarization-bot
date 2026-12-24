import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jobs.storage import Owner, Store


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root)
        self.owner = Owner(1, 10)

    def test_no_shared_fallback(self):
        (self.root / 'latest.txt').write_text('other')
        self.assertIsNone(self.store.latest(self.owner))

    def test_owner_includes_chat(self):
        job = self.store.create(self.owner, 'both')
        job.write('transcript', 'hello')
        self.assertIsNone(self.store.latest(Owner(1, 11)))
        self.assertIsNone(self.store.latest(Owner(2, 10)))
        self.assertIsNone(self.store.find(Owner(2, 10), job.id))

    def test_no_cross_job_overwrite(self):
        with patch('jobs.storage.time.time', return_value=100):
            jobs = [self.store.create(user, 'both') for user in
                    (self.owner, self.owner, Owner(2, 10))]
            for job in jobs:
                job.write('transcript', job.id)
                job.write('summary', job.id)
        self.assertEqual(len(list(self.root.rglob('*.txt'))), 6)
        for job in jobs:
            self.assertEqual(job.read('transcript'), job.id)

    def test_independent_upload_paths(self):
        job = self.store.create(self.owner, 'both')
        self.assertNotEqual(job.upload(), job.upload())

    def test_restart_preserves_checkpoint_without_auto_retry(self):
        job = self.store.create(self.owner, 'both')
        job.write('transcript', 'שלום')
        job.set_state('running')
        saved = Store(self.root).latest(self.owner)
        self.assertEqual(saved.state, 'paused')
        self.assertEqual(saved.read('transcript'), 'שלום')

    def test_cancel_removes_only_owned_job(self):
        one = self.store.create(self.owner, 'both')
        two = self.store.create(Owner(2, 10), 'both')
        self.store.remove(one)
        self.assertFalse(one.folder.exists())
        self.assertTrue(two.folder.exists())

    def test_expiry_spares_running_job(self):
        one = self.store.create(self.owner, 'both')
        two = self.store.create(Owner(2, 10), 'both')
        two.set_state('running')
        self.store.expire(60, now=one.updated + 61)
        self.assertFalse(one.folder.exists())
        self.assertTrue(two.folder.exists())

    def test_corrupt_metadata_does_not_break_other_users(self):
        one = self.store.create(self.owner, 'both')
        two = self.store.create(Owner(2, 2), 'both')
        two.write('transcript', 'saved')
        (one.folder / 'job.json').write_text('{')
        restarted = Store(self.root)
        self.assertIsNone(restarted.latest(self.owner))
        self.assertEqual(restarted.latest(two.owner).id, two.id)

    def test_interrupted_first_upload_allows_new_mode(self):
        one = self.store.create(self.owner, 'both')
        one.set_state('uploading')
        self.assertIsNone(Store(self.root).latest(self.owner))
