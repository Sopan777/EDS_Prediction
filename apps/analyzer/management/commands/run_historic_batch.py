"""python manage.py run_historic_batch [--workspace both] [--folds 5] [--ruleset file.json]"""
from pathlib import Path

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Run the complaint-grouped historic batch test and write historic_batch_latest.xlsx to EDAX_OUTPUT_DIR"

    def add_arguments(self, parser):
        parser.add_argument("--workspace", default="both", choices=["cri", "crin", "both"])
        parser.add_argument("--folds", type=int, default=5)
        parser.add_argument("--ruleset", default=None, help="CRIN rule set overrides JSON")
        parser.add_argument("--out", default=None)

    def handle(self, *args, **opts):
        from django.conf import settings
        from training.run_historic_batch import main

        OUT = settings.EDAX_OUTPUT_DIR

        argv = ["--workspace", opts["workspace"], "--folds", str(opts["folds"]), "--out", opts["out"] or str(OUT)]
        if opts["ruleset"]:
            argv += ["--ruleset", opts["ruleset"]]
        rc = main(argv)
        self.stdout.write(self.style.SUCCESS(f"workbook written: {Path(opts['out'] or OUT) / 'historic_batch_latest.xlsx'}"))
        return None if rc == 0 else self.stderr.write("batch failed")
