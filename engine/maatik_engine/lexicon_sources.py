"""More word forms for the lexicon of the doubt marks (doubt.py), from texts whose licence allows it.

The Sefaria lexicon (one Hebrew version per title, modal_app.build_lexicon) misses words: a
correct word it lacks gets "not in the lexicon", which alone can make it red. These sources add
forms. Only counts of word forms are kept, never the texts. Each source is its own file,
/data/lexicon/extra-<name>.tsv.gz, with its own meta, so each can be weighed and dropped alone.

Sources (checked 13.12.2026):
- sefaria-more: the other Hebrew versions of Sefaria's titles (other editions, other spellings),
  only those whose own licence field says Public Domain, CC0, CC-BY or CC-BY-SA.
- benyehuda: Project Ben-Yehuda's public-domain dump (github.com/projectbenyehuda/public_domain_dump),
  "All these works are in the public domain"; plain text without niqqud.
- wikisource: Hebrew Wikisource (he.wikisource.org), the main namespace of the latest dump;
  CC BY-SA 4.0 (the old texts themselves are in the public domain). Wiki markup is removed.
"""
from __future__ import annotations

import bz2
import io
import json
import re
import time
import urllib.request
import zipfile
from collections import Counter
from typing import Callable, Iterable

from .doubt import count_forms

UA = {"User-Agent": "maatik-lexicon/1.0 (word counts for a Hebrew manuscript tool)"}
OPEN_LICENCES = re.compile(r"^(public\s*domain|pd|cc0|cc[-\s]?by(?:[-\s]?sa)?(?:[-\s]?[\d.]+)?)$", re.I)


def _get(url: str, timeout: int = 300) -> bytes:
    for k in range(3):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()
        except Exception:  # noqa: BLE001 - try again
            if k == 2:
                raise
            time.sleep(3 * (k + 1))
    return b""


def _flatten(x) -> Iterable[str]:
    if isinstance(x, str):
        yield x
    elif isinstance(x, list):
        for y in x:
            yield from _flatten(y)
    elif isinstance(x, dict):
        for y in x.values():
            yield from _flatten(y)


def open_licence(lic: str | None) -> bool:
    return bool(lic) and bool(OPEN_LICENCES.match(lic.strip()))


# ---------------------------------------------------------------- Sefaria, the other versions
def sefaria_more(log: Callable[[str], None] = print) -> tuple[Counter, dict]:
    import concurrent.futures as cf

    books = json.loads(_get("https://raw.githubusercontent.com/Sefaria/Sefaria-Export/master/books.json"))["books"]
    first, rest = set(), []
    for b in books:
        if b.get("language") != "Hebrew" or not b.get("json_url"):
            continue
        if b.get("txt_url") and b["title"] not in first:
            first.add(b["title"])  # the version build_lexicon already counted
            continue
        if b.get("versionTitle") == "merged":
            continue  # a merge of versions counted here anyway
        rest.append(b["json_url"])

    def one(url: str):
        try:
            d = json.loads(_get(url, 120))
        except Exception:  # noqa: BLE001
            return None, "failed"
        lic = d.get("license")
        if not open_licence(lic):
            return None, (lic or "none")
        return count_forms("\n".join(_flatten(d.get("text")))), lic

    total, lic_used, lic_skipped, failed = Counter(), Counter(), Counter(), 0
    with cf.ThreadPoolExecutor(16) as ex:
        for c, lic in ex.map(one, rest):
            if lic == "failed":
                failed += 1
            elif c is None:
                lic_skipped[lic] += 1
            else:
                total.update(c)
                lic_used[lic] += 1
    meta = {"versions_seen": len(rest), "versions_used": sum(lic_used.values()), "failed": failed,
            "licences_used": dict(lic_used), "licences_skipped": dict(lic_skipped.most_common(12))}
    return total, meta


# ---------------------------------------------------------------- Project Ben-Yehuda
def benyehuda(log: Callable[[str], None] = print) -> tuple[Counter, dict]:
    api = "https://api.github.com/repos/projectbenyehuda/public_domain_dump"
    tried, total, files = [], Counter(), 0
    # The dump: a zip per format in the latest release, or in the repository itself.
    assets = []
    try:
        rel = json.loads(_get(api + "/releases/latest", 60))
        assets = [(a["name"], a["browser_download_url"]) for a in rel.get("assets", [])]
    except Exception:  # noqa: BLE001
        pass
    if not assets:
        root = json.loads(_get(api + "/contents/", 60))
        assets = [(x["name"], x["download_url"]) for x in root if x["name"].endswith(".zip") and x.get("download_url")]
    assets.sort(key=lambda a: (0 if "stripped" in a[0] else 1 if "txt" in a[0] else 2))
    if not assets:
        raise RuntimeError("no zip found in the Ben-Yehuda dump")
    name, url = assets[0]
    tried.append(name)
    z = zipfile.ZipFile(io.BytesIO(_get(url, 1800)))
    for info in z.infolist():
        if info.is_dir() or not info.filename.lower().endswith((".txt", ".html", ".htm")):
            continue
        total.update(count_forms(z.read(info).decode("utf-8", "replace")))
        files += 1
    return total, {"zip": name, "files": files, "licence": "public domain (Project Ben-Yehuda)"}


# ---------------------------------------------------------------- Hebrew Wikisource
_TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
_REF = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", re.S)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_FILE = re.compile(r"\[\[(?:קובץ|תמונה|File|Image|קטגוריה|Category):[^\]]*\]\]", re.I)
_LINK = re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]")
_EXT = re.compile(r"\[https?://\S+\s*([^\]]*)\]")
_TAGS = re.compile(r"<[^>]+>")
_TABLE = re.compile(r"^\s*[{|!].*$", re.M)


def strip_wiki(t: str) -> str:
    t = _COMMENT.sub(" ", t)
    t = _REF.sub(" ", t)
    for _ in range(4):  # nested templates, from the inside out
        t2 = _TEMPLATE.sub(" ", t)
        if t2 == t:
            break
        t = t2
    t = _FILE.sub(" ", t)
    t = _LINK.sub(r"\1", t)
    t = _EXT.sub(r"\1", t)
    t = _TABLE.sub(" ", t)
    return _TAGS.sub(" ", t).replace("'''", "").replace("''", "")


def wikisource(log: Callable[[str], None] = print) -> tuple[Counter, dict]:
    import xml.etree.ElementTree as ET

    url = "https://dumps.wikimedia.org/hewikisource/latest/hewikisource-latest-pages-articles.xml.bz2"
    req = urllib.request.Request(url, headers=UA)
    total, pages, size = Counter(), 0, 0
    with urllib.request.urlopen(req, timeout=600) as r:
        stream = bz2.BZ2File(r)
        ns, text = None, None
        for _, el in ET.iterparse(stream, events=("end",)):
            tag = el.tag.rsplit("}", 1)[-1]
            if tag == "ns":
                ns = el.text
            elif tag == "text":
                text = el.text or ""
            elif tag == "page":
                if ns == "0" and text and not text.lstrip().upper().startswith("#REDIRECT") \
                        and not text.lstrip().startswith("#הפניה"):
                    total.update(count_forms(strip_wiki(text)))
                    pages += 1
                    size += len(text)
                ns, text = None, None
                el.clear()
    return total, {"pages": pages, "megabytes_read": size // 1_000_000,
                   "licence": "CC BY-SA 4.0 (Wikisource); counts of word forms only"}


SOURCES = {"sefaria-more": sefaria_more, "benyehuda": benyehuda, "wikisource": wikisource}
