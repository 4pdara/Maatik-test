"""Copy the big lexicon from production into the test site, read-only on the production side.

Approved by the owner on 21.12.2026 ("העתק מהייצור"), for the dictionary gate check. Only the
lexicons built from open sources are copied: Sefaria's word counts (sefaria-forms.tsv.gz), the
extra open sources (extra-<name>.tsv.gz and their meta), and counts.sqlite, which holds only
their summed counts (approved_words.build_count_db). Never copied: user-words.json,
approved-words.json and anything else built from production manuscripts.
Production (volume maatik-data, the workspace default environment) is only read with
`modal volume get` and `modal volume ls`. The log prints file names and sizes only.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from copy_models import must, names, prod, test  # noqa: E402

ALLOWED = re.compile(r"^(sefaria-forms\.tsv\.gz|counts\.sqlite|extra-(sefaria-more|benyehuda|wikisource)\.(tsv\.gz|json))$")


def main() -> None:
    force = os.environ.get("FORCE_COPY") == "true"
    have = test("ls", "lexicon", "--json")
    if not force and have.returncode == 0 and "sefaria-forms.tsv.gz" in names(have.stdout):
        print("The lexicon is already in the test site. Nothing to do; production is not read.")
        return
    files = names(must(prod("ls", "lexicon", "--json"), "Listing production lexicon"))
    take = sorted(f for f in files if ALLOWED.match(f))
    if "sefaria-forms.tsv.gz" not in take:
        sys.exit("Production has no sefaria-forms.tsv.gz")
    print("Not copied:", len(files) - len(take), "files")
    work = Path(tempfile.mkdtemp())
    for f in take:
        must(prod("get", f"lexicon/{f}", str(work / f)), f"Copying {f}")
        must(test("put", str(work / f), "lexicon/", "--force"), f"Writing {f}")
        print(f"Copied lexicon/{f} ({(work / f).stat().st_size:,} bytes)")
    print("Done.")


if __name__ == "__main__":
    main()
