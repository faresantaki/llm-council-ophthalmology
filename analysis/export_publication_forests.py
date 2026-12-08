# SPDX-License-Identifier: MIT
"""Export publication-style main Figures 3–4 from the fitted study tables.

Run reproduce.py first. Requires optional Kaleido and a local Chrome installation.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path

import pandas as pd
import plotly.io as pio
from PIL import Image

import publication_style as publication

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path, default=ROOT / 'results')
    parser.add_argument('--out', type=Path, default=ROOT / 'figures')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    effects = pd.read_csv(args.results / 'original_effects.csv', dtype={'group': str})
    names = json.loads((ROOT / 'configs/models.json').read_text())['MODEL_SHORT_NAMES']
    tiers = {'1': 'Flagship', '2': 'Fast', '3': 'Open'}
    pio.defaults.mathjax = None
    for number, outcome in [(3, 'differential_completeness'), (4, 'management_fidelity')]:
        subset = effects[effects.judge.eq('anthropic/claude-opus-4.6') & effects.outcome.eq(outcome)]
        rows = [dict(tier=tiers[row.group], comparison=names.get(row.comparison, row.comparison),
                     level='pooled' if row.comparison.startswith('Pooled') else 'model',
                     por=row.estimate, ci_lo=row.ci_low, ci_hi=row.ci_high, p=row.p)
                for row in subset.itertuples()]
        figure = publication._build_jama_forest_por(rows, '')
        figure.update_layout(template='plotly_white')
        stem = args.out / f'main_figure_{number:02d}'
        figure.write_json(str(stem) + '.plotly.json')
        for extension in ['pdf', 'svg', 'png']:
            figure.write_image(str(stem) + '.' + extension,
                               scale=4 if extension == 'png' else 1)
        png = Path(str(stem) + '.png')
        with Image.open(BytesIO(png.read_bytes())) as image:
            image.save(png, dpi=(300, 300))
        print(f'Exported main Figure {number}', flush=True)


if __name__ == '__main__':
    main()
