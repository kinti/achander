"""Measure each audio stream of trusted local MP4/WebM files. Never changes scores."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess


def run(cmd):
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=30, check=True, encoding='utf-8', errors='replace')


def measure(path):
    path = Path(path).resolve()
    fmt = {'.mp4': 'mov', '.webm': 'matroska'}.get(path.suffix.lower())
    if not fmt or not path.is_file():
        raise ValueError('Expected a local MP4 or WebM')
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    args = ['-protocol_whitelist', 'file', '-f', fmt, '-i', str(path)]
    data = run(['ffprobe', '-v', 'error', '-select_streams', 'a', '-show_entries',
                'stream=index', '-of', 'json'] + args)
    streams = []
    for track in json.loads(data.stdout)['streams']:
        index = int(track['index'])
        result = run(['ffmpeg', '-nostdin', '-hide_banner', '-nostats', '-xerror'] + args +
                     ['-map', f'0:{index}', '-af', 'astats=measure_perchannel=none:'
                      'measure_overall=Peak_level+Number_of_samples', '-f', 'null', '-'])
        peaks = re.findall(r'^\[Parsed_astats_\d+ @ [^\]]+\] Peak level dB: (-inf|-?\d+(?:\.\d+)?)$',
                           result.stderr, re.M)
        counts = re.findall(r'^\[Parsed_astats_\d+ @ [^\]]+\] Number of samples: (\d+)$',
                            result.stderr, re.M)
        if len(peaks) != 1 or len(counts) != 1 or not int(counts[0]):
            raise ValueError('Incomplete stream measurement')
        streams.append(dict(index=index, samples=int(counts[0]), peak_dbfs=peaks[0]))
    state = ('no_audio_stream' if not streams else
             'zero_peak' if all(t['peak_dbfs'] == '-inf' for t in streams) else 'signal_present')
    return dict(sha256=digest.hexdigest(), state=state, streams=streams)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+')
    files = parser.parse_args().files
    reports = []
    for name in files:
        try:
            reports.append(dict(file=name, **measure(name)))
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            reports.append(dict(file=name, state='unknown', reason=type(error).__name__))
    print(json.dumps(reports, indent=2))
    raise SystemExit(int(any(r['state'] == 'unknown' for r in reports)))
