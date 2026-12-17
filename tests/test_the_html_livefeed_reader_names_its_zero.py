"""The HTML live-feed reader says which zero it saw.

Owner 2026-12-17 (parent 09:32 EET). The reader refused a zero already, but it printed `no card on the page` for
both a page whose markup changed (match cards present, none matched) and a page with no card at all. `parse_state`
names the difference and the count of `<article` blocks is the evidence, taken before the reader's own selectors run.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
READER = os.path.join(HERE, '..', 'scripts', 'read_livefeed_card.py')


def _run(html):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'page.html')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(html)
        p = subprocess.run([sys.executable, READER, '--from-html', path], capture_output=True, text=True)
        return p.returncode, p.stdout


def test_a_page_with_cards_that_parsed_nothing_is_a_parse_failure():
    code, out = _run('<html><article class="sch-match">nothing this reader knows</article></html>')
    assert code == 2, (code, out)
    doc = json.loads(out.strip().splitlines()[-1])
    assert doc['parse_state'] == 'parse_failed', doc
    assert doc['candidates']['articles'] == 1, doc


def test_a_page_with_no_card_at_all_is_an_empty_page():
    code, out = _run('<html><body>no cards here</body></html>')
    assert code == 2, (code, out)
    doc = json.loads(out.strip().splitlines()[-1])
    assert doc['parse_state'] == 'empty_page', doc
    assert doc['candidates']['articles'] == 0, doc
