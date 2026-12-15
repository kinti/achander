"""Pool contracts with fake launchers only. Never open a browser."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11ydom as dom


class BrowserOwnership(unittest.TestCase):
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
