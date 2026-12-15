#!/usr/bin/env python3
"""Read Achander Actions failures without running tests, browsers or git writes."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = 'kinti/achander'
RUNS = (49643473303, 49643473169)
MARKER = re.compile(r'──\s+(tests/test_[\w.-]+\.py)')
ERROR = re.compile(r'Traceback \(|\b\w*(?:Error|Exception):|::error|##\[error\]|'
                   r'FALSOS POSITIVOS|DETECCIONES CONFIRMADAS PERDIDAS|'
                   r'corpus moved|^FAIL:|^FAILED |make: \*\*\*', re.I)


def clean(line):
    line = re.sub(r'\x1b\[[0-9;]*m', '', line)
    line = re.sub(r'https?://[^\s?]+\?\S+', '[URL]', line)
    line = re.sub(r'(?i)(?:bearer\s+|gh[pousr]_|github_pat_)[\w.-]+', '[redacted]', line)
    return re.sub(r'(?i)\b([\w-]*(?:token|password|secret|authorization))\s*[:=].*',
                  r'\1=[redacted]', line).strip()[:500]


def evidence(log):
    lines = [clean(line.split('\t', 2)[-1] if line.count('\t') >= 2 else line)
             for line in log.splitlines()]
    hits = [i for i, line in enumerate(lines) if ERROR.search(line)]
    if not hits:
        return []
    keep = set()
    for i in sorted(set(hits[:3] + hits[-5:])):
        keep.update(range(max(i - 3, 0), min(i + 4, len(lines))))
        previous = next((j for j in range(i, -1, -1) if MARKER.search(lines[j])), None)
        if previous is not None:
            keep.add(previous)
    return [lines[i] for i in sorted(keep) if lines[i]]


def gh(*args):
    result = subprocess.run(['gh', *args], capture_output=True, text=True,
                            errors='replace', timeout=90)
    if result.returncode:
        raise RuntimeError(clean(result.stderr) or 'GitHub CLI failed')
    return result.stdout


def inspect_run(run):
    meta = json.loads(gh('run', 'view', str(run), '-R', REPO, '--json',
                         'name,headSha,conclusion,jobs,url'))
    print(meta['name'], meta['headSha'], meta['url'], meta['conclusion'] or 'pending')
    status = 0 if meta['conclusion'] == 'success' else 1
    for job in meta['jobs']:
        print(' ', job['name'], job['conclusion'] or job['status'])
        if job['conclusion'] not in ('failure', 'timed_out', 'startup_failure'):
            continue
        status = max(status, 1)
        for step in job['steps']:
            if step['conclusion'] == 'failure':
                print('  Failed step:', step['name'])
        try:
            log = gh('run', 'view', str(run), '-R', REPO, '--job',
                     str(job['databaseId']), '--log-failed')
            excerpt = evidence(log)
            if not excerpt:
                raise RuntimeError('No error markers in failed log')
            print('\n'.join(excerpt))
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            print('  Log unavailable:', exc)
            status = 2
            try:
                path = f"repos/{REPO}/check-runs/{job['databaseId']}/annotations"
                for annotation in json.loads(gh('api', path)):
                    print(clean(annotation['message']))
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as err:
                print('  Annotations unavailable:', err)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--run', type=int, action='append', help='Actions run ID, repeatable')
    source.add_argument('--log', type=Path, action='append', help='Local plain-text log, repeatable')
    args = parser.parse_args()
    status = 0
    for item in args.log or args.run or RUNS:
        try:
            if isinstance(item, Path):
                excerpt = evidence(item.read_text(encoding='utf-8', errors='replace'))
                print(item, *excerpt, sep='\n')
                if not excerpt:
                    print('No recognized errors. A log alone cannot prove success.')
                code = 1 if excerpt else 2
            else:
                code = inspect_run(item)
            status = max(status, code)
        except (OSError, ValueError, RuntimeError, KeyError, subprocess.TimeoutExpired) as err:
            print(item, err, file=sys.stderr)
            status = 2
    return status


if __name__ == '__main__':
    sys.exit(main())
