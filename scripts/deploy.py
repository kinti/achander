#!/usr/bin/env python3
"""Preview an Achander engine release. Only --publish can push to GitHub."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = r'(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)kinti/achander(?:\.git)?'


def run(*args, env=None, capture=False):
    result = subprocess.run(args, cwd=ROOT, env=env, check=True, text=True,
                            stdout=subprocess.PIPE if capture else None)
    if capture:
        return result.stdout.strip()


def git(*args, env=None):
    return run('git', *args, env=env, capture=True)


def version(value):
    if not re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}', value):
        raise ValueError('Expected X.Y.Z without a v prefix or leading zeros')
    return tuple(map(int, value.split('.')))


def preview():
    # Mirror versionar.py's git add -A without touching the actual index.
    with tempfile.TemporaryDirectory() as folder:
        objects = Path(folder) / 'objects'
        objects.mkdir()
        original = (ROOT / git('rev-parse', '--git-path', 'objects')).resolve()
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(folder) / 'index'),
                   GIT_OBJECT_DIRECTORY=str(objects),
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=str(original))
        git('read-tree', 'HEAD', env=env)
        git('add', '-A', env=env)
        print(git('diff', '--cached', '--name-status', env=env) or 'No pending files', flush=True)
        run('git', 'diff', '--cached', '--check', env=env)
        run(sys.executable, 'scripts/check_public_tree.py', '--all', env=env)
        return git('write-tree', env=env)


def remote(tag):
    rows = git('ls-remote', '--refs', 'origin', 'refs/heads/main', 'refs/tags/' + tag)
    refs = {ref: sha for sha, ref in (line.split() for line in rows.splitlines())}
    return refs.get('refs/heads/main'), refs.get('refs/tags/' + tag)


def deploy(target, publish):
    current = re.search(r'^version = "([^"]+)"', (ROOT / 'pyproject.toml').read_text(
        encoding='utf-8'), re.M).group(1)
    if version(target) < version(current):
        raise ValueError('Refusing a downgrade')
    tag = 'v' + target
    if git('branch', '--show-current') != 'main' or git('ls-files', '-u'):
        raise ValueError('Use main with all merge conflicts resolved')
    for flag in ('', '--push'):
        args = ['remote', 'get-url'] + ([flag] if flag else []) + ['--all', 'origin']
        if not re.fullmatch(ORIGIN, git(*args)):
            raise ValueError('Expected a single kinti/achander origin')
    if git('diff', '--name-only') and git('diff', '--cached', '--name-only'):
        overlap = set(git('diff', '--name-only').splitlines()) & set(
            git('diff', '--cached', '--name-only').splitlines())
        if overlap:
            raise ValueError('Review partially staged files: ' + ', '.join(sorted(overlap)))
    head = git('rev-parse', 'HEAD')
    print(f'Achander engine {current} -> {target} | main {head[:12]}', flush=True)
    tree = preview()
    local = git('tag', '--list', tag)
    if local and (target != current or git('rev-parse', 'refs/tags/' + tag) != head
                  or tree != git('rev-parse', 'HEAD^{tree}')):
        raise ValueError('Local tag already exists. Never reuse a tag for changed files.')
    if not publish:
        print('Preview only. No tests, version bump, commit, tag or push.')
        return
    main, existing = remote(tag)
    if existing:
        if local and existing == head:
            print('Tag already on GitHub. Verify the publishing jobs in Actions.')
            return
        raise ValueError('Remote tag already exists')
    if local:
        # Resume only a clean, previously tagged release after a failed push.
        if main not in (head, git('rev-parse', 'HEAD^')) or not git(
                'log', '-1', '--format=%s').startswith(tag + ':'):
            raise ValueError('Unexpected release history. Check main and the local tag.')
        run('make', 'test')
        if preview() != tree or git('rev-parse', 'HEAD') != head:
            raise ValueError('Checkout changed during verification')
        run('git', 'push', '--atomic', 'origin', head + ':refs/heads/main',
            head + ':refs/tags/' + tag)
    else:
        if main != head:
            raise ValueError('Local HEAD differs from origin/main. Review before publishing.')
        for generator in (('gen_readme', 'gen_llms') if target != current else ('gen_readme',)):
            run(sys.executable, 'scripts/' + generator + '.py', '--check')
        if preview() != tree or git('rev-parse', 'HEAD') != head:
            raise ValueError('Checkout changed during verification')
        run('make', 'release', 'V=' + target)
    head = git('rev-parse', 'HEAD')
    if remote(tag) != (head, head):
        raise ValueError('Could not verify both remote refs against local HEAD')
    # The GitHub release page does not come from the push (Dec 25 lesson):
    # the resume path here pushes without running versionar again, so the
    # release must be ensured at this single shared point. Idempotent.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import versionar as _versionar
    if _versionar.asegura_release_github(target) != 0:
        raise ValueError('The GitHub release could not be created; run it '
                         'manually with the printed command.')
    print(f'GitHub main and {tag} verified at {head}. Check package jobs separately:')
    print('https://github.com/kinti/achander/actions?query=sha%3A' + head)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', help='Target X.Y.Z')
    parser.add_argument('--publish', action='store_true',
                        help='Run release tests (including headless browsers), commit, tag and push')
    args = parser.parse_args()
    try:
        deploy(args.version, args.publish)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print('Stopped:', error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
