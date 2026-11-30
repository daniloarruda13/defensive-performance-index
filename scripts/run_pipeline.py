"""Download FIFA reports, extract measurements, and build the analysis input."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EXTRACTION = ROOT / 'data_extraction'
CONFIG = (
    ('ADULT_WC_2022', 'adult_wc22', 64),
    ('ADULT_WC_2026', 'adult_wc_2026', 104),
    ('U_17', 'U_17', 104),
)


def run(*args: object) -> None:
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download-reports', action='store_true', help='Download all 272 source reports.')
    parser.add_argument('--refresh-api', action='store_true', help='Refresh FIFA match and player exposure caches.')
    parser.add_argument('--extract', action='store_true', help='Extract all reports and rebuild the analysis input.')
    parser.add_argument('--build', action='store_true', help='Rebuild the input from the existing extraction CSVs.')
    parser.add_argument('--analyze', action='store_true', help='Run the primary R analysis with 5,000 bootstrap resamples.')
    parser.add_argument('--rscript', default='Rscript', help='Rscript executable name or path.')
    args = parser.parse_args()
    if not any((args.download_reports, args.refresh_api, args.extract, args.build, args.analyze)):
        parser.error('Choose at least one pipeline stage; see --help.')
    if args.analyze and shutil.which(args.rscript) is None:
        parser.error('Rscript was not found. Add R to PATH or supply --rscript.')
    if args.download_reports:
        run(sys.executable, EXTRACTION / 'downloader.py', '--tournament', 'all')
    if args.refresh_api:
        run(sys.executable, EXTRACTION / 'fifa_match_minutes.py')
    if args.extract:
        for name in ('fifa_match_metadata.csv', 'fifa_player_exposure.csv'):
            if not (EXTRACTION / 'fifa_minutes' / name).exists():
                parser.error(f'Missing FIFA cache {name}; add --refresh-api.')
        for level, folder, expected in CONFIG:
            source = EXTRACTION / folder
            actual = len(list(source.glob('*.pdf')))
            if actual != expected:
                parser.error(f'{level}: expected {expected} PDFs in {source}, found {actual}. Use --download-reports.')
        for level, folder, _ in CONFIG:
            run(sys.executable, EXTRACTION / 'main_workflow.py', '--level', level,
                '--input-dir', EXTRACTION / folder,
                '--output', EXTRACTION / f'{level}_player_data.csv')
            run(sys.executable, EXTRACTION / 'extract_dimensions.py', '--level', level,
                '--input-dir', EXTRACTION / folder,
                '--output', EXTRACTION / f'TSA_{level}.csv')
    if args.build or args.extract:
        run(sys.executable, ROOT / 'data_analysis/analyses/index_exploratory/build_three_source_index_dataset.py',
            '--scope', 'all')
    if args.analyze:
        run(args.rscript, ROOT / 'scripts/run_analysis.R')


if __name__ == '__main__':
    main()
