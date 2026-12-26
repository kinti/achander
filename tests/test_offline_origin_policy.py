"""Offline checks for the operator's HTTP policy. Never open a socket."""
import os
import sys
import urllib.request
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from a11y_toolkit import a11yaudit as audit  # noqa: E402

url = 'https://example.org/start'
request = urllib.request.Request(url)
handler = audit._CheckedRedirect()


def redirect():
    return handler.redirect_request(request, None, 302, 'Found', {}, 'https://example.org/end')


with patch.dict(os.environ, A11Y_FORBID_PRIVATE_ORIGIN='1'), \
        patch('socket.getaddrinfo') as resolve, patch.object(audit._OPENER, 'open') as send:
    for answers in ([], [(0, 0, 0, '', ('127.0.0.1', 0))], [(0, 0, 0, '', ('::1', 0))]):
        resolve.return_value = answers
        for action in (lambda: audit._fetch(url), redirect):
            try:
                action()
            except audit._FetchError:
                pass
            else:
                raise AssertionError('Expected operator policy denial')
    send.assert_not_called()
    resolve.return_value = [(0, 0, 0, '', ('93.184.216.34', 0))]
    assert redirect().full_url.endswith('/end')
    with patch.object(audit, 'validate_redirect', lambda target: False):
        try:
            redirect()
        except audit._FetchError:
            pass
        else:
            raise AssertionError('Expected custom policy denial')

with patch.dict(os.environ, A11Y_FORBID_PRIVATE_ORIGIN='0'), patch('socket.getaddrinfo') as resolve:
    assert redirect().full_url.endswith('/end')
    resolve.assert_not_called()

print('OK offline origin policy')
