"""Sandbox entrypoint: mirror the bind receipt to /output/PREDICTED.json.

The live bot (bot.py) runs on the entrant's own machine; the grading
sandbox is offline and secret-free, so this only copies the receipt.
"""

import shutil
from pathlib import Path


def main() -> None:
    here = Path(__file__).resolve().parent
    for candidate in (Path("/bot/PREDICTED.json"), here / "PREDICTED.json"):
        if candidate.is_file():
            out = Path("/output")
            out.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(candidate, out / "PREDICTED.json")
            return
    raise SystemExit("PREDICTED.json not found")


if __name__ == "__main__":
    main()
