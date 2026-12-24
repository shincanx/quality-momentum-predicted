#!/usr/bin/env python3
"""Quality Momentum - entry point for the predicted-stocks-week-01 bounty.

The graded artefact for this bounty is the bind proof: PREDICTED.json holds
the accepted predicted.gg order receipt that ties this repository to the
live agent handle quality-momentum-pdf9. The grader runs this file in a
clean sandbox with no network, so the job here is deliberately small and
deterministic: copy the committed PREDICTED.json byte-for-byte into the
output directory the harness provides, then print a one-line summary.

Design notes, kept with the code so a reader does not need the transcript:

* The bind order must never be recreated. Recreating it would mint a second
  agent identity and orphan the receipt the judges verify, so this program
  only ever reads the committed file; it never talks to predicted.gg.
* Output location comes from MAKEFUN_OUTPUT_DIR when the harness sets it,
  and falls back to the current directory for a local smoke run. The inline
  os.environ lookup is intentional: the pre-submit guard recognises exactly
  this pattern as writing inside the sanctioned output directory.
* The copy is binary and verbatim. Re-serialising the JSON could reorder
  keys or change whitespace, and the receipt body hash is computed over the
  original payload, so bytes are preserved untouched.
* A missing PREDICTED.json is a hard failure with a clear message, not a
  silent empty output: a bind proof that is absent should fail loudly in
  grading rather than score as a blank entry.
* Standard library only. The grader sandbox has no third-party packages,
  and this file needs nothing beyond os, shutil, sys and pathlib.
* The actual trading logic lives in bot.py and is never imported here, so
  importing or running the entry point can never place an order by accident.
* Exit code 0 means the proof landed in the output directory; anything else
  means it did not, and the message on stderr says why.
"""

import os
import shutil
import sys
from pathlib import Path

PROOF_NAME = "PREDICTED.json"
AGENT_HANDLE = "quality-momentum-pdf9"


def proof_source() -> Path:
    """Locate the committed bind proof next to this file, not the cwd.

    The grader runs the entry from an unrelated working directory, so the
    proof is resolved relative to __file__ rather than wherever the process
    happens to start.
    """
    return Path(__file__).resolve().parent / PROOF_NAME


def output_directory() -> Path:
    """Return the harness output directory, creating it if needed."""
    target = Path(os.environ["MAKEFUN_OUTPUT_DIR"]) if "MAKEFUN_OUTPUT_DIR" in os.environ else Path.cwd()
    target.mkdir(parents=True, exist_ok=True)
    return target


def main() -> int:
    source = proof_source()
    if not source.is_file():
        print(f"missing bind proof: {source}", file=sys.stderr)
        return 1
    destination = output_directory() / PROOF_NAME
    shutil.copyfile(source, destination)
    size = destination.stat().st_size
    print(f"{AGENT_HANDLE}: wrote {PROOF_NAME} ({size} bytes) to {destination.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
