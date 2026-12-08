# SPDX-License-Identifier: MIT
"""Command-line entry point for the reported study protocols."""
import argparse
import json
from pathlib import Path

from .protocol import EXPERIMENTS, plan, prepare
from .run import generate, judge


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('Must be positive')
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('plan', 'generate'):
        command = commands.add_parser(name)
        command.add_argument('--experiment', choices=EXPERIMENTS, required=True)
        command.add_argument('--case-ids', nargs='+', type=positive_int,
                             help='Optional vignette IDs for a small execution check; omit for all 100')
        if name == 'generate':
            command.add_argument('--out', type=Path, required=True)
            command.add_argument('--max-calls', type=positive_int, required=True,
                                 help='Cumulative attempted API calls allowed in this run folder, including retries')
    command = commands.add_parser('judge')
    command.add_argument('--out', type=Path, required=True)
    command.add_argument('--max-calls', type=positive_int, required=True,
                         help='Cumulative budget including preceding generation and judging attempts')
    args = parser.parse_args()
    if args.command == 'plan':
        prepared = prepare(args.experiment, args.case_ids)
        print(json.dumps({'experiment': args.experiment,
                          **plan(prepared['config'], prepared['cases']),
                          'generation_parameters': prepared['config']['generation'],
                          'judges': prepared['config']['judges']}, indent=2))
    elif args.command == 'generate':
        generate(args.experiment, args.out, args.max_calls, args.case_ids)
    else:
        judge(args.out, args.max_calls)


if __name__ == '__main__':
    main()
