"""Offline checks for challenge pages. All fetches below are test doubles."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11yaudit as audit, a11yfix, a11ygate, server

WALL = '<html><title>Just a moment...</title><body>Checking your browser</body></html>'
PAGE = ('<html lang="en"><title>Home</title><main><h1>Home</h1>'
        '<a href="/blocked">Next page</a></main></html>')


class BlockedMeasurement(unittest.TestCase):
    def assert_unmeasured(self, report):
        self.assertEqual(report['measurement_status'], 'unmeasured')
        self.assertEqual(report['error_code'], 'waf_blocked')
        self.assertTrue(report['error'])
        self.assertNotIn('score', report)
        self.assertNotIn('findings', report)
        self.assertNotIn('features', report)

    def test_static_and_mcp(self):
        for lang in ('es', 'en'):
            report = audit.audit_html(WALL, lang=lang)
            self.assert_unmeasured(report)
            self.assertIsNone(report['waf_blocked']['http_status'])
            response = server.invoke('a11y_audit_url', {'html': WALL, 'lang': lang})
            self.assertTrue(response['isError'])
            self.assert_unmeasured(json.loads(response['content'][0]['text']))

    def test_ordinary_content(self):
        for text in ('Anubis Anubis Anubis', 'Just a moment', 'access denied ' * 4,
                     'Are you a robot?', 'Checking your browser', 'Attention required'):
            report = audit.audit_html(PAGE.replace('Next page', text))
            self.assertNotIn('waf_blocked', report)
            self.assertIn('score', report)
        self.assertIn('score', audit.audit_html('<title>Just a moment</title>'))
        self.assertIn('score', audit.audit_html(PAGE, _http_status=403))

    def test_independent_markers(self):
        title = '<title>Just a moment...</title>'
        for node in ('<!-- checking your browser -->', '<script>"checking your browser"</script>',
                     '<template>checking your browser</template>', '<p hidden>Checking your browser</p>',
                     '<p>cf-chl- and px-captcha</p>'):
            self.assertIn('score', audit.audit_html(title + node), node)
        self.assert_unmeasured(audit.audit_html(title + '<div id="cf-chl-widget"></div>'))
        self.assert_unmeasured(audit.audit_html(
            '<script src="/cdn-cgi/challenge-platform/a.js"></script>Checking your browser'))

    def test_url_and_redirect(self):
        def fetch(url, timeout, _meta):
            _meta.update(status=503, final_url='https://example.org/check')
            return '<title>Wait</title>Verifying you are human'
        with patch.object(audit, '_fetch', fetch):
            report = audit.audit_url('https://example.org/')
        self.assert_unmeasured(report)
        self.assertEqual(report['requested_url'], 'https://example.org/')
        self.assertEqual(report['url'], 'https://example.org/check')
        self.assertEqual(report['waf_blocked']['http_status'], 503)

    def test_site_excludes_failed_pages(self):
        with patch.object(audit, '_fetch', side_effect=[PAGE, WALL]):
            site = audit.audit_site('https://example.org/', max_pages=2, from_sitemap=False)
        self.assertEqual(site['pages'], 1)
        self.assertEqual(site['mean_score'], audit.audit_html(PAGE)['score'])
        self.assert_unmeasured(site['page_errors'][0])
        with patch.object(audit, '_fetch', return_value=WALL):
            self.assert_unmeasured(audit.audit_site('https://example.org/'))

    def test_fix_and_guard(self):
        fixed = a11yfix.autofix(WALL)
        self.assertTrue(fixed['error'])
        self.assertEqual(fixed['applied'], [])
        self.assertEqual(fixed['fixed_html'], WALL)
        for before, after, failed in ((WALL, PAGE, 'old'), (PAGE, WALL, 'new')):
            result = a11ygate.verdict(before, after)
            self.assertEqual(result['decision'], 'error')
            self.assertEqual(result['failed'], failed)


if __name__ == '__main__':
    unittest.main()
