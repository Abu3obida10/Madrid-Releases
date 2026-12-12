"""A build lane that writes to `--out` publishes a file the scan must see.

2026-12-12 (parent): build_prayer_times.py writes `open(args.out, "w")` and declares `--out` with
default="prayer_times.json". The scanner followed string literals and simple name bindings, so the file it publishes
had no writer as far as the guard could see - and the guard exists to find exactly that.
"""
import os
import tempfile
import unittest

from scripts import check_every_written_file_has_a_reader as G


class APathFromTheCommandLineHasAWriter(unittest.TestCase):
    def test_an_out_default_counts_as_a_written_file(self):
        src = (
            'import argparse, json\n'
            'def main(argv=None):\n'
            '    p = argparse.ArgumentParser()\n'
            '    p.add_argument("--out", default="some_published.json")\n'
            '    a = p.parse_args(argv)\n'
            '    with open(a.out, "w", encoding="utf-8") as h:\n'
            '        json.dump({}, h)\n'
        )
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'a_builder.py')
            open(path, 'w', encoding='utf-8').write(src)
            writes, _ = G.scan(path)
        self.assertIn('some_published.json', writes)

    def test_a_non_json_default_is_not_a_published_file(self):
        src = (
            'import argparse\n'
            'def main(argv=None):\n'
            '    p = argparse.ArgumentParser()\n'
            '    p.add_argument("--log", default="run.log")\n'
            '    a = p.parse_args(argv)\n'
            '    open(a.log, "w").write("x")\n'
        )
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'a_builder.py')
            open(path, 'w', encoding='utf-8').write(src)
            writes, _ = G.scan(path)
        self.assertNotIn('run.log', writes)

    def test_the_real_builder_is_seen(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'scripts', 'build_prayer_times.py')
        writes, _ = G.scan(path)
        self.assertIn('prayer_times.json', writes)


if __name__ == '__main__':
    unittest.main()
