"""Offline Actions log tests. No credentials or browser required."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import diagnose_ci as ci


class Diagnostics(unittest.TestCase):
    def test_log(self):
        log = 'job\tstep\t── tests/test_gate.py\n' + 'output\n' * 10
        log += 'AssertionError: https://example.org/?email_token=private\n'
        result = '\n'.join(ci.evidence(log))
        self.assertIn('tests/test_gate.py', result)
        self.assertIn('AssertionError', result)
        self.assertNotIn('private', result)
        self.assertFalse(ci.evidence('build passed'))

    def test_failed_job_only(self):
        meta = dict(name='CI', headSha='abc', url='url', conclusion='failure', jobs=[
            dict(name='3.9', conclusion='cancelled'), dict(name='build', conclusion='success'),
            dict(name='3.10', conclusion='failure', databaseId=42,
                 steps=[dict(name='make test', conclusion='failure')])])
        output = io.StringIO()
        with patch.object(ci, 'gh', side_effect=[json.dumps(meta), 'AssertionError: test']) as gh, \
                contextlib.redirect_stdout(output):
            self.assertEqual(ci.inspect_run(10), 1)
        self.assertEqual(gh.call_count, 2)
        self.assertIn('42', gh.call_args.args)
        self.assertIn('3.9 cancelled', output.getvalue())
        self.assertIn('Failed step: make test', output.getvalue())

    def test_missing_log_falls_back_to_annotations(self):
        meta = dict(name='precision', headSha='abc', url='url', conclusion='failure', jobs=[
            dict(name='gate', conclusion='failure', databaseId=43, steps=[])])
        output = io.StringIO()
        with patch.object(ci, 'gh', side_effect=[json.dumps(meta), RuntimeError('expired'),
                                              '[{"message":"corpus moved"}]']), \
                contextlib.redirect_stdout(output):
            self.assertEqual(ci.inspect_run(11), 2)
        self.assertIn('corpus moved', output.getvalue())


if __name__ == '__main__':
    unittest.main()
