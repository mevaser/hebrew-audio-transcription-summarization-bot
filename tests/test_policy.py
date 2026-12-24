import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jobs.policy import Limits, Denied, Budget, allow, validate_audio, parse_text
from jobs.storage import Owner


class PolicyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'limits.sqlite'
        self.limits = Limits(users={1, 2}, per_minute=2, daily=2, total=3)
        self.budget = Budget(self.db, self.limits)

    def test_private_allowlist(self):
        allow(self.limits, Owner(1, 1), 'private')
        for owner, kind in [(Owner(3, 3), 'private'), (Owner(1, 1), 'group')]:
            with self.assertRaises(Denied):
                allow(self.limits, owner, kind)

    def test_no_default_access(self):
        with self.assertRaises(Denied):
            allow(Limits(), Owner(1, 1), 'private')

    def test_keys_do_not_enable_providers(self):
        with patch.dict('os.environ', {'OPENAI_API_KEY':'dummy', 'RUNPOD_API_KEY':'dummy'}, clear=True):
            self.assertFalse(Limits.from_env().live)

    def test_rate_window(self):
        self.budget.admit(1, now=0)
        self.budget.admit(1, now=30)
        with self.assertRaises(Denied):
            self.budget.admit(1, now=59)
        self.budget.admit(1, now=61)

    def test_daily_survives_restart(self):
        self.budget.reserve(1, now=1)
        self.budget.reserve(1, now=2)
        with self.assertRaises(Denied):
            Budget(self.db, self.limits).reserve(1, now=3)
        self.budget.reserve(1, now=86401)

    def test_global_daily(self):
        for uid in [1, 1, 2]:
            self.budget.reserve(uid)
        with self.assertRaises(Denied):
            self.budget.reserve(2)

    def test_file_checks(self):
        for size, duration, mime in [(0, 1, 'audio/ogg'), (10**9, 1, 'audio/ogg'),
                                     (3, 99999, 'audio/ogg'), (8, 4, 'image/png')]:
            with self.assertRaises(Denied):
                validate_audio(self.limits, size, duration, mime)

    def test_text_checks(self):
        self.assertEqual(parse_text('שלום'.encode()), 'שלום')
        for raw in [b' ', b'\xff', b'\0binary', b'x'*200001]:
            with self.assertRaises(Denied):
                parse_text(raw)
