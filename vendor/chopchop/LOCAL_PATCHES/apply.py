#!/usr/bin/env python
"""Apply the declared CHOPCHOP unified patch with exact before/after checksums."""

from __future__ import print_function

import hashlib
import re
import sys


EXPECTED_BEFORE = "fd4b499c282ff7975ccf8e56122ba362741fc889c25912e0e39dc9faa0a9c671"
EXPECTED_AFTER = "46c8ab28d20f0608e4171652c2e94ad834536cf63a94f4c95b3faf527dd8b4be"
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def apply_unified(source, patch):
    source_lines = source.splitlines(True)
    patch_lines = patch.splitlines(True)
    output = []
    source_index = 0
    index = 2
    while index < len(patch_lines):
        match = HUNK.match(patch_lines[index])
        if match is None:
            raise ValueError("expected unified-diff hunk at line %d" % (index + 1))
        hunk_start = int(match.group(1)) - 1
        if hunk_start < source_index:
            raise ValueError("overlapping unified-diff hunks")
        output.extend(source_lines[source_index:hunk_start])
        source_index = hunk_start
        index += 1
        while index < len(patch_lines) and not patch_lines[index].startswith("@@ "):
            line = patch_lines[index]
            if line.startswith("\\ No newline at end of file"):
                index += 1
                continue
            marker = line[:1]
            content = line[1:]
            if marker == " ":
                if source_index >= len(source_lines) or source_lines[source_index] != content:
                    raise ValueError("patch context mismatch at source line %d" % (source_index + 1))
                output.append(content)
                source_index += 1
            elif marker == "-":
                if source_index >= len(source_lines) or source_lines[source_index] != content:
                    raise ValueError("patch deletion mismatch at source line %d" % (source_index + 1))
                source_index += 1
            elif marker == "+":
                output.append(content)
            else:
                raise ValueError("unsupported unified-diff marker at line %d" % (index + 1))
            index += 1
    output.extend(source_lines[source_index:])
    return b"".join(output)


def main(argv):
    if len(argv) != 3:
        raise SystemExit("usage: apply.py TARGET PATCH")
    target_path, patch_path = argv[1:]
    with open(target_path, "rb") as handle:
        source = handle.read()
    if digest(source) != EXPECTED_BEFORE:
        raise SystemExit("refusing to patch unexpected CHOPCHOP source")
    with open(patch_path, "rb") as handle:
        patched = apply_unified(source, handle.read())
    if digest(patched) != EXPECTED_AFTER:
        raise SystemExit("patched CHOPCHOP checksum does not match declaration")
    with open(target_path, "wb") as handle:
        handle.write(patched)
    print("patched chopchop.py %s" % EXPECTED_AFTER)


if __name__ == "__main__":
    main(sys.argv)
