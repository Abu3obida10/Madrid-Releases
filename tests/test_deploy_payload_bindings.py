"""A payload without HUB or LIVE is refused before it is uploaded.

Owner 2026-12-18 03:01 Cairo: version c455a47b (2026-12-17T03:22:26Z) went out with GH_TOKEN and PUBLISH_KEY only
and the lane ran without its durable object and its KV for 118 s. The guard has to run on the bytes that are about
to be sent, so this test builds those bytes and asserts the refusal, and asserts that the real payload passes.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHECK = os.path.join(ROOT, "scripts", "check_deploy_bindings.py")


def payload(bindings, boundary="--b1"):
    meta = {"main_module": "worker.js", "bindings": bindings}
    return (boundary + "\n"
            'Content-Disposition: form-data; name="metadata"\n'
            "Content-Type: application/json\n\n" + json.dumps(meta) + "\n" +
            boundary + "\n"
            'Content-Disposition: form-data; name="worker.js"\n\n'
            "console.log(1)\n" + boundary + "--\n")


GOOD = [
    {"type": "durable_object_namespace", "name": "HUB", "class_name": "Hub", "namespace_id": "c95d9d8a"},
    {"type": "kv_namespace", "name": "LIVE", "namespace_id": "040c4b40"},
    {"type": "secret_text", "name": "GH_TOKEN"},
]


class DeployBindings(unittest.TestCase):
    def run_check(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".deployed", delete=False, encoding="utf-8") as fh:
            fh.write(text)
            path = fh.name
        try:
            return subprocess.run([sys.executable, CHECK, "--payload", path],
                                  capture_output=True, text=True)
        finally:
            os.unlink(path)

    def test_a_payload_without_the_two_bindings_is_refused(self):
        r = self.run_check(payload([{"type": "secret_text", "name": "GH_TOKEN"},
                                    {"type": "secret_text", "name": "PUBLISH_KEY"}]))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("HUB", r.stderr)
        self.assertIn("LIVE", r.stderr)

    def test_a_durable_object_without_a_namespace_id_is_refused(self):
        bindings = [dict(GOOD[0]), dict(GOOD[1])]
        del bindings[0]["namespace_id"]
        r = self.run_check(payload(bindings))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("HUB carries no namespace_id", r.stderr)

    def test_a_payload_with_both_bindings_passes(self):
        r = self.run_check(payload(GOOD))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("HUB=durable_object_namespace", r.stdout)

    def test_the_committed_payload_passes(self):
        path = os.path.join(ROOT, "worker", "madrid-live.deployed")
        if not os.path.exists(path):
            self.skipTest("no committed payload in this tree")
        r = subprocess.run([sys.executable, CHECK, "--payload", path], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
