"""Release safeguards. No GitHub, browser, real tag or release command."""
import contextlib
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import deploy

# deploy.py ensures the GitHub release through versionar after verifying the
# remote refs. Tests here must NEVER reach the real gh (it once created two
# bogus releases v1.1.0/v1.0.0 straight from this suite — deleted the same
# day), so the versionar module is pre-seeded as a stub before deploy can
# import it.
_stub = types.ModuleType('versionar')
_stub.asegura_release_github = lambda version, changelog=None: 0
sys.modules.setdefault('versionar', _stub)


class Deployment(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        (root / 'pyproject.toml').write_text('version = "1.0.0"\n', encoding='utf-8')
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(patch.object(deploy, 'ROOT', root))
        self.git = stack.enter_context(patch.object(deploy, 'git', side_effect=self.refs))
        self.run = stack.enter_context(patch.object(deploy, 'run'))
        self.preview = stack.enter_context(patch.object(deploy, 'preview', return_value='tree'))
        self.remote = stack.enter_context(patch.object(deploy, 'remote', return_value=('head', None)))
        self.tag = ''

    def refs(self, command, *args):
        return {'branch': 'main', 'remote': 'git@github.com:kinti/achander.git',
                'rev-parse': 'tree' if args[0] == 'HEAD^{tree}' else 'head',
                'tag': self.tag, 'log': 'v1.0.0: release', 'diff': '', 'ls-files': ''}[command]

    def test_preview_offline(self):
        deploy.deploy('1.1.0', False)
        self.preview.assert_called_once()
        self.run.assert_not_called()
        self.remote.assert_not_called()

    def test_refuse_downgrade_and_existing_tag(self):
        for target in ('0.9.9', 'v1.0.1', '1.0.01', '1.0.1;exit'):
            with self.assertRaises(ValueError):
                deploy.deploy(target, True)
        self.remote.return_value = ('head', 'different')
        with self.assertRaises(ValueError):
            deploy.deploy('1.1.0', True)
        self.run.assert_not_called()

    def test_checkout_change_blocks_release(self):
        self.preview.side_effect = ['tree', 'unexpected']
        with self.assertRaisesRegex(ValueError, 'Checkout changed'):
            deploy.deploy('1.1.0', True)
        self.assertFalse(any(call.args[0] == 'make' for call in self.run.call_args_list))

    def test_release_and_verify(self):
        self.remote.side_effect = [('head', None), ('head', 'head')]
        deploy.deploy('1.1.0', True)
        self.run.assert_called_with('make', 'release', 'V=1.1.0')

    def test_resume_without_new_commit(self):
        self.tag = 'v1.0.0'
        self.remote.side_effect = [('head', None), ('head', 'head')]
        deploy.deploy('1.0.0', True)
        self.assertEqual(self.run.call_args_list[0].args, ('make', 'test'))
        self.assertEqual(self.run.call_args.args[:3], ('git', 'push', '--atomic'))


if __name__ == '__main__':
    unittest.main()
