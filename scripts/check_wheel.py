"""Install one local wheel into an empty environment and check it outside the checkout."""
from pathlib import Path
import subprocess
import sys
import tempfile
import venv

CHECK = """
from pathlib import Path
import sys
from a11y_toolkit import server, a11yrgaa, a11yaudit
assert Path(server.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
assert len(server.TOOLS) == 34 and len(server._PROMPTS) == 4
assert len(a11yrgaa.CRITERIA) == 106
assert Path(server.__file__).with_name('arialive.js').is_file()
messages = [a11yaudit.audit_html('<img src="pic.png">', lang=lang)['findings'][0]['issue']
            for lang in ('es', 'en')]
assert all(messages) and messages[0] != messages[1]
"""


def main():
    wheel, = Path(sys.argv[1]).resolve().glob('*.whl')
    with tempfile.TemporaryDirectory() as tmp:
        venv.create(Path(tmp) / 'env', with_pip=True)
        binaries = Path(tmp) / 'env' / ('Scripts' if sys.platform == 'win32' else 'bin')
        python = binaries / ('python.exe' if sys.platform == 'win32' else 'python')
        subprocess.run([python, '-I', '-m', 'pip', 'install', '--no-index', '--no-deps', wheel],
                       cwd=tmp, check=True)
        subprocess.run([python, '-I', '-c', CHECK], cwd=tmp, check=True)
        for command in ('achander', 'a11ytoolkit'):
            subprocess.run([binaries / command, 'pair', '#767676', '#ffffff'], cwd=tmp, check=True)


if __name__ == '__main__':
    main()
