"""Verify the checksums of the distributed data and reference results."""
import csv
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def failures():
    with (ROOT / 'docs/data_manifest.csv').open(encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            path = ROOT / row['path']
            if not path.is_file():
                yield f'Missing: {row["path"]}'
            elif hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
                yield f'Changed: {row["path"]}'


if __name__ == '__main__':
    errors = list(failures())
    if errors:
        raise SystemExit('\n'.join(errors))
    print('All distributed data and reference-result checksums match.')
