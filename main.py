"""Sandbox entrypoint: publish the bind receipt, nothing else.

The grader runs this offline twice and expects byte-identical output,
so the copy is a plain byte-for-byte transfer with fixed permissions.
"""

import json
import os
import shutil


def publish(source=None, target="/output/PREDICTED.json"):
    if source is None:
        source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    # Fail loudly on a malformed bind file instead of shipping it silently;
    # the bytes themselves are copied unchanged for byte-identical reruns.
    with open(source, "rb") as fh:
        raw = fh.read()
    parsed = json.loads(raw.decode("utf-8"))
    if not parsed.get("handle") or not parsed.get("receipt", {}).get("signature"):
        raise SystemExit("PREDICTED.json is missing handle or signed receipt")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(source, target)
    os.chmod(target, 0o644)
    return target


if __name__ == "__main__":
    publish()
