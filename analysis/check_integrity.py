# SPDX-License-Identifier: MIT
"""Verify release checksums; use --update after intentional edits."""
import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'provenance/checksums.sha256'
DIRECTORIES = {'analysis', 'configs', 'data', 'prompts', 'provenance',
               'reference_tables', 'figures', 'generation'}
ROOT_FILES = {'.gitignore', 'README.md', 'DATA_DICTIONARY.md', 'ANALYSIS_NOTES.md',
              'LICENSES.md', 'LICENSE', 'LICENSE-DATA', 'MANUSCRIPT_OUTPUTS.md',
              'requirements.txt', 'CITATION.cff'}


def release_files():
    return sorted(p for p in ROOT.rglob('*') if p.is_file()
                  and (p.relative_to(ROOT).parts[0] in DIRECTORIES
                       or p.relative_to(ROOT).as_posix() in ROOT_FILES)
                  and '__pycache__' not in p.parts
                  and p.suffix != '.pyc' and p.name != '.DS_Store')


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--update', action='store_true')
    args = parser.parse_args()
    files = [p for p in release_files() if p != MANIFEST]
    if args.update:
        MANIFEST.write_text(''.join(f'{sha256(p)}  {p.relative_to(ROOT).as_posix()}\n'
                                    for p in files))
        print(f'Updated checksums for {len(files)} files')
        return
    expected = {}
    for line in MANIFEST.read_text().splitlines():
        digest, name = line.split('  ', 1)
        if name in expected or (ROOT / name).resolve().is_relative_to(ROOT) is False:
            raise ValueError(f'Invalid manifest entry: {name}')
        expected[name] = digest
    actual = {p.relative_to(ROOT).as_posix(): sha256(p) for p in files}
    failures = sorted(name for name in set(expected) | set(actual)
                      if expected.get(name) != actual.get(name))
    if failures:
        raise SystemExit('Checksum verification failed:\n' + '\n'.join(failures))
    print(f'PASS: {len(expected)} release checksums')


if __name__ == '__main__':
    main()
