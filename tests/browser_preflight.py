"""Check policy before optional Playwright imports. Never launch a driver here."""
import os

from a11y_toolkit.a11ydom import BrowserLaunchBlocked, check_browser_launch


def browser_unavailable():
    try:
        check_browser_launch()
        import playwright.sync_api  # noqa: F401
    except (BrowserLaunchBlocked, ModuleNotFoundError) as exc:
        if os.environ.get('A11Y_REQUIRED_BROWSER'):
            raise
        if isinstance(exc, ModuleNotFoundError) and exc.name != 'playwright':
            raise
        return exc
    return None


def require_or_skip(suite):
    reason = browser_unavailable()
    if reason is not None:
        print(f'SKIP {os.path.basename(suite)} (browser): {reason}')
        raise SystemExit(0)
