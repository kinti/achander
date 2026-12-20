"""Pool contracts with fake launchers only. Never open a browser."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ydom as dom


class BrowserOwnership(unittest.TestCase):
    def test_host_denial_never_calls_launch(self):
        from a11y_toolkit import a11ydiff
        driver = Mock()
        with patch.dict(os.environ, A11Y_BROWSER_LAUNCH='1'), \
                patch.object(dom, '_mac_registration_denied', return_value=True) as probe:
            with self.assertRaisesRegex(dom.BrowserLaunchBlocked, 'mach-register'):
                dom._detect_browser(driver)
            probe.assert_called_once_with()
            for launch in a11ydiff._LAUNCHERS.values():
                with self.assertRaises(dom.BrowserLaunchBlocked):
                    launch(driver)
        self.assertEqual(driver.mock_calls, [])

    def test_operator_can_disable_launch(self):
        driver = Mock()
        with patch.dict(os.environ, A11Y_BROWSER_LAUNCH='0'):
            for channel, launch in dom._CHAIN:
                with self.subTest(channel=channel), self.assertRaises(dom.BrowserLaunchBlocked):
                    launch(driver)
        self.assertEqual(driver.mock_calls, [])

    def test_fatal_denial_stops_fallback(self):
        blocked = Mock(side_effect=RuntimeError('MachPortRendezvousServer: Permission denied'))
        other = Mock()
        with patch.object(dom, '_CHAIN', [('chromium', blocked), ('firefox', other)]):
            with self.assertRaises(dom.BrowserLaunchBlocked):
                dom._detect_browser(object())
        other.assert_not_called()

    def test_drift_channels_require_explicit_request(self):
        stable = Mock(side_effect=RuntimeError('missing'))
        beta = Mock(return_value='browser')
        with patch.object(dom, '_CHAIN', [('chromium', stable), ('chrome-beta', beta)]):
            with self.assertRaises(RuntimeError):
                dom._detect_browser(object())
            beta.assert_not_called()
            self.assertEqual(dom._detect_browser(object(), 'chrome-beta'), ('browser', 'chrome-beta'))

    def test_allowed_launch_preserves_options(self):
        engine = Mock()
        with patch.dict(os.environ, A11Y_BROWSER_LAUNCH='1'), \
                patch.object(dom, '_mac_registration_denied', return_value=False):
            browser = dom._guarded_launch(engine, channel='chrome', headless=True)
        self.assertIs(browser, engine.launch.return_value)
        engine.launch.assert_called_once_with(channel='chrome', headless=True)

    def test_exact_snapshot_channels(self):
        from a11y_toolkit import a11ydiff, a11yengines
        self.assertEqual(len(a11yengines.ENGINES), 11)
        with patch.dict(os.environ, A11Y_BROWSER_LAUNCH='1'), \
                patch.object(dom, '_mac_registration_denied', return_value=False):
            for name in a11yengines.ENGINES:
                with self.subTest(name=name):
                    driver = Mock()
                    a11ydiff._LAUNCHERS[name](driver)
                    native = name in ('chromium', 'firefox', 'webkit')
                    engine = getattr(driver, name if native else 'chromium')
                    options = {} if native else {'channel': name}
                    engine.launch.assert_called_once_with(headless=True, **options)
                    self.assertEqual(len(driver.mock_calls), 1)
        with self.assertRaises(ValueError):
            a11ydiff.snapshot('about:blank', engine='typo')

    def test_incomplete_matrix_preserves_pairs(self):
        from a11y_toolkit.a11yengines import matrix
        def capture(url, name, auth):
            return {'browser': 'chromium' if name == 'chrome-beta' else name,
                    'browser_version': 'fixture', 'elements': [], 'focus_order': []}
        r = matrix('fixture', ['chromium', 'chromium', 'firefox', 'chrome-beta'], capture=capture)
        self.assertEqual(len(r['pairs']), 1)
        self.assertTrue(r['pairs'][0]['ok'])
        self.assertFalse(r['complete'])
        self.assertFalse(r['ok'])
        self.assertEqual(r['engines_failed'][0]['engine'], 'chrome-beta')
        self.assertEqual([x['browser_version'] for x in r['engines_ok']], ['fixture'] * 2)
        blocked = Mock(side_effect=dom.BrowserLaunchBlocked('policy'))
        r = matrix('fixture', capture=blocked)
        blocked.assert_called_once()
        self.assertEqual(len(r['engines_failed']), 3)
        self.assertEqual(r['note'], 'policy')
        self.assertFalse(matrix('fixture', [], capture=capture)['ok'])

    def test_blocked_before_driver_and_mcp_response(self):
        from a11y_toolkit import server
        api = Mock()
        with patch.dict(sys.modules, {'playwright.sync_api': api}), \
                patch.dict(os.environ, A11Y_BROWSER_LAUNCH='0'), \
                patch.object(dom, '_POOL', dict.fromkeys(dom._POOL)):
            for name in ('a11y_audit_dom', 'a11y_snapshot'):
                result = server.invoke(name, {'url': 'https://example.com'})
                self.assertTrue(result['isError'])
                data = json.loads(result['content'][0]['text'])
                self.assertEqual(data['error_code'], 'browser_launch_blocked')
                self.assertEqual(data['measurement_status'], 'unmeasured')
                self.assertNotIn('score', data)
            api.sync_playwright.assert_not_called()

    def test_preference_attempted_once(self):
        calls = []

        def launch(name):
            def start(driver):
                calls.append(name)
                if name != 'webkit':
                    raise RuntimeError('unavailable')
                return driver
            return start

        chain = [(name, launch(name)) for name in ('chromium', 'firefox', 'webkit')]
        driver = object()
        with patch.object(dom, '_CHAIN', chain):
            self.assertEqual(dom._detect_browser(driver, 'firefox'), (driver, 'webkit'))
        self.assertEqual(calls, ['firefox', 'chromium', 'webkit'])

    def test_fallback_lives_until_switch_or_shutdown(self):
        driver, browser, other_driver, other = Mock(), Mock(), Mock(), Mock()
        pool = dict.fromkeys(dom._POOL)
        with patch.object(dom, '_POOL', pool), patch.dict(os.environ, A11Y_BROWSER_POOL='1'), \
                patch.object(dom, '_start_browser', side_effect=[
                    (driver, browser, 'chromium'), (other_driver, other, 'webkit')]) as start:
            for preference in ('firefox', 'auto', None, 'chromium', 'firefox'):
                self.assertIs(dom._get_browser(preferred=preference), browser)
            start.assert_called_once_with('firefox')
            browser.close.assert_not_called()
            driver.stop.assert_not_called()
            self.assertIs(dom._get_browser(preferred='webkit'), other)
            browser.close.assert_called_once_with()
            driver.stop.assert_called_once_with()
            other.close.assert_not_called()
            dom._close_pool()
            dom._close_pool()
            other.close.assert_called_once_with()
            other_driver.stop.assert_called_once_with()
            self.assertIsNone(pool['requested'])


if __name__ == '__main__':
    unittest.main()
