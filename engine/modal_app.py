"""Thin Modal wrapper around maatik_engine.

Deployed by .github/workflows/deploy-engine.yml (the cloud session cannot
reach Modal's gRPC API). After deployment everything goes through the HTTPS
API below, with `Authorization: Bearer <token>` (see maatik_engine/auth.py).

Storage: one Modal Volume, mounted at /data:
    /data/manuscripts/<slug>/manuscript.json         name, source, split, active_model
    /data/manuscripts/<slug>/pages/<nnnn>.jpg        original scan, never changed
    /data/manuscripts/<slug>/pages/<nnnn>.json       page JSON, the source of truth
    /data/manuscripts/<slug>/pages/<nnnn>.<model>.alto.xml   raw engine output
    /data/manuscripts/<slug>/models/v<k>/            calibrated model versions + metrics.json
    /data/manuscripts/<slug>/runs.jsonl, runs.d/     every run: kind, duration, estimated cost (runlog)
"""

import json
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import modal

from maatik_engine import BASE_MODELS, DEFAULT_MODEL
from maatik_engine.test_environment import check_deploy_environment
from maatik_engine.page_index import PageIndex
from maatik_engine.train_lines import TrainLines

# Maatik-test: refuse to deploy or run anywhere but the separate Modal environment.
check_deploy_environment()

APP_NAME = "maatik-test-engine"
VOLUME_NAME = "maatik-test-data"
API_SECRET_NAME = "maatik-test-engine-api"
# Paths inside the container. Where they go into the image or a mount they are written
# with .as_posix(): deploying from Windows would otherwise write them with backslashes.
DATA = Path("/data")
SHARED = DATA / "models"  # the general model and the script-type models
LEXICON = DATA / "lexicon" / "sefaria-forms.tsv.gz"  # word forms counted in Sefaria's Hebrew texts
# More forms from open sources (maatik_engine/lexicon_sources.py, engine/scripts/build_extra_lexicon.py).
EXTRA_LEXICONS = ["sefaria-more", "benyehuda", "wikisource"]
# The words the person added to the dictionary ("הוסף למילון" in the editor): never marked.
USER_WORDS = DATA / "lexicon" / "user-words.json"
MODELS = Path("/models")
ASSETS = Path("/assets")

# Feasibility test (c) material, pinned by hash.
# CC0 text lines (Tsel HaOlam, Amsterdam 1733), HeOCR htext release on Zenodo 24521432.
TSEL_ZIP_URL = "https://zenodo.org/records/24521432/files/htext-tsel-haolam-v1.zip?download=1"
TSEL_ZIP_SHA256 = "c3fa59e87e4d7cfcf5d069a0add9a4b811dff9cfb08cbb8d65e60f6b7024c39b"
# Frank Ruhl Libre Regular (SIL OFL 1.1) from Google Fonts, used only to render those lines.
FONT_URL = "https://fonts.gstatic.com/s/frankruhllibre/v23/j8_96_fAw7jrcalD7oKYNX0QfAnPcbzNEEB7OoicBw7FYVqQ.ttf"
FONT_SHA256 = "89478e290c257456eb61d846bea77ab06d944f09c7f84000c4fd8cdedde6845a"

# Recognition worker size. Prices from modal.com/pricing, read 25.11.2026:
# CPU $0.0000131 per physical core per second, memory $0.00000222 per GiB per second.
WORKER_CPU = 2.0
WORKER_MEMORY_MIB = 4096
# Calibration (training) worker for the experiments that still train on CPU.
TRAIN_CPU = 8.0
TRAIN_MEMORY_MIB = 8192
USD_PER_CORE_SEC = 0.0000131
USD_PER_GIB_SEC = 0.00000222
# "Improve the model" and the shared models train on a T4 (measured 01.12.2026 on toledano-rh,
# experiments/gpu_vs_cpu: the same CER as 8 CPU cores, about 17 s per epoch every run, while
# the CPU took between 140 and 965 s per epoch from run to run). Reading the test lines
# before and after stays on the CPU cores beside it.
GPU_TYPE = "T4"
GPU_TRAIN_CPU = 4.0
GPU_TRAIN_MEMORY_MIB = 8192
USD_PER_GPU_SEC = {"T4": 0.000164}  # modal.com/pricing, read 01.12.2026
GPU_DEVICE = "cuda:0"

BASE_MODEL_DOWNLOADS = [
    cmd
    for key, m in BASE_MODELS.items()
    for cmd in (
        # Python API, not the `hf` CLI: the CLI crashes on exit with kraken's pinned click.
        "python -c \"from huggingface_hub import hf_hub_download; "
        f"hf_hub_download(repo_id='{m['repo']}', filename='{m['filename']}', "
        f"revision='{m['revision']}', local_dir='{(MODELS / key).as_posix()}')\"",
        f"echo '{m['sha256']}  {(MODELS / key / m['filename']).as_posix()}' | sha256sum -c -",
    )
]

image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install(
        "torch==2.14.0",
        "torchvision==0.29.1",
        index_url="https://download.pytorch.org/whl/cpu",
    )
    .uv_pip_install("kraken==7.2", "fastapi==0.165.0", "huggingface_hub==0.36.2", "opencv-python-headless==4.14.0.94",
                    "python-docx==1.2.0", "rapidfuzz==3.14.6", "transformers==4.57.1",
                    "anthropic==2.19.0")  # anthropic: proofread_compare (test site)
    .run_commands(*BASE_MODEL_DOWNLOADS)
    # BEREL, the rabbinic-Hebrew language model behind the doubt marks (maatik_engine/doubt.py).
    .run_commands(
        "python -c \"from huggingface_hub import hf_hub_download; "
        + "; ".join(f"hf_hub_download(repo_id='dicta-il/BEREL_3.0', filename='{f}', "
                    f"revision='25dc07f2e622ba14eeea6c026eaa54f3586ceabf', local_dir='{(MODELS / 'berel').as_posix()}')"
                    for f in ("config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json", "vocab.txt"))
        + "\""
    )
    .apt_install("libfribidi0", "curl")
    .run_commands(
        f"mkdir -p {ASSETS.as_posix()}",
        f"curl -sSfL -o {ASSETS.as_posix()}/tsel.zip '{TSEL_ZIP_URL}'",
        f"echo '{TSEL_ZIP_SHA256}  {ASSETS.as_posix()}/tsel.zip' | sha256sum -c -",
        f"curl -sSfL -o {ASSETS.as_posix()}/FrankRuhlLibre-Regular.ttf '{FONT_URL}'",
        f"echo '{FONT_SHA256}  {ASSETS.as_posix()}/FrankRuhlLibre-Regular.ttf' | sha256sum -c -",
    )
    .add_local_python_source("maatik_engine")
)

# The training image: the same pins, but torch 2.14.0 from PyPI, which is the CUDA 13.0 build
# (it has kernels for the T4, sm_75). Only what training and measuring need.
gpu_train_image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("torch==2.14.0", "torchvision==0.29.1")
    .uv_pip_install("kraken==7.2", "huggingface_hub==0.36.2")
    .run_commands(*BASE_MODEL_DOWNLOADS)
    .apt_install("libfribidi0")
    .add_local_python_source("maatik_engine")
)

# The owner's assistant (maatik_engine/assistant.py): light, only what it needs.
assistant_image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("anthropic==2.19.0", "pillow==12.0.0", "rapidfuzz==3.14.6", "python-docx==1.2.0")
    .add_local_python_source("maatik_engine")
)
ASSISTANT_SECRET_NAME = "maatik-test-anthropic"  # ANTHROPIC_API_KEY, written by deploy-engine.yml
ASSISTANT_USAGE = DATA / "assistant" / "usage.jsonl"

app = modal.App(APP_NAME, image=image)
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_IMAGE_BYTES = 40 * 1024 * 1024
PROGRESS_SECONDS = 20.0  # at most this long on pages not summed up yet, in one visit to the home page


def _page_dir(slug: str) -> Path:
    return DATA / "manuscripts" / slug / "pages"


def _estimate_usd(seconds: float, cpu: float = WORKER_CPU, memory_mib: int = WORKER_MEMORY_MIB,
                  gpu: str | None = None) -> float:
    per_sec = cpu * USD_PER_CORE_SEC + (memory_mib / 1024) * USD_PER_GIB_SEC + USD_PER_GPU_SEC.get(gpu or "", 0.0)
    return round(seconds * per_sec, 6)


def _log_run(slug: str, record: dict, *, path: Path | None = None) -> None:
    """One record of the run log (maatik_engine.runlog: a file per record, so parallel
    containers do not overwrite one another's records)."""
    from maatik_engine import runlog

    runlog.write(path or DATA / "manuscripts" / slug / "runs.jsonl", record)


def _start_run(slug: str, record: dict, *, path: Path | None = None) -> None:
    """Log the start right away, so a run killed by a timeout still leaves a trace."""
    import uuid

    record.setdefault("run_id", uuid.uuid4().hex[:12])
    _log_run(slug, dict(record, status="started"), path=path)
    volume.commit()


def _ms_dir(slug: str) -> Path:
    return DATA / "manuscripts" / slug


def _read_json(p: Path, default=None):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def _write_json(p: Path, data) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _user_words() -> dict[str, dict]:
    """{form: {"at": ..., "by": ...}} of the words the person added to the dictionary."""
    return {w["w"]: w for w in (_read_json(USER_WORDS, {}) or {}).get("words", [])}


def _approved_path() -> Path:
    return USER_WORDS.with_name("approved-words.json")


# Which words of approved lines go into the dictionary by themselves (approved_words.py): those the
# lexicons (Sefaria and the extra sources) have at most max_count times, and only for the pages of
# their own manuscript (scope "manuscript") or for every manuscript ("all").
APPROVED_RULE = {"max_count": 49, "scope": "manuscript"}


def _counts_db() -> Path:
    return LEXICON.with_name("counts.sqlite")


def _approved_filter(forms) -> list[str]:
    """The forms that go into the dictionary by APPROVED_RULE. None go in until the counts file
    (build_lexicon_counts) exists: without it a common word could hide real misreadings."""
    from maatik_engine import approved_words as aw

    forms = sorted(set(forms))
    if not forms or not _counts_db().exists():
        return []
    c = aw.lexicon_counts(_counts_db(), forms)
    return [f for f in forms if c[f] <= APPROVED_RULE["max_count"]]


def _approved_rebuild() -> dict:
    """The index of approved words, made again from every page (file reads only, no model).
    Keeps the words the person took out."""
    from maatik_engine import approved_words as aw

    old = _read_json(_approved_path(), None) or aw.empty()
    index = {**aw.empty(), "removed": old.get("removed", {})}
    found = {(d.parent.name, int(f.stem)): aw.page_forms(_read_json(f))
             for d in sorted((DATA / "manuscripts").glob("*/pages"))
             for f in sorted(d.glob("[0-9][0-9][0-9][0-9].json"))}
    keep = set(_approved_filter(f for fs in found.values() for f in fs))
    for (slug, page), fs in found.items():
        index = aw.set_page(index, slug, page, [f for f in fs if f in keep])
    index["built_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _approved_path().parent.mkdir(parents=True, exist_ok=True)
    _write_json(_approved_path(), index)
    return index


def _approved_index() -> dict:
    """The index of approved words; made from all pages the first time it is needed."""
    index = _read_json(_approved_path(), None)
    return index if index is not None else _approved_rebuild()


def _learning_refresh(slug: str) -> None:
    """The manuscript's three lists for the AI check (maatik_engine/learning.py) built again from
    its approved lines and the AI's earlier checks. A failure never fails the save that called it:
    the next save, or the next AI check, builds them again. The caller commits the volume."""
    from maatik_engine import learning as ln

    try:
        if _ms_dir(slug).exists():
            ln.refresh(_ms_dir(slug))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"learning_refresh_failed": type(e).__name__, "slug": slug}))


def _approved_refresh(slug: str, page: int | None = None) -> None:
    """After a page was saved, deleted or restored: its entry made again from the page as it is
    now (a whole manuscript's entries dropped when page is None and the manuscript is gone).
    The caller commits the volume."""
    from maatik_engine import approved_words as aw

    index = _read_json(_approved_path(), None)
    if index is None:
        _approved_rebuild()
        return
    if page is None:
        index = aw.drop_manuscript(index, slug)
    else:
        index = aw.set_page(index, slug, page,
                            _approved_filter(aw.page_forms(_read_json(_page_dir(slug) / f"{page:04d}.json"))))
    _write_json(_approved_path(), index)


def _dictionary_words(slug: str) -> set[str]:
    """Every word the editor does not mark on a page of this manuscript: added by hand, or in an
    approved line (of this manuscript, or of any, by APPROVED_RULE)."""
    from maatik_engine import approved_words as aw

    scope = slug if APPROVED_RULE["scope"] == "manuscript" else None
    return set(_user_words()) | aw.known(_approved_index(), scope)


def _extra_lexicons() -> list[dict[str, int]]:
    from maatik_engine import doubt

    return [doubt.load_lexicon(p) for n in EXTRA_LEXICONS
            if (p := LEXICON.with_name(f"extra-{n}.tsv.gz")).exists()]


def _own_words(slug: str) -> dict[str, int]:
    """The forms of a manuscript's approved lines (its names and spellings), counted."""
    from collections import Counter

    from maatik_engine import doubt
    from maatik_engine.metrics import normalize as _norm

    return dict(Counter(doubt.form(w) for f0 in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))
                        for l in (_read_json(f0) or {}).get("lines", []) if l.get("status") == "approved"
                        for w in _norm(l.get("text") or "").split(" ") if w))


def _page_is_untouched(page: dict | None) -> bool:
    return page is None or (not page.get("removed_lines")
                            and all(l["status"] == "pending" and l["source"] == "engine" for l in page["lines"]))


def _untouched_pages(slug: str) -> list[int]:
    """Pages with a scan whose page JSON is missing or has no human work in it."""
    return [int(img.stem) for img in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].jpg"))
            if _page_is_untouched(_read_json(img.with_suffix(".json")))]


def _approved_train_lines(slug: str) -> int:
    """Approved lines on training pages: what the next calibration would learn from."""
    m = _read_json(_ms_dir(slug) / "manuscript.json", {})
    test = set((m.get("split") or {}).get("test", []))
    n = 0
    for f in _page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"):
        if int(f.stem) in test:
            continue
        pg = _read_json(f) or {"lines": []}
        n += sum(l["status"] == "approved" and l["text"].strip() != "" for l in pg["lines"])
    return n


def _training_progress(slug: str) -> list[dict]:
    """Epochs finished by a calibration that is still running, read from the
    checkpoint files ketos writes (checkpoint_<epoch>-<validation accuracy>.ckpt)."""
    models = _ms_dir(slug) / "models"
    running = [v for v in models.glob("v*") if v.is_dir() and not (v / "metrics.json").exists()]
    if not running:
        return []
    v = max(running, key=lambda p: int(p.name[1:]) if p.name[1:].isdigit() else 0)
    out = []
    for f in v.glob("checkpoint_*.ckpt"):
        m = re.match(r"checkpoint_(\d+)-([0-9.]+)\.ckpt$", f.name)
        if m:
            out.append({"epoch": int(m.group(1)) + 1, "val_accuracy": float(m.group(2))})
    return sorted(out, key=lambda e: e["epoch"])


@app.function(
    volumes={DATA.as_posix(): volume}, cpu=WORKER_CPU, memory=WORKER_MEMORY_MIB, timeout=1800
)
def recognize(slug: str, page: int, model: str = "active") -> dict:
    """Recognise one page. model: a base model key, or "active" (the manuscript's
    calibrated model if there is one, else the default base model). Writes the
    page JSON unless someone has already worked on that page."""
    from maatik_engine import autofix
    from maatik_engine import pagejson as pj
    from maatik_engine.calibrate import active_model_path
    from maatik_engine.recognize import recognize_page

    t0 = time.monotonic()
    volume.reload()
    pages = _page_dir(slug)
    img = pages / f"{page:04d}.jpg"
    if not img.exists():
        raise FileNotFoundError(f"{slug}/{page:04d}.jpg not found")
    if model == "active":
        from maatik_engine import shared

        manuscript = _read_json(_ms_dir(slug) / "manuscript.json", {})
        # The manuscript's own model, else its script type's, else the general model, else the base.
        start, start_label = shared.fallback(SHARED, manuscript, MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"],
                                             f"base:{DEFAULT_MODEL}")
        weights, name = active_model_path(_ms_dir(slug), manuscript, start)
        model_version = name if name != "base" else start_label
        alto_name = f"{page:04d}.active.alto.xml"
    elif model in BASE_MODELS:
        weights, model_version = MODELS / model / BASE_MODELS[model]["filename"], f"base:{model}"
        alto_name = f"{page:04d}.{model}.alto.xml"
    elif model.startswith("ms:"):
        # Another manuscript's calibrated model (see shared.may_borrow for when this is allowed).
        from maatik_engine import shared

        src = model[3:]
        if not SLUG_RE.match(src):
            raise ValueError(f"bad manuscript {src}")
        source = _read_json(_ms_dir(src) / "manuscript.json", {})
        if not shared.may_borrow(_read_json(_ms_dir(slug) / "manuscript.json", {}), src, source):
            raise PermissionError(f"{slug} may not use the model of {src}")
        weights, name = active_model_path(_ms_dir(src), source, Path("/nonexistent"))
        if name == "base":
            raise ValueError(f"{src} has no calibrated model")
        model_version = f"{src}:{name}"
        alto_name = f"{page:04d}.{src}.{name}.alto.xml"
    else:
        raise ValueError(f"unknown model {model}")
    record = {
        "kind": "recognize",
        "slug": slug,
        "page": page,
        "model": model_version,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "worker": {"cpu": WORKER_CPU, "memory_mib": WORKER_MEMORY_MIB},
    }
    _start_run(slug, record)
    try:
        from maatik_engine import segtrain

        # Our own line finder when one is active (trained from the pages marked "lines found
        # right" and better than Kraken's default on the pages set aside), else Kraken's default.
        seg_model = segtrain.active_model(SHARED)
        summary = recognize_page(img, pages / alto_name, weights, threads=int(WORKER_CPU), device="cpu",
                                 seg_model=seg_model)
        record["line_finder"] = seg_model.parent.name if seg_model else "kraken:blla"
        page_json = pages / f"{page:04d}.json"
        if model == "active" or not page_json.exists():
            current = _read_json(page_json)
            if _page_is_untouched(current):
                new = pj.from_kraken_alto((pages / alto_name).read_text(encoding="utf-8"),
                                          img.name, model_version)
                if SPLIT_COLUMNS_ON_RECOGNIZE:
                    try:
                        summary["columns"] = autofix.split_columns_into(new, img, weights, model_version, threads=int(WORKER_CPU))
                    except Exception as e:  # noqa: BLE001 - the page as found is fine; note and go on
                        summary["columns"] = {"error": str(e)[:300]}
                if ADD_MISSING_ON_RECOGNIZE:
                    try:
                        summary["missing"] = autofix.add_missing_into(new, img, weights, model_version, threads=int(WORKER_CPU))
                    except Exception as e:  # noqa: BLE001 - the page as found is fine; note and go on
                        summary["missing"] = {"error": str(e)[:300]}
                if SIDEWAYS_ON_RECOGNIZE:
                    try:
                        summary["sideways"] = _read_sideways_into(new, img, weights, model_version)
                    except Exception as e:  # noqa: BLE001 - the page itself is fine; note and go on
                        summary["sideways"] = {"error": str(e)[:300]}
                if current:
                    new["revision"] = current["revision"] + 1
                _write_json(page_json, new)
                summary["page_json"] = "written"
                # Doubt marking is not started here any more (the owner, 15.12.2026: a separate
                # button, admins only): it was most of what reading a page cost (BEREL and a
                # second reading on 8 cores; the 470 library pages cost about 8.7$ with it).
                if DOUBT_ON_RECOGNIZE and LEXICON.exists():
                    summary["doubt_job"] = doubt_pages.spawn(slug, [page]).object_id
                # A signature found with no text: its printed reading, copied from the scan by
                # Claude (fill_signatures; nothing approved). About 5 cents for a page.
                if any(l.get("region") == "signature" and not (l.get("text") or "").strip() for l in new["lines"]):
                    summary["signatures_job"] = fill_signatures.spawn(slug, [page], "auto").object_id
            else:
                summary["page_json"] = "kept (page already proofread)"
        try:  # the lighter copy for the screen, so the first to open the page does not wait for it
            from maatik_engine import scancopy

            scancopy.make_read_copy(pages / f"{page:04d}.jpg")
        except Exception as e:  # noqa: BLE001 - made when the page is opened
            print(f"read copy not made: {type(e).__name__}")
        record.update(status="ok", summary=summary)
    except Exception as e:  # noqa: BLE001 - record the failure, then re-raise
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds))
        _log_run(slug, record)
        volume.commit()
    _guess_writer_once(slug, page)
    return record


# Checked 09.12.2026 (survey_sideways, dry run on all 178 pages): 9 pages had a heap of specks;
# the turned reading took 2 (Iggerot 2 pages 13 and 16: 0.91 and 0.90 confidence against 0.50
# and 0.54 the other way) and found no line on the other 7.
SIDEWAYS_ON_RECOGNIZE = True


def _read_sideways_into(page: dict, img: Path, weights: Path, model_version: str) -> dict:
    """Sideways writing on a page (maatik_engine/sideways.py): margin lines added in place when
    much of the ink is in no line and a turned cut-out reads as real lines."""
    import tempfile

    from maatik_engine import sideways

    if not sideways.speck_areas(page):
        return {"areas": [], "added": 0}
    with tempfile.TemporaryDirectory() as tmp:
        return sideways.add_sideways(page, img, weights, Path(tmp), model_version=model_version,
                                     threads=int(WORKER_CPU))


@app.function(volumes={DATA.as_posix(): volume}, cpu=WORKER_CPU, memory=WORKER_MEMORY_MIB, timeout=900)
def read_sideways(slug: str, page: int, started_by: str | None = None, dry_run: bool = False) -> dict:
    """Read the sideways writing on a page that was already recognised (and maybe proofread):
    only margin lines are added and the specks they replace removed; every other line stays.
    A page marked "lines found right" loses the mark when lines are added: it needs a look."""
    t0 = time.monotonic()
    volume.reload()
    path = _page_dir(slug) / f"{page:04d}.json"
    current = _read_json(path)
    if current is None:
        raise FileNotFoundError("page not recognised yet")
    weights, model_version = _active_weights(slug)
    img = _page_dir(slug) / current["image"]["file"]
    record = {"kind": "read-sideways", "slug": slug, "page": page, "model": model_version, "started_by": started_by,
              "started_at": datetime.now(timezone.utc).isoformat()}
    try:
        from maatik_engine.sideways import drop_repeated_margin_lines

        repeated = drop_repeated_margin_lines(current)
        report = _read_sideways_into(current, img, weights, model_version)
        report["repeated_removed"] = repeated
        report["dry_run"] = dry_run
        if not dry_run and (report.get("added") or repeated):
            volume.reload()
            latest = _read_json(path)
            if latest["revision"] != current["revision"]:
                return {"status": "conflict", "report": report}
            current["revision"] += 1
            if current.get("layout_checked"):
                current["layout_checked"] = None
                report["layout_mark_cleared"] = True
            _write_json(path, current)
        record.update(status="ok", report=report)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds))
        _log_run(slug, record)
        volume.commit()
    return {"status": "ok", "report": report, "revision": current["revision"]}


def _active_weights(slug: str) -> tuple[Path, str]:
    """The model that reads this manuscript now, and its name (as recognize(model="active"))."""
    from maatik_engine import shared
    from maatik_engine.calibrate import active_model_path

    manuscript = _read_json(_ms_dir(slug) / "manuscript.json", {})
    start, start_label = shared.fallback(SHARED, manuscript, MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"],
                                         f"base:{DEFAULT_MODEL}")
    weights, name = active_model_path(_ms_dir(slug), manuscript, start)
    return weights, (name if name != "base" else start_label)


@app.function(volumes={DATA.as_posix(): volume}, cpu=WORKER_CPU, memory=WORKER_MEMORY_MIB, timeout=600)
def reread_line(slug: str, page: int, line_id: str, box: list, revision: int,
                started_by: str | None = None) -> dict:
    """A line's box was changed in the editor: store the new outline and read that line again
    with the manuscript's current model. Only this line changes. A moved baseline is cut around
    as the line finder cuts; a frame drawn by hand is wrapped to the writing inside it."""
    import tempfile

    from maatik_engine import pagejson as pj
    from maatik_engine.recognize import reread_lines

    t0 = time.monotonic()
    volume.reload()
    path = _page_dir(slug) / f"{page:04d}.json"
    current = _read_json(path)
    if current is None:
        raise FileNotFoundError("page not recognised yet")
    if current["revision"] != revision:
        return {"status": "conflict", "revision": current["revision"]}
    idx = next((i for i, l in enumerate(current["lines"]) if l["id"] == line_id), None)
    if idx is None:
        raise ValueError("no such line")
    W, H = current["image"]["width"], current["image"]["height"]
    # A box [x0, y0, x1, y1], a free frame of four corners [[x, y], ...], or an outline the
    # person drew ({"polygon": [[x, y], ...]}).
    wrapped = False
    added = []  # lines made from words between the lines that the frame took in
    if isinstance(box, dict) and "baseline" in box:
        # The person moved the baseline: the line is cut around it as the line finder cuts.
        from maatik_engine.recognize import outline_from_baseline
        others = [l["baseline"] for i, l in enumerate(current["lines"]) if i != idx and len(l.get("baseline") or []) >= 2]
        outline = outline_from_baseline(_page_dir(slug) / current["image"]["file"], box["baseline"], others)
        # Not grown to whole letters: measured 15.12.2026, reading inside a grown outline was worse
        # (CER 8.3% -> 13.2% on 335 lines, 9.2% -> 16.3% when only cut letters; STATUS.md).
        geo = pj.baseline_geometry(current["lines"][idx], box["baseline"], outline, W, H)
    else:
        if isinstance(box, dict):
            geo = pj.polygon_geometry(current["lines"][idx], box["polygon"], W, H)
        elif isinstance(box[0], list):
            geo = pj.quad_geometry(current["lines"][idx], box, W, H)
        else:
            geo = pj.rect_geometry(current["lines"][idx], *box, W, H)
        # The frame was drawn by hand, loosely: it is wrapped to the writing inside it
        # (maatik_engine.wrap). A frame with no writing of its own stays as drawn.
        from maatik_engine.wrap import wrap_frame
        others = [l["baseline"] for i, l in enumerate(current["lines"]) if i != idx and len(l.get("baseline") or []) >= 2]
        outlines = [l["boundary"] for i, l in enumerate(current["lines"]) if i != idx and len(l.get("boundary") or []) >= 3]
        try:
            w = wrap_frame(_page_dir(slug) / current["image"]["file"], geo["boundary"], others, outlines)
        except Exception as e:  # noqa: BLE001 - the frame as drawn is still read
            print("wrap failed:", str(e)[:300])
            w = None
        if w:
            geo = {"baseline": pj.reading_baseline(pj.clamp_points(w["baseline"], W, H)),
                   "boundary": pj.clamp_points(w["boundary"], W, H)}
        wrapped = bool(w)
        # A word the frame took in that the wrap leaves out, mostly a word added between the
        # lines (Moti, 15.12.2026): not grown into this line's outline (measured worse,
        # STATUS.md 15.12.2026) but made a line of its own, "between the lines", kept with this
        # line ("of") and read with it.
        for k in (w or {}).get("left_out", []):
            added.append({"id": pj.new_line_id(), "order": current["lines"][idx]["order"], "region": "interlinear",
                          "of": line_id, "baseline": pj.reading_baseline(pj.clamp_points(k["baseline"], W, H)),
                          "boundary": pj.clamp_points(k["boundary"], W, H), "text": "", "words": [],
                          "engine_text": "", "llm": None, "source": "engine", "status": "pending",
                          "model_version": None})
    line = dict(current["lines"][idx], **geo)
    current["lines"][idx] = line
    current["lines"][idx + 1:idx + 1] = added
    weights, model_version = _active_weights(slug)
    record = {"kind": "reread-line", "slug": slug, "page": page, "line": line_id, "model": model_version,
              "started_by": started_by, "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": WORKER_CPU, "memory_mib": WORKER_MEMORY_MIB}}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            read = reread_lines(current, [line_id] + [a["id"] for a in added], _page_dir(slug) / current["image"]["file"],
                                weights, Path(tmp), threads=int(WORKER_CPU))
        words = read[line_id]
        current["lines"][idx] = pj.apply_reread(line, words, model_version)
        # A word between the lines that reads as nothing is a stain or a speck: not kept.
        kept = []
        for a in added:
            got = read.get(a["id"]) or []
            if any((wd.get("text") or "").strip() for wd in got):
                kept.append(pj.apply_reread(a, got, model_version))
        current["lines"][idx + 1:idx + 1 + len(added)] = kept
        added = kept
        if added:
            # Right after their line, whatever the page's order was; the rest keep theirs.
            from maatik_engine.layout import after_their_line
            current["lines"] = after_their_line(current["lines"])
        current["revision"] += 1
        _write_json(path, current)
        record.update(status="ok", words=len(words), between_lines=len(added))
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds))
        _log_run(slug, record)
        volume.commit()
    line = next(l for l in current["lines"] if l["id"] == line_id)
    return {"status": "ok", "revision": current["revision"], "line": line, "wrapped": wrapped, "added": added}


# reread_cut_lines: a cut outline more than this many times the drawn one is not used (autofix).
from maatik_engine.autofix import CUT_MAX_GROWTH  # noqa: E402


# Right after reading a page (maatik_engine/autofix.py): lines across two columns are split
# (14.12.2026), and writing the line finder missed gets a line (14.12.2026). Both marked.
SPLIT_COLUMNS_ON_RECOGNIZE = True
ADD_MISSING_ON_RECOGNIZE = True
# Doubt marking after every page read: off since 15.12.2026; an admin starts it (a page in the
# editor, or the whole manuscript), seeing the cost first.
DOUBT_ON_RECOGNIZE = False


from maatik_engine.autofix import poly_area as _poly_area  # noqa: E402


@app.function(volumes={DATA.as_posix(): volume}, cpu=WORKER_CPU, memory=WORKER_MEMORY_MIB, timeout=900)
def reread_cut_lines(slug: str, page: int, items: list, revision: int,
                     started_by: str | None = None, dry_run: bool = False) -> dict:
    """Lines the person made in the editor (a missing line added with two clicks, or the pieces
    of a split line): each is cut around its baseline as the line finder cuts (all of them at
    once, so they limit one another as the other lines limit them), then read with the
    manuscript's current model in one Kraken run. Only these lines change. A line Kraken cannot
    cut keeps its outline and is read inside it (listed in "uncut"). With dry_run nothing is
    saved: the lines are returned as they would be (for read-only checks)."""
    import tempfile

    from maatik_engine import pagejson as pj
    from maatik_engine.recognize import outlines_from_baselines, reread_lines

    t0 = time.monotonic()
    volume.reload()
    path = _page_dir(slug) / f"{page:04d}.json"
    current = _read_json(path)
    if current is None:
        raise FileNotFoundError("page not recognised yet")
    if current["revision"] != revision:
        return {"status": "conflict", "revision": current["revision"]}
    at = {l["id"]: i for i, l in enumerate(current["lines"])}
    ids = [it["id"] for it in items]
    missing = [i for i in ids if i not in at]
    if missing:
        raise ValueError(f"no such line: {missing[0]}")
    W, H = current["image"]["width"], current["image"]["height"]
    image = _page_dir(slug) / current["image"]["file"]
    want = set(ids)
    baselines = [pj.reading_baseline(it["baseline"]) for it in items]
    others = [l["baseline"] for l in current["lines"] if l["id"] not in want and len(l.get("baseline") or []) >= 2]
    record = {"kind": "reread-cut-lines" + ("-dry" if dry_run else ""), "slug": slug, "page": page, "lines": len(ids),
              "started_by": started_by, "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": WORKER_CPU, "memory_mib": WORKER_MEMORY_MIB}}
    uncut: list[str] = []
    try:
        outlines = outlines_from_baselines(image, baselines, others)
        for line_id, bl, outline in zip(ids, baselines, outlines):
            idx = at[line_id]
            try:
                geo = pj.baseline_geometry(current["lines"][idx], bl, outline, W, H)
            except ValueError:
                uncut.append(line_id)
                continue
            # A cut far bigger than the outline the person drew (it ran into the lines around)
            # is not trusted: the line keeps what was drawn and is read inside it.
            drawn = _poly_area(current["lines"][idx].get("boundary") or [])
            if drawn > 0 and _poly_area(geo.get("boundary") or []) > CUT_MAX_GROWTH * drawn:
                uncut.append(line_id)
                continue
            current["lines"][idx] = dict(current["lines"][idx], **geo)
        weights, model_version = _active_weights(slug)
        record["model"] = model_version
        with tempfile.TemporaryDirectory() as tmp:
            words = reread_lines(current, ids, image, weights, Path(tmp), threads=int(WORKER_CPU))
        for line_id in ids:
            idx = at[line_id]
            current["lines"][idx] = pj.apply_reread(current["lines"][idx], words[line_id], model_version)
        if not dry_run:
            current["revision"] += 1
            _write_json(path, current)
        record.update(status="ok", words=sum(len(w) for w in words.values()), uncut=len(uncut))
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds))
        _log_run(slug, record)
        volume.commit()
    return {"status": "ok", "revision": current["revision"],
            "lines": [current["lines"][at[i]] for i in ids], "uncut": uncut}


@app.function(
    volumes={DATA.as_posix(): volume}, cpu=WORKER_CPU, memory=WORKER_MEMORY_MIB, timeout=3600
)
def feasibility_c(model: str, n_lines: int = 60, epochs: int = 2) -> dict:
    """Short ketos fine-tune from a base model on rendered CC0 lines."""
    import tempfile
    import zipfile

    from maatik_engine.synth import render_lines
    from maatik_engine.train import finetune

    if model not in BASE_MODELS:
        raise ValueError(f"unknown model {model}")
    t0 = time.monotonic()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = DATA / "feasibility" / "c" / f"{stamp}-{model}"
    record = {"kind": "feasibility-c", "model": model, "lines": n_lines, "epochs": epochs,
              "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": WORKER_CPU, "memory_mib": WORKER_MEMORY_MIB}}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            text = zipfile.ZipFile(ASSETS / "tsel.zip").read("plain.txt").decode("utf-8")
            lines = [l for l in text.splitlines() if len(l.split()) >= 3][:n_lines]
            imgs = render_lines(lines, Path(tmp) / "lines", ASSETS / "FrankRuhlLibre-Regular.ttf")
            result = finetune(MODELS / model / BASE_MODELS[model]["filename"], imgs, out,
                              epochs=epochs, threads=int(WORKER_CPU))
        for ckpt in out.glob("*.ckpt"):
            ckpt.unlink()  # keep only the exported weights on the volume
        record.update(status="ok" if result["exit_code"] == 0 and result["weights"] else "failed",
                      result=result, output=str(out))
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds))
        _log_run("", record, path=DATA / "feasibility" / "runs.jsonl")
        volume.commit()
    return record


@app.function(volumes={DATA.as_posix(): volume}, cpu=2.0, memory=8192, timeout=1800)
def build_lexicon_counts(started_by: str | None = None) -> dict:
    """The summed counts of the lexicons (Sefaria and the extra sources) in an SQLite file, for the
    API to look words up without loading the lexicons (approved_words.py); then the index of
    approved words made again with them. Run after the lexicons change. CPU only, a few cents."""
    from maatik_engine import approved_words as aw
    from maatik_engine import doubt

    t0 = time.monotonic()
    volume.reload()
    record = {"kind": "build_lexicon_counts", "started_at": datetime.now(timezone.utc).isoformat(),
              "started_by": started_by, "worker": {"cpu": 2.0, "memory_mib": 8192}}
    try:
        forms = aw.build_count_db(_counts_db(), [doubt.load_lexicon(LEXICON), *_extra_lexicons()])
        volume.commit()
        index = _approved_rebuild()
        record.update(status="ok", forms=forms, approved_pages=len(index["pages"]),
                      approved_words=len(aw.known(index)))
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 2.0, 8192))
        _log_run("", record, path=DATA / "lexicon" / "runs.jsonl")
        volume.commit()
    return record


@app.function(volumes={DATA.as_posix(): volume}, cpu=4.0, memory=4096, timeout=3600)
def build_lexicon(started_by: str | None = None) -> dict:
    """Count the word forms of every Hebrew text in Sefaria-Export (one version per title), and
    write LEXICON. The texts are read as a stream and not kept: only the counts are stored."""
    import concurrent.futures as cf
    import urllib.request
    from collections import Counter

    from maatik_engine import doubt

    t0 = time.monotonic()
    record = {"kind": "build_lexicon", "started_at": datetime.now(timezone.utc).isoformat(), "started_by": started_by}
    books = json.loads(urllib.request.urlopen(
        "https://raw.githubusercontent.com/Sefaria/Sefaria-Export/master/books.json", timeout=120).read())["books"]
    seen, urls = set(), []
    for b in books:
        if b.get("language") == "Hebrew" and b.get("txt_url") and b["title"] not in seen:
            seen.add(b["title"])
            urls.append(b["txt_url"])

    def one(url: str) -> tuple[Counter, int]:
        for _ in range(3):
            try:
                raw = urllib.request.urlopen(url, timeout=120).read().decode("utf-8", "replace")
                return doubt.count_forms(raw), len(raw)
            except Exception:  # noqa: BLE001 - try again, then skip the book
                time.sleep(2)
        return Counter(), -1

    total, size, failed = Counter(), 0, 0
    with cf.ThreadPoolExecutor(16) as ex:
        for c, n in ex.map(one, urls):
            total.update(c)
            size += max(n, 0)
            failed += n < 0
    LEXICON.parent.mkdir(parents=True, exist_ok=True)
    tmp = LEXICON.with_suffix(".tmp")
    doubt.save_lexicon(total, tmp)
    tmp.replace(LEXICON)
    meta = {"books": len(urls), "failed": failed, "forms": len(total), "tokens": sum(total.values()),
            "megabytes_read": size // 1_000_000, "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _write_json(LEXICON.with_name("sefaria-forms.meta.json"), meta)
    seconds = round(time.monotonic() - t0, 2)
    record.update(status="ok", summary=meta, seconds=seconds, estimated_usd=_estimate_usd(seconds, 4.0, 4096))
    _log_run("", record, path=DATA / "lexicon" / "runs.jsonl")
    volume.commit()
    return record


@app.function(volumes={DATA.as_posix(): volume}, cpu=8.0, memory=8192, timeout=3600)
def doubt_pages(slug: str, pages: list[int] | None = None, started_by: str | None = None,
                log: bool = True) -> dict:
    """Mark the words the engine probably read wrong (maatik_engine/doubt.py) on the given pages
    (all recognised pages when None). Writes pages/NNNN.doubt.json next to each page; the page
    JSON itself is not touched, so nobody's work in the editor can collide with it."""
    import tempfile

    from maatik_engine import doubt
    from maatik_engine.calibrate import _write_alto, read_lines

    t0 = time.monotonic()
    volume.reload()
    record = {"kind": "doubt", "slug": slug, "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": 8.0, "memory_mib": 8192}, "started_by": started_by}
    # log=False: doubt_all's workers. They run at the same time, and appends to the same
    # runs.jsonl from parallel containers overwrite each other on the volume (13.12.2026: 9
    # workers, 1 record kept), so doubt_all logs one record for all of them.
    if log:
        _start_run(slug, record)
    try:
        lm = doubt.LanguageModel(MODELS / "berel", threads=8)
        sefaria = doubt.load_lexicon(LEXICON)
        files = sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))
        # Readings to offer for the marked words (suggest.py): the lexicon, and the words of
        # the manuscript's approved lines (its names and spellings) and of the dictionary.
        from maatik_engine import suggest
        index = suggest.LexiconIndex(sefaria)
        user = set(_user_words())
        own = _own_words(slug)
        # The lexicon features: Sefaria, the extra open sources and the manuscript's approved
        # words. The dictionary's words are left out here: the editor does not mark them at all
        # (get_page, known_words), and taking one out of the dictionary brings its marks back.
        lexicon = doubt.Lexicon(sefaria, _extra_lexicons(), own)
        own = {**own, **{w: own.get(w, 0) + 1 for w in user}}
        # Two words read as one (joined.py): Sefaria's forms by their plain spelling (the
        # thresholds in joined.JOINED were measured on it).
        from maatik_engine import joined
        splitter = joined.SplitIndex(sefaria, min_count=joined.JOINED["part_min_count"])
        if pages is not None:
            files = [f for f in files if int(f.stem) in set(pages)]
        done = []
        for f in files:
            page = _read_json(f)
            if not page or not page["lines"]:
                continue
            versions = [l.get("model_version") for l in page["lines"] if l["source"] == "engine"]
            primary = max(set(versions), key=versions.count) if versions else None
            # A second reading of the same lines, by a different model: where it differs, doubt.
            other = "ppocrv6-medium" if primary == f"base:{DEFAULT_MODEL}" else DEFAULT_MODEL
            with tempfile.TemporaryDirectory() as tmp:
                alto = _write_alto(page, _page_dir(slug) / page["image"]["file"], Path(tmp) / f"{f.stem}.xml")
                second = {lid: hyp for _, lid, _, hyp in read_lines(
                    MODELS / other / BASE_MODELS[other]["filename"], [alto], Path(tmp) / "out", threads=8)}
            marks = doubt.page_doubt(page, lm, lexicon, second, index=index, own=own, splitter=splitter)
            by_id = {l["id"]: l for l in page["lines"]}
            _write_json(f.with_suffix(".doubt.json"), {
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "primary": primary,
                "second_model": f"base:{other}",
                "lines": {lid: {"engine_text": by_id[lid].get("engine_text", ""), "marks": m} for lid, m in marks.items()},
            })
            volume.commit()
            levels = [m["level"] for ms in marks.values() for m in ms]
            done.append({"page": int(f.stem), "words": len(levels), "high": levels.count("high"),
                         "check": levels.count("check"),
                         "joined": sum(bool(m.get("joined")) for ms in marks.values() for m in ms)})
        record.update(status="ok", summary={"pages": done})
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 8.0, 8192))
        if log:
            _log_run(slug, record)
            volume.commit()
    return record


# Pages per worker when a whole manuscript is marked: each worker loads BEREL and the
# lexicons once (seconds), then takes 50 s (toledano-rh p. 4, 118 of 416 words marked) to
# 210 s (Birdugo, two thirds of the words marked: 4 pages in 839 s, 13.12.2026) a page. The
# workers run at the same time, so the whole manuscript takes about as long as one worker,
# for about the same CPU time as one worker doing every page.
DOUBT_CHUNK = 2


@app.function(volumes={DATA.as_posix(): volume}, cpu=0.25, memory=512, timeout=3600)
def doubt_all(slug: str, started_by: str | None = None) -> dict:
    """Mark the doubtful words on every recognised page, DOUBT_CHUNK pages to a worker in
    parallel (doubt_pages). One run record for all the workers, with their summed cost."""
    t0 = time.monotonic()
    volume.reload()
    record = {"kind": "doubt", "slug": slug, "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": 8.0, "memory_mib": 8192}, "started_by": started_by}
    _start_run(slug, record)
    nums = [int(f.stem) for f in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))]
    chunks = [nums[i:i + DOUBT_CHUNK] for i in range(0, len(nums), DOUBT_CHUNK)]
    pages, failed, cpu_seconds, usd, per = [], [], 0.0, 0.0, [0.0]
    for chunk, rec in zip(chunks, doubt_pages.starmap([(slug, c, started_by, False) for c in chunks],
                                                      return_exceptions=True)):
        if isinstance(rec, BaseException):
            failed.append({"pages": chunk, "error": str(rec)[:300]})
        else:
            pages += rec.get("summary", {}).get("pages", [])
            cpu_seconds += rec.get("seconds") or 0
            usd += rec.get("estimated_usd") or 0
            per.append(rec.get("estimated_usd") or 0)
    # A failed worker's cost is not known here; count it as the dearest worker that finished.
    usd += len(failed) * max(per)
    record.update(status="ok" if not failed else "partial", workers=len(chunks),
                  summary={"pages": pages}, failed=failed,
                  seconds=round(time.monotonic() - t0, 2), worker_seconds=round(cpu_seconds, 2),
                  estimated_usd=round(usd + _estimate_usd(time.monotonic() - t0, 0.25, 512), 6))
    _log_run(slug, record)
    volume.commit()
    return record


@app.function(volumes={DATA.as_posix(): volume}, cpu=2.0, memory=8192, timeout=3600)
def rescore_doubt(slugs: list[str] | None = None, started_by: str | None = None) -> dict:
    """Weigh the marks already made against today's lexicon (the extra open sources, the
    manuscript's approved words, the dictionary), without the language model: the score is
    linear in the lexicon features (doubt.lexicon_shift), so this is exact. Writes the
    .doubt.json files that change. The dictionary's words are not counted here (see doubt_pages)."""
    from maatik_engine import doubt
    from maatik_engine.metrics import normalize as _norm

    t0 = time.monotonic()
    volume.reload()
    record = {"kind": "rescore_doubt", "started_at": datetime.now(timezone.utc).isoformat(), "started_by": started_by}
    sefaria = doubt.load_lexicon(LEXICON)
    extras = _extra_lexicons()
    names = slugs or sorted(p.name for p in (DATA / "manuscripts").iterdir() if (p / "pages").is_dir())
    t = {"manuscripts": 0, "files": 0, "files_changed": 0, "marked_before": 0, "marked_after": 0, "high_before": 0, "high_after": 0}
    for slug in names:
        if not SLUG_RE.match(slug):
            continue
        t["manuscripts"] += 1
        lexicon = doubt.Lexicon(sefaria, extras, _own_words(slug))
        for f in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].doubt.json")):
            d = _read_json(f)
            pg = _read_json(f.with_name(f.name.replace(".doubt", "")))
            if not d or not pg:
                continue
            t["files"] += 1
            by_id = {l["id"]: l for l in pg["lines"]}
            changed = False
            for lid, v in d["lines"].items():
                l = by_id.get(lid)
                ms = v["marks"]
                t["marked_before"] += sum(m["level"] is not None for m in ms)
                t["high_before"] += sum(m["level"] == "high" for m in ms)
                if l is not None and l.get("engine_text", "") == v["engine_text"]:
                    words = [_norm(w["text"]) for w in doubt._engine_words(l)]
                    if len(words) == len(ms):
                        for w, m in zip(words, ms):
                            fo = doubt.form(w)
                            old_n = m.get("n", sefaria.get(fo, 0))
                            new_n = lexicon.get(fo)
                            if new_n != old_n or "n" not in m:
                                m["s"] = round(doubt.lexicon_shift(m["s"], old_n, new_n), 3)
                                m["n"] = new_n
                                changed = True
                # the thresholds may have moved too: every mark gets its level again
                for m in ms:
                    # a word marked only as two words read as one (joined) stays marked
                    lv = doubt.level(m["s"]) or ("check" if m.get("joined") else None)
                    if lv != m["level"]:
                        m["level"] = lv
                        changed = True
                t["marked_after"] += sum(m["level"] is not None for m in ms)
                t["high_after"] += sum(m["level"] == "high" for m in ms)
            if changed:
                d["rescored_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                _write_json(f, d)
                t["files_changed"] += 1
        volume.commit()
    seconds = round(time.monotonic() - t0, 2)
    record.update(status="ok", summary=t, seconds=seconds, estimated_usd=_estimate_usd(seconds, 2.0, 8192))
    _log_run("", record, path=DATA / "lexicon" / "runs.jsonl")
    volume.commit()
    return record


@app.function(volumes={DATA.as_posix(): volume}, cpu=4.0, memory=WORKER_MEMORY_MIB, timeout=3600)
def error_report(slug: str, started_by: str | None = None) -> dict:
    """Where the active model goes wrong: it reads the approved lines of the test pages again,
    and the readings are compared with the approved text (maatik_engine/error_report.py).
    Writes reports/errors.json. Nothing else changes."""
    import tempfile

    from maatik_engine import error_report as er
    from maatik_engine import shared
    from maatik_engine.calibrate import active_model_path, error_rows

    t0 = time.monotonic()
    volume.reload()
    record = {"kind": "error_report", "slug": slug, "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": 4.0, "memory_mib": WORKER_MEMORY_MIB}, "started_by": started_by}
    _start_run(slug, record)
    try:
        manuscript = _read_json(_ms_dir(slug) / "manuscript.json", {})
        start, start_label = shared.fallback(SHARED, manuscript, MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"],
                                             f"base:{DEFAULT_MODEL}")
        weights, name = active_model_path(_ms_dir(slug), manuscript, start)
        with tempfile.TemporaryDirectory() as tmp:
            rows = error_rows(_ms_dir(slug), weights, Path(tmp), threads=4)
        rep = er.build(rows)
        rep.update(model=name if name != "base" else start_label, test_pages=sorted({r["page"] for r in rows}),
                   created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), started_by=started_by,
                   seconds=round(time.monotonic() - t0, 1))
        out = _ms_dir(slug) / "reports" / "errors.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        _write_json(out, rep)
        record.update(status="ok", summary={"model": rep["model"], "score": rep["score"], "errors": rep["errors"]})
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 4.0, WORKER_MEMORY_MIB))
        _log_run(slug, record)
        volume.commit()
    return record


@app.function(image=gpu_train_image, volumes={DATA.as_posix(): volume}, gpu=GPU_TYPE, cpu=GPU_TRAIN_CPU,
              memory=GPU_TRAIN_MEMORY_MIB, timeout=3 * 3600)
def calibrate_manuscript(slug: str, epochs: int = 6, n_test: int = 3, started_by: str | None = None) -> dict:
    """"Improve the model": train a new version from this manuscript's approved lines."""
    from maatik_engine.calibrate import calibrate

    t0 = time.monotonic()
    volume.reload()
    record = {"kind": "calibrate", "slug": slug, "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": GPU_TRAIN_CPU, "memory_mib": GPU_TRAIN_MEMORY_MIB, "gpu": GPU_TYPE}, "max_epochs": epochs,
              "started_by": started_by}
    _start_run(slug, record)
    try:
        from maatik_engine import shared

        manuscript = _read_json(_ms_dir(slug) / "manuscript.json", {})
        start, _ = shared.fallback(SHARED, manuscript, MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"],
                                   f"base:{DEFAULT_MODEL}")
        metrics = calibrate(_ms_dir(slug), start, n_test=n_test, epochs=epochs,
                            threads=int(GPU_TRAIN_CPU) - 2, workers=2, device=GPU_DEVICE)
        if started_by:
            # Who started it, kept with the version for the statistics.
            mpath = _ms_dir(slug) / "models" / metrics["version"] / "metrics.json"
            metrics["started_by"] = started_by
            _write_json(mpath, metrics)
        record.update(status="ok", metrics=metrics)
        if metrics.get("promoted"):
            # The new model is better: read again every page nobody has worked on yet.
            volume.commit()
            pages = _untouched_pages(slug)
            for n in pages:
                recognize.spawn(slug, n, "active")
            record["rerecognize_pages"] = pages
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, GPU_TRAIN_CPU, GPU_TRAIN_MEMORY_MIB, GPU_TYPE))
        _log_run(slug, record)
        volume.commit()
    return record


@app.function(image=gpu_train_image, volumes={DATA.as_posix(): volume}, gpu=GPU_TYPE, cpu=GPU_TRAIN_CPU,
              memory=GPU_TRAIN_MEMORY_MIB, timeout=12 * 3600)
def train_shared_model(layer: str, holdout: list[str], epochs: int = 6, started_by: str | None = None) -> dict:
    """A new version of the general model or of a script-type model, measured on whole
    manuscripts set aside (holdout). Active only if it reads them better."""
    from maatik_engine import shared

    t0 = time.monotonic()
    volume.reload()
    runs = SHARED / "runs.jsonl"
    record = {"kind": "train-shared", "layer": layer, "holdout": holdout, "epochs": epochs, "started_by": started_by,
              "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": GPU_TRAIN_CPU, "memory_mib": GPU_TRAIN_MEMORY_MIB, "gpu": GPU_TYPE}}
    _start_run("", record, path=runs)
    try:
        metrics = shared.train(DATA / "manuscripts", SHARED, layer, holdout,
                               MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"], f"base:{DEFAULT_MODEL}",
                               epochs=epochs, threads=int(GPU_TRAIN_CPU) - 2, workers=2, device=GPU_DEVICE,
                               started_by=started_by)
        record.update(status="ok", metrics=metrics)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, GPU_TRAIN_CPU, GPU_TRAIN_MEMORY_MIB, GPU_TYPE))
        _log_run("", record, path=runs)
        volume.commit()
    return record


@app.function(image=gpu_train_image, volumes={DATA.as_posix(): volume}, gpu=GPU_TYPE, cpu=GPU_TRAIN_CPU,
              memory=GPU_TRAIN_MEMORY_MIB, timeout=2 * 3600)
def train_line_finder(holdout: list[str], epochs: int = 50, started_by: str | None = None) -> dict:
    """A new version of our own line finder, from the pages marked "lines found right" of the
    manuscripts that may teach shared models. Measured line by line against the line finder in
    use, on the test pages and the manuscripts set aside; in use only if it finds more lines
    right (maatik_engine/segtrain.py)."""
    from maatik_engine import segtrain

    t0 = time.monotonic()
    volume.reload()
    runs = SHARED / "runs.jsonl"
    record = {"kind": "train-line-finder", "holdout": holdout, "epochs": epochs, "started_by": started_by,
              "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": GPU_TRAIN_CPU, "memory_mib": GPU_TRAIN_MEMORY_MIB, "gpu": GPU_TYPE}}
    _start_run("", record, path=runs)
    try:
        metrics = segtrain.train(DATA / "manuscripts", SHARED, holdout, epochs=epochs, device=GPU_DEVICE,
                                 threads=int(GPU_TRAIN_CPU) - 1, workers=2, started_by=started_by)
        record.update(status="ok", metrics=metrics)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, GPU_TRAIN_CPU, GPU_TRAIN_MEMORY_MIB, GPU_TYPE))
        _log_run("", record, path=runs)
        volume.commit()
    return record


@app.function(volumes={DATA.as_posix(): volume}, cpu=TRAIN_CPU, memory=TRAIN_MEMORY_MIB, timeout=3600)
def filter_experiment(slug: str) -> dict:
    """CER on the test pages with each DocScan filter, for the base and the active model."""
    from maatik_engine import filter_experiment as fe
    from maatik_engine.calibrate import active_model_path

    t0 = time.monotonic()
    volume.reload()
    base = MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"]
    manuscript = _read_json(_ms_dir(slug) / "manuscript.json", {})
    models = {"base": base}
    active, name = active_model_path(_ms_dir(slug), manuscript, base)
    if name != "base":
        models[name] = active
    record = {"kind": "filter-experiment", "slug": slug, "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": TRAIN_CPU, "memory_mib": TRAIN_MEMORY_MIB}, "models": list(models)}
    _start_run(slug, record)
    try:
        result = fe.run(_ms_dir(slug), models, threads=int(TRAIN_CPU))
        record.update(status="ok", result=result)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, TRAIN_CPU, TRAIN_MEMORY_MIB))
        _log_run(slug, record)
        volume.commit()
    return record


@app.function(volumes={DATA.as_posix(): volume}, cpu=TRAIN_CPU, memory=TRAIN_MEMORY_MIB, timeout=12 * 3600)
def compare_base_models(slug: str, models: str = "ppocrv6-small,ppocrv6-medium", epochs: int = 6,
                        train_timeout: int = 3 * 3600) -> dict:
    """The same calibration from each base model (comma-separated keys of BASE_MODELS),
    measured on the test pages. An experiment: the manuscript does not change. Each
    model's training is cut off after train_timeout seconds, which caps the cost."""
    from maatik_engine import base_compare

    names = [m.strip() for m in models.split(",") if m.strip()]
    unknown = [m for m in names if m not in BASE_MODELS]
    if not names or unknown or not (1 <= epochs <= 20) or not (60 <= train_timeout <= 10 * 3600):
        raise ValueError(f"bad parameters (unknown models: {unknown})")
    t0 = time.monotonic()
    volume.reload()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = DATA / "experiments" / "base-compare" / f"{slug}-{stamp}"
    record = {"kind": "base-compare", "slug": slug, "models": names, "epochs": epochs,
              "train_timeout": train_timeout, "out": str(out), "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": TRAIN_CPU, "memory_mib": TRAIN_MEMORY_MIB}}
    _start_run(slug, record)
    try:
        report = base_compare.run(_ms_dir(slug), {m: MODELS / m / BASE_MODELS[m]["filename"] for m in names}, out,
                                  epochs=epochs, threads=int(TRAIN_CPU) - 2, workers=2, train_timeout=train_timeout)
        record.update(status="ok", report=report)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, TRAIN_CPU, TRAIN_MEMORY_MIB))
        _log_run(slug, record)
        volume.commit()
    return record


# Test site only: Gemini against Claude as proofreaders of our reading (the owner, 18-19.12.2026).
GEMINI_SECRET_NAME = "maatik-test-gemini"  # GEMINI_API_KEY, written by deploy-engine.yml
proofread_image = image  # anthropic is in the main image (added for the test site)


@app.function(image=proofread_image, volumes={DATA.as_posix(): volume}, cpu=4.0, memory=8192, timeout=2 * 3600,
              retries=0,
              secrets=[modal.Secret.from_name(ASSISTANT_SECRET_NAME), modal.Secret.from_name(GEMINI_SECRET_NAME)])
def proofread_compare(slug: str, readers: str = "base,general", proofreaders: str = "gemini,claude",
                      max_usd: float = 5.0, gemini_thinking: str = "medium",
                      gemini_model: str = "gemini-4-neon", previous_run_stopped: bool = False,
                      band_offset: int = 0, max_bands: int = 0, workers: int = 4, gemini_max_output: int = 12000) -> dict:
    """Read the approved lines of the test pages with each model and have each AI proofread
    each reading (maatik_engine/proofread_compare.py). The manuscript is not changed. The AI
    calls stop once max_usd is spent."""
    import os

    from maatik_engine import proofread_compare as pc
    from maatik_engine import shared

    names = [r.strip() for r in readers.split(",") if r.strip()]
    who = [p.strip() for p in proofreaders.split(",") if p.strip()]
    if gemini_thinking not in ("low", "medium", "high"):
        raise ValueError("bad gemini_thinking")
    os.environ["GEMINI_THINKING"] = gemini_thinking
    if gemini_model not in ("gemini-4-neon", "gemini-3.8-flash"):
        raise ValueError("bad gemini_model")
    os.environ["GEMINI_MODEL"] = gemini_model
    if not (0 <= band_offset <= 100 and 0 <= max_bands <= 100 and 1 <= workers <= 8 and 2000 <= gemini_max_output <= 32000):
        raise ValueError("bad band window, workers or output limit")
    os.environ["GEMINI_MAX_OUTPUT"] = str(gemini_max_output)
    if not names or set(names) - {"base", "general"} or not who or set(who) - {"gemini", "claude"} or not 0 < max_usd <= 20:
        raise ValueError("bad parameters")
    for p in who:
        key = "GEMINI_API_KEY" if p == "gemini" else "ANTHROPIC_API_KEY"
        if not os.environ.get(key):
            raise ValueError(f"{key} is missing in the test site's secrets")
    volume.reload()
    base = MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"]
    models = {}
    for r in names:
        if r == "base":
            models[r] = base
        else:
            hit = shared.active_weights(SHARED, "general")
            if not hit:
                raise ValueError("no active general model in the test site")
            models[r] = hit[0]
    # Never start again by itself: if Modal restarts this function (19.12.2026 it did, and the
    # AI calls were paid twice), a run of the same manuscript without a report in the last
    # three hours stops it.
    root = DATA / "experiments" / "proofread-compare"
    for d in root.glob(f"{slug}-*"):
        if previous_run_stopped:
            break  # the owner's word, given when an earlier run was stopped by hand
        if not (d / "report.json").exists() and time.time() - d.stat().st_mtime < 3 * 3600:
            raise RuntimeError(f"an unfinished run of {slug} started less than 3 hours ago ({d.name}); not starting again")
    t0 = time.monotonic()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = root / f"{slug}-{stamp}"
    record = {"kind": "proofread-compare", "slug": slug, "readers": names, "proofreaders": who,
              "out": str(out), "started_at": datetime.now(timezone.utc).isoformat()}
    _start_run(slug, record)
    try:
        report = pc.run(_ms_dir(slug), models, who, out, threads=3, workers=workers, max_usd=max_usd,
                        band_offset=band_offset, max_bands=max_bands or None)
        record.update(status="ok", report=report)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 4.0, 8192))
        _log_run(slug, record)
        volume.commit()
    return record


@app.local_entrypoint()
def run_proofread_compare(slug: str, readers: str = "base,general", proofreaders: str = "gemini,claude",
                          max_usd: float = 3.0, gemini_thinking: str = "medium", gemini_model: str = "gemini-4-neon",
                          previous_run_stopped: bool = False, band_offset: int = 0, max_bands: int = 0,
                          workers: int = 4, gemini_max_output: int = 12000):
    """For the proofread-compare workflow: run the comparison and print its report."""
    record = proofread_compare.remote(slug, readers, proofreaders, max_usd, gemini_thinking, gemini_model,
                                      previous_run_stopped, band_offset, max_bands, workers, gemini_max_output)
    print(json.dumps(record, ensure_ascii=False, indent=1))


# Test site only: does a rules package help the AI proofreader? (maatik_engine/rules_experiment.py,
# the owner, 20.12.2026). Claude only; the run is written in the proofread-compare layout.
@app.function(image=proofread_image, volumes={DATA.as_posix(): volume}, cpu=4.0, memory=8192, timeout=2 * 3600,
              retries=0, secrets=[modal.Secret.from_name(ASSISTANT_SECRET_NAME), modal.Secret.from_name(GEMINI_SECRET_NAME)])
def rules_experiment(slug: str, learn: str, test: str, effort: str = "low", max_usd: float = 5.0,
                     workers: int = 4, previous_run_stopped: bool = False, reuse_run: str = "",
                     gates: bool = True, proofreader: str = "claude", gemini_max_output: int = 12000,
                     gemini_model: str = "gemini-4-neon") -> dict:
    import os

    from maatik_engine import rules_experiment as rx
    from maatik_engine import shared

    learn_pages = [int(x) for x in learn.split(",") if x.strip()]
    test_pages = [int(x) for x in test.split(",") if x.strip()]
    if not SLUG_RE.match(slug) or not learn_pages or not test_pages or set(learn_pages) & set(test_pages):
        raise ValueError("bad slug or pages")
    efforts = tuple(e.strip() for e in effort.split(",") if e.strip())
    if not efforts or set(efforts) - {"low", "medium", "high"} or not 0 < max_usd <= 10 or not 1 <= workers <= 8:
        raise ValueError("bad effort, cap or workers")
    reuse = None
    if reuse_run:
        reuse = DATA / "experiments" / "proofread-compare" / reuse_run
        if not reuse_run.startswith(f"{slug}-") or "/" in reuse_run or not (reuse / "report.json").exists():
            raise ValueError("reuse_run is not a finished run of this manuscript")
    if proofreader not in ("claude", "gemini") or not 2000 <= gemini_max_output <= 64000 \
            or gemini_model not in ("gemini-4-neon", "gemini-helium"):
        raise ValueError("bad proofreader, Gemini model or Gemini output cap")
    key = "GEMINI_API_KEY" if proofreader == "gemini" else "ANTHROPIC_API_KEY"
    if not os.environ.get(key):
        raise ValueError(f"{key} is missing in the test site's secrets")
    volume.reload()
    hit = shared.active_weights(SHARED, "general")
    if not hit:
        raise ValueError("no active general model in the test site")
    root = DATA / "experiments" / "proofread-compare"
    for d in root.glob(f"{slug}-*"):
        if previous_run_stopped:
            break
        if not (d / "report.json").exists() and time.time() - d.stat().st_mtime < 3 * 3600:
            raise RuntimeError(f"an unfinished run of {slug} started less than 3 hours ago ({d.name}); not starting again")
    t0 = time.monotonic()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = root / f"{slug}-{stamp}"
    record = {"kind": "rules-experiment", "slug": slug, "learn": learn_pages, "test": test_pages, "effort": effort,
              "reuse_run": reuse_run or None, "gates": gates, "proofreader": proofreader, "gemini_model": gemini_model,
              "out": str(out), "started_at": datetime.now(timezone.utc).isoformat()}
    _start_run(slug, record)
    try:
        report = rx.run(_ms_dir(slug), hit[0], learn_pages, test_pages, out, efforts=efforts, max_usd=max_usd,
                        workers=workers, reuse_from=reuse, gates_on=gates, proofreader=proofreader,
                        gemini_max_output=gemini_max_output, gemini_model=gemini_model)
        record.update(status="ok", report=report)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 4.0, 8192))
        _log_run(slug, record)
        volume.commit()
    return record


@app.local_entrypoint()
def run_rules_experiment(slug: str, learn: str, test: str, effort: str = "low", max_usd: float = 5.0,
                         workers: int = 4, previous_run_stopped: bool = False, reuse_run: str = "",
                         gates: bool = True, proofreader: str = "claude", gemini_max_output: int = 12000,
                         gemini_model: str = "gemini-4-neon"):
    """For the rules-experiment workflow: run it and print its report (numbers only)."""
    print(json.dumps(rules_experiment.remote(slug, learn, test, effort, max_usd, workers, previous_run_stopped,
                                             reuse_run, gates, proofreader, gemini_max_output, gemini_model),
                     ensure_ascii=False, indent=1))


@app.function(image=proofread_image, volumes={DATA.as_posix(): volume}, cpu=1.0, memory=2048, timeout=30 * 60,
              retries=0, secrets=[modal.Secret.from_name(GEMINI_SECRET_NAME)])
def neon_probe(slug: str, reuse_run: str, levels: str = "medium,high", max_output: int = 32000,
               max_usd: float = 1.0, gemini_model: str = "gemini-4-neon") -> dict:
    """One band per thinking level, with the rules package of an earlier rules run
    (maatik_engine/rules_experiment.neon_probe). Gemini only, nothing else is paid."""
    import os

    from maatik_engine import rules_experiment as rx

    lv = tuple(x.strip() for x in levels.split(",") if x.strip())
    if not lv or set(lv) - {"low", "medium", "high"} or not 2000 <= max_output <= 64000 or not 0 < max_usd <= 2 \
            or gemini_model not in ("gemini-4-neon", "gemini-helium"):
        raise ValueError("bad levels, output cap, spending cap or Gemini model")
    if not os.environ.get("GEMINI_API_KEY"):
        raise ValueError("GEMINI_API_KEY is missing in the test site's secrets")
    volume.reload()
    reuse = DATA / "experiments" / "proofread-compare" / reuse_run
    if not reuse_run.startswith(f"{slug}-") or "/" in reuse_run or not (reuse / "package.txt").exists():
        raise ValueError("reuse_run is not a rules run of this manuscript")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = DATA / "experiments" / "neon-probe" / f"{slug}-{stamp}"
    try:
        return rx.neon_probe(reuse, out, levels=lv, max_output=max_output, max_usd=max_usd, model=gemini_model)
    finally:
        volume.commit()


@app.local_entrypoint()
def run_neon_probe(slug: str, reuse_run: str, levels: str = "medium,high", max_output: int = 32000,
                   max_usd: float = 1.0, gemini_model: str = "gemini-4-neon"):
    print(json.dumps(neon_probe.remote(slug, reuse_run, levels, max_output, max_usd, gemini_model),
                     ensure_ascii=False, indent=1))


# Test site only: a whole manuscript page after page, each page proofread with what was learned
# from the pages before it, its own mistakes included (maatik_engine/learning_run.py; the owner,
# 21.12.2026). Gemini only. dry=True asks no AI: it prices the plan first.
@app.function(image=proofread_image, volumes={DATA.as_posix(): volume}, cpu=4.0, memory=8192, timeout=3 * 3600,
              retries=0, secrets=[modal.Secret.from_name(GEMINI_SECRET_NAME)])
def learning_run(slug: str, pages: str, runs: str, max_usd: float, max_output: int = 12000, workers: int = 4,
                 dry: bool = True, previous_run_stopped: bool = False, reader: str = "",
                 score_gate: str = "fixed") -> dict:
    """reader: a calib-experiment folder of this manuscript, to read with its calibrated model
    instead of the active general model. runs: model:level[:rules], rules v1 (default) or v2.
    score_gate: the image-fit threshold, "fixed" (5.63) or "learned" from the pages done. A run
    that asks the AI is also written for the "ניסוי הגהה" page (experiments/proofread-compare),
    under the reading "calib" with a reader, else "general"."""
    import os

    from maatik_engine import learning_run as lr
    from maatik_engine import shared

    page_list = [int(x) for x in pages.split(",") if x.strip()]
    plan = lr.parse_runs(runs)
    if not SLUG_RE.match(slug) or not page_list or not 0 < max_usd <= 10 or not 1 <= workers <= 8 \
            or not 2000 <= max_output <= 64000:
        raise ValueError("bad slug, pages, cap, workers or output cap")
    if not dry and not os.environ.get("GEMINI_API_KEY"):
        raise ValueError("GEMINI_API_KEY is missing in the test site's secrets")
    volume.reload()
    if reader:
        from maatik_engine.train import best_weights

        if not reader.startswith(f"{slug}-") or "/" in reader or not (CALIB_ROOT / reader / "report.json").exists():
            raise ValueError("reader: a finished calib-experiment folder of this manuscript")
        w = best_weights(CALIB_ROOT / reader / "model")
        if not w:
            raise ValueError("the calib-experiment has no model")
        hit = (str(w),)
    else:
        hit = shared.active_weights(SHARED, "general")
    if not hit:
        raise ValueError("no active general model in the test site")
    root = DATA / "experiments" / "learning-run"
    root.mkdir(parents=True, exist_ok=True)
    if not dry and not previous_run_stopped:
        for d in root.glob(f"{slug}-*"):
            if not (d / "report.json").exists() and time.time() - d.stat().st_mtime < 3 * 3600:
                raise RuntimeError(f"an unfinished run of {slug} started less than 3 hours ago; not starting again")
    t0 = time.monotonic()
    out = root / f"{slug}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    record = {"kind": "learning-run", "slug": slug, "pages": page_list, "runs": runs, "max_usd": max_usd,
              "dry": dry, "reader": reader or "general", "out": str(out), "started_at": datetime.now(timezone.utc).isoformat()}
    _start_run(slug, record)
    try:
        report = lr.run(_ms_dir(slug), Path(hit[0]), page_list, out, plan, max_usd=max_usd,
                        max_output=max_output, workers=workers, dry=dry, score_gate=score_gate,
                        view_root=DATA / "experiments" / "proofread-compare",
                        view_set="calib" if reader else "general")
        record.update(status="ok", report=report)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 4.0, 8192))
        _log_run(slug, record)
        volume.commit()
    return record


@app.local_entrypoint()
def run_learning_run(slug: str, pages: str, runs: str, max_usd: float, max_output: int = 12000, workers: int = 4,
                     dry: bool = True, previous_run_stopped: bool = False, reader: str = "", score_gate: str = "fixed"):
    print(json.dumps(learning_run.remote(slug, pages, runs, max_usd, max_output, workers, dry, previous_run_stopped,
                                         reader, score_gate),
                     ensure_ascii=False, indent=1))


# Test site only: blind transcription by Gemini alone, the same strips without the engine's text,
# against the approved text and beside the engine's reading (maatik_engine/blind_run.py; the
# owner, 22.12.2026). Gemini only. dry=True asks no AI: it prices the plan first.
@app.function(image=proofread_image, volumes={DATA.as_posix(): volume}, cpu=4.0, memory=8192, timeout=2 * 3600,
              retries=0, secrets=[modal.Secret.from_name(GEMINI_SECRET_NAME)])
def blind_run(slug: str, pages: str, max_usd: float, gemini_model: str = "gemini-4-neon", level: str = "low",
              max_output: int = 12000, workers: int = 4, dry: bool = True, previous_run_stopped: bool = False,
              reader: str = "") -> dict:
    """reader: a calib-experiment folder of this manuscript: its calibrated model reads the lines
    the blind reading is compared with (else the active general model)."""
    import os

    from maatik_engine import blind_run as br
    from maatik_engine import proofread_compare as pc
    from maatik_engine import shared

    page_list = [int(x) for x in pages.split(",") if x.strip()]
    if not SLUG_RE.match(slug) or not page_list or not 0 < max_usd <= 10 or not 1 <= workers <= 8 \
            or not 2000 <= max_output <= 64000 or gemini_model not in pc.GEMINI_PRICES or level not in ("low", "medium", "high"):
        raise ValueError("bad slug, pages, cap, workers, output cap, model or level")
    if not dry and not os.environ.get("GEMINI_API_KEY"):
        raise ValueError("GEMINI_API_KEY is missing in the test site's secrets")
    volume.reload()
    if reader:
        from maatik_engine.train import best_weights

        if not reader.startswith(f"{slug}-") or "/" in reader or not (CALIB_ROOT / reader / "report.json").exists():
            raise ValueError("reader: a finished calib-experiment folder of this manuscript")
        w = best_weights(CALIB_ROOT / reader / "model")
        if not w:
            raise ValueError("the calib-experiment has no model")
        hit = (str(w),)
    else:
        hit = shared.active_weights(SHARED, "general")
    if not hit:
        raise ValueError("no active general model in the test site")
    root = DATA / "experiments" / "blind-run"
    root.mkdir(parents=True, exist_ok=True)
    if not dry and not previous_run_stopped:
        for d in root.glob(f"{slug}-*"):
            if not (d / "report.json").exists() and time.time() - d.stat().st_mtime < 3 * 3600:
                raise RuntimeError(f"an unfinished run of {slug} started less than 3 hours ago; not starting again")
    t0 = time.monotonic()
    out = root / f"{slug}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    record = {"kind": "blind-run", "slug": slug, "pages": page_list, "model": gemini_model, "level": level,
              "max_usd": max_usd, "dry": dry, "reader": reader or "general", "out": str(out),
              "started_at": datetime.now(timezone.utc).isoformat()}
    _start_run(slug, record)
    try:
        report = br.run(_ms_dir(slug), Path(hit[0]), page_list, out, gemini_model=gemini_model, level=level,
                        max_usd=max_usd, max_output=max_output, workers=workers, dry=dry,
                        view_root=DATA / "experiments" / "proofread-compare", view_set="calib" if reader else "general")
        record.update(status="ok", report=report)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=f"{type(e).__name__}: {e}"[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 4.0, 8192))
        _log_run(slug, record)
        volume.commit()
    return record


@app.local_entrypoint()
def run_blind_run(slug: str, pages: str, max_usd: float, gemini_model: str = "gemini-4-neon", level: str = "low",
                  max_output: int = 12000, workers: int = 4, dry: bool = True, previous_run_stopped: bool = False,
                  reader: str = ""):
    print(json.dumps(blind_run.remote(slug, pages, max_usd, gemini_model, level, max_output, workers, dry,
                                      previous_run_stopped, reader), ensure_ascii=False, indent=1))


# Test site only: a saved learning run scored again with code changes only (the abbreviation check,
# the ticked number / duplicate-word doubts), and the engine's own doubt marks on what is still
# wrong (maatik_engine/rescore.py, residual.py; the owner, 23.12.2026). No AI service is asked: BEREL
# and a second reading run here on CPU (cents of Modal). Writes rescore.json and engine-doubt.json in
# the run's folder, and engine-doubt-<set>.json beside its copy for the "ניסוי הגהה" page.
@app.function(volumes={DATA.as_posix(): volume}, cpu=8.0, memory=8192, timeout=3600, retries=0)
def residual_check(slug: str, folder: str, name: str = "neon_low", view_set: str = "calib") -> dict:
    import tempfile
    from collections import Counter

    from maatik_engine import doubt, joined, rescore
    from maatik_engine import pagejson as pj
    from maatik_engine.calibrate import read_lines
    from maatik_engine.metrics import normalize as _norm

    root = DATA / "experiments" / "learning-run"
    if not SLUG_RE.match(slug) or not folder.startswith(f"{slug}-") or "/" in folder \
            or not re.fullmatch(r"[a-z0-9_]+", name) or not (root / folder / "report.json").exists():
        raise ValueError("folder: a finished learning-run folder of this manuscript; name: its run")
    volume.reload()
    t0 = time.monotonic()
    record = {"kind": "residual-check", "slug": slug, "folder": folder, "name": name,
              "started_at": datetime.now(timezone.utc).isoformat()}
    try:
        d = root / folder
        data = rescore.load(d, name)
        test_pages = {int(p) for p in data["pages"]}
        # the manuscript's approved text outside these pages: the abbreviation index, the words
        # the editor does not mark (it knows them), and the manuscript's own lexicon counts
        other_lines = []
        for f0 in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json")):
            if int(f0.stem) in test_pages:
                continue
            pg = _read_json(f0) or {}
            other_lines += [l["text"] for l in pj.approved_lines(pg) if (l.get("text") or "").strip()]
        own = dict(Counter(doubt.form(w) for t in other_lines for w in _norm(t).split(" ") if w))
        known = set(own) | {doubt.form(w) for w in _user_words()}
        # the engine's doubt marks on its reading of these pages, as the editor would show them
        lm = doubt.LanguageModel(MODELS / "berel", threads=8)
        sefaria = doubt.load_lexicon(LEXICON)
        lexicon = doubt.Lexicon(sefaria, _extra_lexicons(), own)
        splitter = joined.SplitIndex(sefaria, min_count=joined.JOINED["part_min_count"])
        base = MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"]
        marks: dict[str, list[bool]] = {}
        levels = Counter()
        with tempfile.TemporaryDirectory() as tmp:
            second_rows = read_lines(base, sorted((d / "work" / "in").glob("*.xml")), Path(tmp) / "second", threads=8)
        second = {f"{stem}/{lid}": h for stem, lid, _, h in second_rows}
        for page in data["pages"]:
            lines = [{"id": l["id"], "order": i, "source": "engine", "region": "main", "text": l["text"],
                      "engine_text": l["text"], "words": l["words"]} for i, l in enumerate(data["lines"][page])]
            got = doubt.page_doubt({"lines": lines}, lm, lexicon,
                                   {l["id"]: second.get(f"{page}/{l['id']}", "") for l in lines}, splitter=splitter)
            for lid, ms in got.items():
                words = [w["text"] for w in next(l for l in lines if l["id"] == lid)["words"] if _norm(w["text"])]
                flags = []
                for w, m in zip(words, ms):
                    shown = bool(m.get("level")) and bool(re.search("[א-ת]", w)) and doubt.form(_norm(w)) not in known
                    flags.append(shown)
                    levels[m.get("level") or "none"] += 1
                marks[f"{page}/{lid}"] = flags
        _write_json(d / "engine-doubt.json", marks)
        view = DATA / "experiments" / "proofread-compare" / folder
        if view.exists():
            _write_json(view / f"engine-doubt-{view_set}.json",
                        {k.split("/", 1)[1]: v for k, v in marks.items()})
        report = rescore.run(data, other_lines, marks)
        report["engine_mark_levels"] = dict(levels)
        report["engine_marked_words"] = sum(sum(v) for v in marks.values())
        _write_json(d / "rescore.json", report)
        record.update(status="ok", report=report)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=f"{type(e).__name__}: {e}"[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 8.0, 8192))
        _log_run(slug, record)
        volume.commit()
    return record


@app.local_entrypoint()
def run_residual_check(slug: str, folder: str, name: str = "neon_low", view_set: str = "calib"):
    print(json.dumps(residual_check.remote(slug, folder, name, view_set), ensure_ascii=False, indent=1))


# Test site only: would the dictionary gate do better with the big lexicon? No AI: it reads the
# corrections that earlier learning runs kept (maatik_engine/dict_gate_check.py; the owner, 21.12.2026).
@app.function(image=proofread_image, volumes={DATA.as_posix(): volume}, cpu=4.0, memory=8192, timeout=3600,
              retries=0)
def dict_gate_check(slug: str, runs: str) -> dict:
    """runs: "<learning-run folder>:<proofreader name>,..." e.g. ms-x-20261220T230000Z:neon_low."""
    from maatik_engine import approved_words as aw
    from maatik_engine import dict_gate_check as dg
    from maatik_engine import doubt
    from maatik_engine import rules_experiment as rx
    from maatik_engine import shared

    volume.reload()
    root = DATA / "experiments" / "learning-run"
    pairs = []
    for part in [p.strip() for p in runs.split(",") if p.strip()]:
        folder, _, name = part.partition(":")
        if not folder.startswith(f"{slug}-") or "/" in folder or not re.fullmatch(r"[a-z]+_(low|medium|high)", name) \
                or not (root / folder / "report.json").exists():
            raise ValueError("runs: <finished learning-run folder of this manuscript>:<name>")
        pairs.append((root / folder, name))
    if not SLUG_RE.match(slug) or not pairs:
        raise ValueError("bad slug or runs")
    lexicon = {"counts_db": _counts_db().exists(), "sefaria": LEXICON.exists(),
               "extra": [n for n in EXTRA_LEXICONS if LEXICON.with_name(f"extra-{n}.tsv.gz").exists()]}
    if lexicon["counts_db"]:
        counts = lambda forms: aw.lexicon_counts(_counts_db(), forms)
    elif lexicon["sefaria"]:
        merged: dict[str, int] = {}
        for lx in [doubt.load_lexicon(LEXICON), *_extra_lexicons()]:
            for k, v in lx.items():
                merged[k] = merged.get(k, 0) + v
        counts = lambda forms: {f: merged.get(f, 0) for f in forms}
    else:
        return {"lexicon": lexicon, "error": "no big lexicon in the test site"}
    hit = shared.active_weights(SHARED, "general")
    t0 = time.monotonic()
    out = {"lexicon": lexicon, "runs": {}}
    for d, name in pairs:
        scorer, err = (rx.engine_scorer(Path(hit[0]), sorted((d / "work" / "in").glob("*.xml"))) if hit
                       else (None, "no general model"))
        out["runs"][f"{d.name}:{name}"] = {"engine_score_error": err, **dg.check(d, name, counts, scorer)}
    seconds = round(time.monotonic() - t0, 1)
    out.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, 4.0, 8192))
    _log_run(slug, {"kind": "dict-gate-check", "runs": runs, "at": datetime.now(timezone.utc).isoformat(),
                    "seconds": seconds, "estimated_usd": out["estimated_usd"], "status": "ok"})
    volume.commit()
    return out


@app.local_entrypoint()
def run_dict_gate_check(slug: str, runs: str):
    print(json.dumps(dict_gate_check.remote(slug, runs), ensure_ascii=False, indent=1))


@app.function(image=proofread_image, cpu=0.25, memory=512, timeout=120, retries=0,
              secrets=[modal.Secret.from_name(GEMINI_SECRET_NAME)])
def gemini_model_info(model: str = "gemini-helium") -> dict:
    """What the Gemini API says about a model with the test site's key (free: no tokens are
    used). Only the model's own facts, never the key."""
    import os
    import urllib.error
    import urllib.request

    if not re.fullmatch(r"[a-z0-9.-]{3,60}", model):
        raise ValueError("bad model name")
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}",
                                 headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"model": model, "http": e.code}
    keep = ("name", "baseModelId", "version", "displayName", "inputTokenLimit", "outputTokenLimit",
            "supportedGenerationMethods", "thinking", "temperature")
    return {"model": model, "http": 200, **{k: d[k] for k in keep if k in d}}


@app.local_entrypoint()
def run_gemini_model_info(model: str = "gemini-helium"):
    print(json.dumps(gemini_model_info.remote(model), ensure_ascii=False, indent=1))


# Test site only, stage 2: training on lines Gemini proofread ("silver") against approved
# lines ("gold") (maatik_engine/silver_train.py).
SILVER_ROOT = DATA / "experiments" / "silver-train"


@app.function(volumes={DATA.as_posix(): volume}, cpu=1.0, memory=2048, timeout=600, retries=0)
def silver_plan(slug: str, n_gold: int = 8, n_silver: int = 10) -> dict:
    """Which pages each part would use, and how many lines: nothing is spent but this."""
    from maatik_engine import silver_train as st
    from maatik_engine import pagejson as pj

    volume.reload()
    gold, silver, test = st.choose_pages(_ms_dir(slug), n_gold, n_silver)
    count = lambda ns: sum(len(pj.training_page(_read_json(_ms_dir(slug) / "pages" / f"{n:04d}.json"))["lines"]) for n in ns)
    return {"gold": gold, "silver": silver, "test": test,
            "gold_lines": count(gold), "silver_lines": count(silver), "test_lines": count(test)}


@app.function(image=proofread_image, volumes={DATA.as_posix(): volume}, cpu=4.0, memory=8192, timeout=2 * 3600,
              retries=0, secrets=[modal.Secret.from_name(GEMINI_SECRET_NAME)])
def silver_prepare(slug: str, stamp: str, silver: list[int], max_usd: float, gemini_thinking: str = "low",
                   gemini_max_output: int = 15000) -> dict:
    import os

    from maatik_engine import proofread_compare as pc
    from maatik_engine import silver_train as st

    if not os.environ.get("GEMINI_API_KEY"):
        raise ValueError("GEMINI_API_KEY is missing in the test site's secrets")
    if not 0 < max_usd <= 15:
        raise ValueError("bad max_usd")
    os.environ.update(GEMINI_THINKING=gemini_thinking, GEMINI_MAX_OUTPUT=str(gemini_max_output),
                      GEMINI_MODEL="gemini-4-neon")
    pc.GEMINI["thinking_level"] = gemini_thinking
    pc.GEMINI["max_output_tokens"] = gemini_max_output
    pc.set_gemini_model("gemini-4-neon")
    volume.reload()
    out = SILVER_ROOT / f"{slug}-{stamp}"
    if (out / "silver.json").exists():
        raise RuntimeError(f"{out.name} already has its silver pages; not paying for them again")
    out.mkdir(parents=True, exist_ok=True)
    base = MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"]
    try:
        return st.prepare_silver(_ms_dir(slug), base, silver, out, threads=3, workers=4, max_usd=max_usd)
    finally:
        volume.commit()


@app.function(image=gpu_train_image, volumes={DATA.as_posix(): volume}, gpu=GPU_TYPE, cpu=GPU_TRAIN_CPU,
              memory=GPU_TRAIN_MEMORY_MIB, timeout=3 * 3600, retries=0)
def silver_train_arms(slug: str, stamp: str, gold: list[int], silver: list[int], test: list[int], epochs: int = 8) -> dict:
    from maatik_engine import silver_train as st

    volume.reload()
    if not stamp:  # resume: the newest run that has its silver pages
        runs = sorted(d for d in SILVER_ROOT.glob(f"{slug}-*") if (d / "silver.json").exists())
        if not runs:
            raise RuntimeError("no run with silver pages to resume")
        out = runs[-1]
    else:
        out = SILVER_ROOT / f"{slug}-{stamp}"
    if not (out / "silver.json").exists():
        raise RuntimeError("no silver pages: run silver_prepare first")
    print(f"[train] run {out.name}", flush=True)
    t0 = time.monotonic()
    base = MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"]
    try:
        report = st.train_arms(_ms_dir(slug), base, gold, silver, test, out, epochs=epochs,
                               threads=int(GPU_TRAIN_CPU) - 2, workers=2, device=GPU_DEVICE)
        report["modal_usd"] = _estimate_usd(time.monotonic() - t0, GPU_TRAIN_CPU, GPU_TRAIN_MEMORY_MIB, GPU_TYPE)
        return report
    finally:
        volume.commit()


# Test site only: a model calibrated on some pages of a manuscript against the general model on
# its unseen pages (maatik_engine/calib_experiment.py; the owner, 21.12.2026). No AI. The function's
# timeout caps its cost: 35 minutes of a T4 worker is about 0.49$ (USD_PER_* above).
CALIB_ROOT = DATA / "experiments" / "calib"


@app.function(image=gpu_train_image, volumes={DATA.as_posix(): volume}, gpu=GPU_TYPE, cpu=GPU_TRAIN_CPU,
              memory=GPU_TRAIN_MEMORY_MIB, timeout=35 * 60, retries=0)
def calib_experiment(slug: str, train: str, test: str, epochs: int = 6) -> dict:
    from maatik_engine import calib_experiment as ce
    from maatik_engine import shared

    train_pages = [int(x) for x in train.split(",") if x.strip()]
    test_pages = [int(x) for x in test.split(",") if x.strip()]
    if not SLUG_RE.match(slug) or not 1 <= epochs <= 12:
        raise ValueError("bad slug or epochs")
    volume.reload()
    hit = shared.active_weights(SHARED, "general")
    if not hit:
        raise ValueError("no active general model in the test site")
    t0 = time.monotonic()
    out = CALIB_ROOT / f"{slug}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    record = {"kind": "calib-experiment", "slug": slug, "train": train_pages, "test": test_pages,
              "out": str(out), "started_at": datetime.now(timezone.utc).isoformat()}
    _start_run(slug, record)
    try:
        report = ce.run(_ms_dir(slug), Path(hit[0]), train_pages, test_pages, out, epochs=epochs,
                        threads=int(GPU_TRAIN_CPU) - 2, workers=2, device=GPU_DEVICE, train_timeout=25 * 60)
        record.update(status="ok", report=report)
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, GPU_TRAIN_CPU, GPU_TRAIN_MEMORY_MIB, GPU_TYPE))
        _log_run(slug, record)
        volume.commit()
    return record


@app.local_entrypoint()
def run_calib_experiment(slug: str, train: str, test: str, epochs: int = 6):
    print(json.dumps(calib_experiment.remote(slug, train, test, epochs), ensure_ascii=False, indent=1))


@app.local_entrypoint()
def run_silver_experiment(slug: str, n_gold: int = 8, n_silver: int = 10, max_usd: float = 6.0,
                          epochs: int = 8, plan_only: bool = True, resume: bool = False):
    """For the silver-train workflow. With plan_only (the default) it only shows the pages.
    With resume it trains the arms still missing in the newest run, without calling Gemini."""
    plan = silver_plan.remote(slug, n_gold, n_silver)
    print(json.dumps({"plan": plan}, ensure_ascii=False, indent=1), flush=True)
    if resume:
        report = silver_train_arms.remote(slug, "", plan["gold"], plan["silver"], plan["test"], epochs)
        print(json.dumps({"report": report}, ensure_ascii=False, indent=1), flush=True)
        return
    if plan_only:
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    silver = silver_prepare.remote(slug, stamp, plan["silver"], max_usd)
    print(json.dumps({"silver": silver}, ensure_ascii=False, indent=1), flush=True)
    report = silver_train_arms.remote(slug, stamp, plan["gold"], plan["silver"], plan["test"], epochs)
    print(json.dumps({"report": report}, ensure_ascii=False, indent=1), flush=True)


@app.function(volumes={DATA.as_posix(): volume}, cpu=TRAIN_CPU, memory=TRAIN_MEMORY_MIB, timeout=3 * 3600)
def e2e_synthetic(pages: int = 8, n_test: int = 2, epochs: int = 10) -> dict:
    """Whole pipeline on a synthetic manuscript with known truth (see maatik_engine/e2e.py)."""
    import zipfile

    from maatik_engine.e2e import run

    t0 = time.monotonic()
    slug = "synthetic-tsel-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    record = {"kind": "e2e-synthetic", "slug": slug, "pages": pages, "started_at": datetime.now(timezone.utc).isoformat(),
              "worker": {"cpu": TRAIN_CPU, "memory_mib": TRAIN_MEMORY_MIB}}
    _start_run(slug, record)
    try:
        text = zipfile.ZipFile(ASSETS / "tsel.zip").read("plain.txt").decode("utf-8").splitlines()
        report = run(_ms_dir(slug), text, ASSETS / "FrankRuhlLibre-Regular.ttf",
                     MODELS / DEFAULT_MODEL / BASE_MODELS[DEFAULT_MODEL]["filename"],
                     pages=pages, n_test=n_test, epochs=epochs, threads=int(TRAIN_CPU))
        report["calibration"]["training"].pop("log_tail", None)
        record.update(status="ok", calibration=report["calibration"])
    except Exception as e:  # noqa: BLE001
        record.update(status="failed", error=str(e)[:2000])
        raise
    finally:
        seconds = round(time.monotonic() - t0, 2)
        record.update(seconds=seconds, estimated_usd=_estimate_usd(seconds, TRAIN_CPU, TRAIN_MEMORY_MIB))
        _log_run(slug, record)
        volume.commit()
    return record


def _transcription_state(slug: str):
    """(file text, file name, paragraphs left out at upload, pages, marks) of the last
    transcription brought in, or None when no file was uploaded."""
    from maatik_engine import transcription as tr

    files = [f for f in sorted((_ms_dir(slug) / "transcription").glob("*")) if f.is_file()]
    if not files:
        return None
    text = tr.read_file(files[-1].read_bytes(), files[-1].name)
    last = _read_json(_ms_dir(slug) / "reports" / "transcription.json", {}) or {}
    skipped = frozenset((last.get("transcription") or {}).get("skipped") or [])
    pages = [(int(f.stem), _read_json(f)) for f in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))]
    marks = (_read_json(_ms_dir(slug) / "manuscript.json", {}) or {}).get("transcription_marks")
    return text, files[-1].name.split("-", 2)[-1], skipped, [(n, p) for n, p in pages if p], marks


def _file_for_assistant(slug: str, page: int) -> dict | None:
    """What the whole transcription file says, for the assistant (assistant.file_context)."""
    from maatik_engine import assistant as asst
    from maatik_engine import transcription as tr

    state = _transcription_state(slug)
    if state is None:
        return None
    text, name, skipped, pages, _ = state
    check = tr.file_check(pages, text, skipped)
    main, _, _ = tr.clean(text, skipped)
    raw = text.split("\n")
    left_text = {}
    for p in check["left_out"]:
        if page in p["pages"] and p["paragraph"] < len(raw):
            left_text[p["paragraph"]] = tr.clean(raw[p["paragraph"]])[0][:asst.LEFT_OUT_EXCERPT]
    return {**check, "page": page, "name": name, "here": asst.file_text_here(check, main, page), "left_out_text": left_text}


@app.function(volumes={DATA.as_posix(): volume}, cpu=1.0, memory=2048, timeout=900)
def transcription_fix(slug: str, targets: list[int], include: list[int], dry_run: bool,
                      revisions: dict, by: str | None = None) -> dict:
    """Fix the placement of the transcription across the book (POST .../transcription/fix).
    Paragraphs left out at upload are put back (they must be among the left-out ones), then the
    file is split again over the pages listed (transcription.fix_pages: approved lines and lines
    corrected by hand are kept). A dry run writes nothing and returns, per page, what would
    change and the page's revision; applying needs those revisions (no page changed in
    between), writes the pages, and keeps the new list of left-out paragraphs for later imports
    and realigns. Errors come back as {"error": Hebrew message}."""
    from maatik_engine import transcription as tr

    volume.reload()
    t0 = time.monotonic()
    state = _transcription_state(slug)
    if state is None:
        return {"error": "לא הועלה קובץ תעתוק לכתב היד הזה."}
    text, _, skipped, pages, marks = state
    known = {n for n, _ in pages}
    if any(n not in known for n in targets):
        return {"error": "יש בבקשה עמוד שלא קיים או שעוד לא זוהה."}
    if any(i not in skipped for i in include):
        return {"error": "אפשר להחזיר רק פסקאות שהושמטו בהעלאה."}
    pasted = [n for n in targets if (_ms_dir(slug) / "transcription" / "pages" / f"{n:04d}.txt").exists()]
    if pasted:
        return {"error": f"לעמודים {', '.join(map(str, pasted))} הודבק תעתוק משלהם. אפשר לשבץ אותם מחדש מהעמוד עצמו."}
    by_number = dict(pages)
    if not dry_run:
        stale = [n for n in targets if revisions.get(str(n)) != by_number[n]["revision"]]
        if stale:
            return {"error": f"עמודים השתנו מאז התצוגה המקדימה ({', '.join(map(str, stale))}). הצג שוב מה ישתנה.",
                    "stale": stale}
    new_skip = frozenset(skipped) - set(include)
    try:
        report = tr.fix_pages(pages, text, targets, skip=new_skip, marks=marks)
    except ValueError as e:
        return {"error": str(e)}
    out = {"dry_run": dry_run, "pages": report, "paragraphs": include, "skipped": sorted(new_skip),
           "revisions": {str(n): by_number[n]["revision"] for n in targets}}
    if not dry_run:
        # The pages as they were, kept for "undo" (transcription_fix_undo).
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        backup = _ms_dir(slug) / "backups" / f"fix-{stamp}"
        backup.mkdir(parents=True, exist_ok=True)
        changed = [r["page"] for r in report if r["changed"]]
        for n in changed:
            shutil.copyfile(_page_dir(slug) / f"{n:04d}.json", backup / f"{n:04d}.json")
        for n in changed:
            pg = by_number[n]
            pg["revision"] += 1
            _write_json(_page_dir(slug) / f"{n:04d}.json", pg)
            out["revisions"][str(n)] = pg["revision"]
        path = _ms_dir(slug) / "reports" / "transcription.json"
        last = _read_json(path, {}) or {}
        if include:
            t = last.setdefault("transcription", {})
            t["skipped"] = sorted(new_skip)
            for p in t.get("paragraphs") or []:
                if p.get("i") in include:
                    p["skipped"] = False
        last.setdefault("fixes", []).append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                             "by": by, "paragraphs": include, "pages": targets, "backup": backup.name,
                                             "skipped_before": sorted(skipped),
                                             "after": {str(n): by_number[n]["revision"] for n in changed}})
        _write_json(path, last)
        out["undo"] = backup.name
    seconds = round(time.monotonic() - t0, 1)
    _log_run(slug, {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": "transcription_fix",
                    "by": by, "dry_run": dry_run, "pages": targets, "paragraphs": include,
                    "changed": sum(r["changed"] for r in report), "seconds": seconds,
                    "estimated_usd": _estimate_usd(seconds, 1.0, 2048)})
    volume.commit()
    return out


@app.function(image=image, volumes={DATA.as_posix(): volume}, timeout=120)
def transcription_fix_undo(slug: str, backup_name: str, by: str | None = None) -> dict:
    """Undo a whole-file fix: the pages it changed go back to how they were, unless a page was
    changed again since (that page is left as it is and named), and the list of left-out
    paragraphs goes back too."""
    volume.reload()
    path = _ms_dir(slug) / "reports" / "transcription.json"
    last = _read_json(path, {}) or {}
    fix = next((f for f in reversed(last.get("fixes") or []) if f.get("backup") == backup_name), None)
    backup = _ms_dir(slug) / "backups" / backup_name
    if fix is None or fix.get("undone") or not backup.is_dir():
        return {"error": "לא מצאתי את התיקון הזה, או שהוא כבר בוטל."}
    restored, kept, revisions = [], [], {}
    for n_s, rev in (fix.get("after") or {}).items():
        n = int(n_s)
        cur = _read_json(_page_dir(slug) / f"{n:04d}.json")
        if cur is None or cur.get("revision") != rev:
            kept.append(n)
            continue
        old = _read_json(backup / f"{n:04d}.json")
        old["revision"] = rev + 1
        _write_json(_page_dir(slug) / f"{n:04d}.json", old)
        restored.append(n)
        revisions[n_s] = rev + 1
    if fix.get("paragraphs") and "skipped_before" in fix:
        t = last.setdefault("transcription", {})
        t["skipped"] = fix["skipped_before"]
        for p in t.get("paragraphs") or []:
            if p.get("i") in fix["paragraphs"]:
                p["skipped"] = True
    fix["undone"] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "by": by,
                     "restored": restored, "kept": kept}
    _write_json(path, last)
    volume.commit()
    return {"restored": restored, "kept": kept, "revisions": revisions}


@app.function(image=assistant_image, volumes={DATA.as_posix(): volume},
              secrets=[modal.Secret.from_name(ASSISTANT_SECRET_NAME)], cpu=0.5, memory=1024, timeout=300)
def assistant_ask(slug: str, page: int, question: str, asked_by: str | None = None,
                  conversation: str | None = None) -> dict:
    """The owner's question about one page, answered by Claude (Claude writes nothing to the
    page; the editor runs a suggested action on the owner's press). Stops at the monthly cap;
    logs every request with its cost. The question and answer are kept in a conversation
    (assistant/<id>.json; a new one when `conversation` is None), whose last turns Claude gets."""
    import os

    from maatik_engine import assistant as asst

    volume.reload()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return {"error": "לא הוגדר מפתח של Claude למנוע."}
    spent = asst.month_spent(ASSISTANT_USAGE)
    if spent >= asst.CAP_USD:
        return {"error": f"העוזר הגיע לתקרה החודשית ({asst.CAP_USD:.0f}$). הוא יחזור לעבוד בתחילת החודש הבא.",
                "month_usd": spent, "cap_usd": asst.CAP_USD}
    pg = _read_json(_page_dir(slug) / f"{page:04d}.json")
    if pg is None:
        return {"error": "העמוד עוד לא זוהה."}
    m = _read_json(_ms_dir(slug) / "manuscript.json", {}) or {}
    m["has_transcription"] = any((_ms_dir(slug) / "transcription").glob("*"))
    try:
        file = _file_for_assistant(slug, page)
    except Exception as e:  # noqa: BLE001 - the page alone is still worth an answer
        print(f"assistant: file context failed: {e!r}")
        file = None
    t0 = time.monotonic()
    error, reply, use = None, None, {}
    try:
        reply, use = asst.ask(question, pg, _page_dir(slug) / pg["image"]["file"], m, file,
                              asst.load_conversation(_ms_dir(slug) / "assistant", conversation) if conversation else None)
    except asst.AssistantError as e:
        error, use = str(e), e.use
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": "assistant", "slug": slug,
           "page": page, "by": asked_by, "seconds": round(time.monotonic() - t0, 1), "usd": use.get("usd", 0.0),
           "input_tokens": use.get("input_tokens"), "output_tokens": use.get("output_tokens"),
           "model": use.get("model"), "error": error}
    _log_run("", row, path=ASSISTANT_USAGE)
    _log_run(slug, row)
    out = {"usd": row["usd"], "month_usd": round(spent + row["usd"], 4), "cap_usd": asst.CAP_USD}
    if not error:
        out["conversation"] = asst.save_turn(_ms_dir(slug) / "assistant", conversation, page, question,
                                             {**reply, "usd": row["usd"]}, asked_by)
    volume.commit()
    return {**out, "error": error} if error else {**out, **reply}


def _review_dir(slug: str) -> Path:
    return _ms_dir(slug) / "reviews"


REVIEW_MODEL = "gemini-4-neon (חשיבה low) + כללים ורשימות"
# measured: rules experiment, Neon low, ליקוטי הלכות pages 17-21, 1.71$ for 5 pages (20.12.2026)
REVIEW_EXPERIMENT_USD_PER_PAGE = 0.34


def _page_scorer(slug: str, pg: dict, work: Path):
    """(scorer, model name): the engine's score of a line's text under the model that reads this
    manuscript now (its calibrated model when it has one: 22.12.2026, before that the general
    model), or (None, name) when the model or kraken does not allow it (that gate is then off)."""
    from maatik_engine import pagejson as pj
    from maatik_engine import rules_experiment as rx

    try:
        weights, name = _active_weights(slug)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"engine_score_off": f"{type(e).__name__}"[:200]}))
        return None, None
    if not Path(weights).exists():
        return None, name
    work.mkdir(parents=True, exist_ok=True)
    img = _page_dir(slug) / pg["image"]["file"]
    link = work / pg["image"]["file"]
    if not link.exists():
        link.symlink_to(img)
    alto = work / f"{Path(pg['image']['file']).stem}.xml"
    alto.write_text(pj.to_alto(pg), encoding="utf-8")
    scorer, err = rx.engine_scorer(Path(weights), [alto])
    if err:
        print(json.dumps({"engine_score_off": err[:200]}))
    return scorer, name


@app.function(image=proofread_image, volumes={DATA.as_posix(): volume},
              secrets=[modal.Secret.from_name(ASSISTANT_SECRET_NAME), modal.Secret.from_name(GEMINI_SECRET_NAME)],
              cpu=2.0, memory=4096, timeout=900, retries=0)
def review_page(slug: str, page: int, asked_by: str | None = None) -> dict:
    """AI review of one page, test site (the owner, 20.12.2026): Gemini Neon with low thinking,
    the owner's rules and the manuscript's three lists (maatik_engine/learning.py, built again
    from the approvals first), then the code gates: what a gate stops is offered as a doubt, and
    the image-fit check's doubts are offered ticked. Every correction is offered (none goes in by
    itself, the owner, 15.12.2026). Kept in reviews/NNNN.json. Counts in the assistant's monthly
    cap and usage log."""
    import copy
    import os
    import tempfile

    from maatik_engine import assistant as asst
    from maatik_engine import learning as ln

    volume.reload()
    if not os.environ.get("GEMINI_API_KEY"):
        return {"error": "לא הוגדר מפתח של Gemini לאתר הבדיקה."}
    spent = asst.month_spent(ASSISTANT_USAGE)
    if spent >= asst.CAP_USD:
        return {"error": f"הגעת לתקרה החודשית של בדיקות ה-AI ({asst.CAP_USD:.0f}$). אפשר להמשיך בתחילת החודש הבא.",
                "month_usd": spent, "cap_usd": asst.CAP_USD}
    path = _page_dir(slug) / f"{page:04d}.json"
    pg = _read_json(path)
    if pg is None:
        return {"error": "העמוד עוד לא זוהה."}
    t0 = time.monotonic()
    error, review = None, None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            scorer, reader = _page_scorer(slug, pg, Path(tmp))
            review, _ = ln.run_review(copy.deepcopy(pg), _page_dir(slug) / pg["image"]["file"], _ms_dir(slug),
                                      asked_by, scorer=scorer, reader=reader)
    except Exception as e:  # noqa: BLE001 - a Hebrew message for the owner
        error = str(e) if isinstance(e, RuntimeError) else f"הבדיקה נכשלה: {type(e).__name__}"
    usd = (review or {}).get("usd", 0.0)
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": "review", "slug": slug, "page": page,
           "by": asked_by, "seconds": round(time.monotonic() - t0, 1), "usd": usd,
           "input_tokens": (review or {}).get("input_tokens"), "output_tokens": (review or {}).get("output_tokens"),
           "model": REVIEW_MODEL, "error": error}
    _log_run("", row, path=ASSISTANT_USAGE)
    _log_run(slug, row)
    if error:
        volume.commit()
        return {"error": error, "usd": usd, "month_usd": round(spent + usd, 4), "cap_usd": asst.CAP_USD}
    # The AI's offers go into the lines at once, each undoable (the owner, 23.12.2026: "להכניס
    # מיד עם ביטול"); its doubts wait for the owner (review.auto_apply). Earlier (15.12.2026):
    # nothing went in by itself.
    from maatik_engine import review as rv

    volume.reload()
    cur = _read_json(path) or pg
    if rv.auto_apply(review, cur):
        cur["revision"] += 1
        _write_json(path, cur)
    review["revision"] = cur["revision"]
    d = _review_dir(slug)
    d.mkdir(parents=True, exist_ok=True)
    old = d / f"{page:04d}.json"
    if old.exists():
        old.rename(d / f"{page:04d}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.json")
    _write_json(old, review)
    volume.commit()
    return {"review": review, "usd": usd, "month_usd": round(spent + usd, 4), "cap_usd": asst.CAP_USD}


@app.function(image=assistant_image, volumes={DATA.as_posix(): volume}, timeout=120)
def auto_apply_page(slug: str, page: int) -> dict:
    """Put the AI's offers of a page's last review into its lines now, as review_page does since
    23.12.2026 (for a review made before). No AI call. Returns how many went in."""
    from maatik_engine import review as rv

    volume.reload()
    path, rev_path = _page_dir(slug) / f"{page:04d}.json", _review_dir(slug) / f"{page:04d}.json"
    pg, review = _read_json(path), _read_json(rev_path)
    if pg is None or review is None:
        return {"error": "no page or no review"}
    n = rv.auto_apply(review, pg)
    if n:
        pg["revision"] += 1
        _write_json(path, pg)
    review["revision"] = pg["revision"]
    _write_json(rev_path, review)
    volume.commit()
    return {"applied": n, "left": sum(1 for it in review.get("items", []) if it.get("status") == "suggested")}


REVIEW_BATCH_CHUNK = 3  # 3 pages at a time (each page runs up to 6 Claude bands), checking the monthly cap between chunks


@app.function(image=assistant_image, volumes={DATA.as_posix(): volume},
              secrets=[modal.Secret.from_name(ASSISTANT_SECRET_NAME)], cpu=0.25, memory=512, timeout=3600)
def review_all(slug: str, pages: list[int], asked_by: str | None = None) -> dict:
    """AI review of many pages of one manuscript (admin only). Calls review_page in small chunks,
    rechecking the monthly Claude cap between chunks so it stops before overspending. Nothing goes
    into any page by itself: every suggestion waits in reviews/NNNN.json for approval in the editor."""
    import os

    from maatik_engine import assistant as asst

    volume.reload()
    batch_path = _review_dir(slug) / "batch.json"
    _review_dir(slug).mkdir(parents=True, exist_ok=True)
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state = {
        "status": "running", "slug": slug, "by": asked_by, "started_at": started_at,
        "updated_at": started_at, "total": len(pages), "done": 0, "done_pages": [],
        "failed": [], "suggestions": 0, "usd": 0.0, "current_pages": [],
        "stopped_cap": False, "error": None,
    }
    if not os.environ.get("ANTHROPIC_API_KEY"):
        state.update(status="failed", error="לא הוגדר מפתח של Claude למנוע.",
                     updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        _write_json(batch_path, state)
        volume.commit()
        return state
    _write_json(batch_path, state)
    volume.commit()

    for i in range(0, len(pages), REVIEW_BATCH_CHUNK):
        volume.reload()
        spent = asst.month_spent(ASSISTANT_USAGE)
        if spent >= asst.CAP_USD:
            state["stopped_cap"] = True
            break
        chunk = pages[i:i + REVIEW_BATCH_CHUNK]
        state["current_pages"] = chunk
        state["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write_json(batch_path, state)
        volume.commit()

        results = list(review_page.starmap([(slug, n, asked_by) for n in chunk], return_exceptions=True))
        for n, res in zip(chunk, results):
            if isinstance(res, BaseException):
                state["failed"].append({"page": n, "error": str(res)[:200]})
            elif res.get("error"):
                state["usd"] = round(state["usd"] + float(res.get("usd") or 0.0), 4)
                if "תקרה" in str(res.get("error")):
                    state["stopped_cap"] = True
                state["failed"].append({"page": n, "error": str(res["error"])[:200]})
            else:
                state["done"] += 1
                state["done_pages"].append(n)
                state["usd"] = round(state["usd"] + float(res.get("usd") or 0.0), 4)
                rv_obj = res.get("review") or {}
                state["suggestions"] += sum(1 for it in (rv_obj.get("items") or []) if it.get("status") == "suggested")
        state["current_pages"] = []
        state["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write_json(batch_path, state)
        volume.commit()
        if state["stopped_cap"]:
            break

    volume.reload()
    state["month_usd"] = asst.month_spent(ASSISTANT_USAGE)
    state["cap_usd"] = asst.CAP_USD
    state["status"] = "done" if (state["done"] > 0 or not state["failed"]) else "failed"
    if state["status"] == "failed" and not state["error"] and state["failed"]:
        state["error"] = state["failed"][0]["error"]
    state["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _write_json(batch_path, state)
    volume.commit()
    return state


@app.function(image=assistant_image, volumes={DATA.as_posix(): volume},
              secrets=[modal.Secret.from_name(ASSISTANT_SECRET_NAME)], cpu=1.0, memory=2048, timeout=600)
def fill_signatures(slug: str, pages: list[int] | None = None, asked_by: str | None = None) -> dict:
    """The printed reading of each empty signature, copied by Claude from the scan
    (maatik_engine/signatures.py), on the given pages (all when None). Nothing is approved.
    Counts in the assistant's monthly cap and usage log, page by page."""
    import os

    import anthropic

    from maatik_engine import assistant as asst
    from maatik_engine import signatures as sg

    volume.reload()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return {"error": "לא הוגדר מפתח של Claude למנוע."}
    client = anthropic.Anthropic()
    files = sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))
    if pages is not None:
        files = [f for f in files if int(f.stem) in set(pages)]
    done, total_usd = [], 0.0
    for f in files:
        spent = asst.month_spent(ASSISTANT_USAGE)
        if spent >= asst.CAP_USD:
            done.append({"page": int(f.stem), "error": "הגיע לתקרה החודשית של Claude"}); break
        pg = _read_json(f)
        if not pg or not sg.empty_signatures(pg):
            continue
        t0 = time.monotonic()
        readings, use, error = sg.ask(client, pg, _page_dir(slug) / pg["image"]["file"])
        usd = use.get("usd", 0.0)
        total_usd += usd
        row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": "signatures", "slug": slug,
               "page": int(f.stem), "by": asked_by, "seconds": round(time.monotonic() - t0, 1), "usd": usd,
               "input_tokens": use.get("input_tokens"), "output_tokens": use.get("output_tokens"), "model": sg.MODEL, "error": error}
        _log_run("", row, path=ASSISTANT_USAGE)
        _log_run(slug, row)
        n = 0
        if readings:
            # The page as it is now (the editor may have saved while Claude was reading).
            volume.reload()
            cur = _read_json(f) or pg
            n = sg.apply(cur, readings, row["at"], asked_by)
            if n:
                cur["revision"] += 1
                _write_json(f, cur)
        volume.commit()
        done.append({"page": int(f.stem), "filled": n, "asked": len(sg.empty_signatures(pg)),
                     "unsure": sum(1 for r in readings if not r["sure"]), "usd": usd, "error": error})
    return {"pages": done, "usd": round(total_usd, 4)}


WRITER_INDEX = SHARED / "writers" / "index.json"


@app.function(volumes={DATA.as_posix(): volume}, cpu=4.0, memory=4096, timeout=1800)
def build_writer_index(started_by: str | None = None) -> dict:
    """The writer finder's references (maatik_engine/writers.py): a fingerprint of every page
    whose writer is known. Built again when a writer is set (about 2 minutes, about 1 cent)."""
    from maatik_engine import writers as wr

    t0 = time.monotonic()
    volume.reload()
    idx = wr.build_index(DATA / "manuscripts")
    idx["built_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    WRITER_INDEX.parent.mkdir(parents=True, exist_ok=True)
    _write_json(WRITER_INDEX, idx)
    seconds = round(time.monotonic() - t0, 1)
    rec = {"kind": "writer_index", "started_at": idx["built_at"], "started_by": started_by, "pages": len(idx["pages"]),
           "writers": len(idx["writers"]), "threshold": idx["threshold"], "seconds": seconds,
           "estimated_usd": _estimate_usd(seconds, 4.0, 4096)}
    _log_run("", rec, path=WRITER_INDEX.parent / "runs.jsonl")
    volume.commit()
    return rec


def _writer_guess_file(slug: str, page: int) -> Path:
    return DATA / "cache" / "writer-guess" / slug / f"{page:04d}.json"


def _writer_guess_key(slug: str, page: int) -> str | None:
    """What a guess depends on: the known writers' index and where the page's lines are, not their
    text. None when there is nothing to guess from."""
    import hashlib

    pg = _read_json(_page_dir(slug) / f"{page:04d}.json")
    if not pg or not WRITER_INDEX.exists():
        return None
    st = WRITER_INDEX.stat()
    lines = [[l.get("region"), l.get("baseline"), l.get("boundary")] for l in pg.get("lines", [])]
    raw = json.dumps([st.st_size, int(st.st_mtime), (pg.get("image") or {}).get("file"), lines])
    return hashlib.sha1(raw.encode()).hexdigest()


def _kept_writer_guess(slug: str, page: int, current: bool) -> dict | None:
    """The guess made for this page; with `current`, only if nothing it depends on changed."""
    kept = _read_json(_writer_guess_file(slug, page))
    if not kept or (current and kept.get("key") != _writer_guess_key(slug, page)):
        return None
    return kept["guess"]


def _guess_writer_once(slug: str, page: int) -> None:
    """After a page is first read (the owner, 22.12.2026: guess when the manuscript comes in, not
    whenever a page is opened): one guess, for a page with no writer. Never fails the reading."""
    try:
        m = _read_json(_ms_dir(slug) / "manuscript.json", {})
        if m.get("writer") or (m.get("page_writers") or {}).get(str(page)):
            return
        if _writer_guess_key(slug, page) and not _writer_guess_file(slug, page).exists():
            writer_guess.spawn(slug, page)
    except Exception as e:  # noqa: BLE001 - the page itself is read and saved
        print(f"writer guess not started: {type(e).__name__}")


@app.function(volumes={DATA.as_posix(): volume}, cpu=1.0, memory=2048, timeout=300)
def writer_guess(slug: str, page: int) -> dict:
    """Who probably wrote this page; the answer is kept, so a page is guessed once."""
    volume.reload()
    key = _writer_guess_key(slug, page)
    guess = _guess_writer(slug, page)
    if key:
        f = _writer_guess_file(slug, page)
        f.parent.mkdir(parents=True, exist_ok=True)
        _write_json(f, {"key": key, "guess": guess})
        volume.commit()
    return guess


def _guess_writer(slug: str, page: int) -> dict:
    """From the page's hand, against the pages whose writer is known."""
    from maatik_engine import writers as wr

    idx = _read_json(WRITER_INDEX)
    if not idx or not idx.get("pages"):
        return {"writer": None, "closeness": "none", "candidates": [], "note": "אין עדיין עמודים עם כותב ידוע"}
    pg = _read_json(_page_dir(slug) / f"{page:04d}.json")
    if not pg:
        return {"writer": None, "closeness": "none", "candidates": [], "note": "העמוד עוד לא זוהה"}
    feat = wr.page_features(_page_dir(slug) / pg["image"]["file"], pg)
    if feat is None:
        return {"writer": None, "closeness": "none", "candidates": [], "note": "אין בעמוד מספיק שורות כתב"}
    return {**wr.guess(idx, feat, skip=(slug, page)), "known_writers": len(idx["writers"]), "built_at": idx.get("built_at")}


@app.function(
    volumes={DATA.as_posix(): volume},
    secrets=[modal.Secret.from_name(API_SECRET_NAME, required_keys=["MAATIK_API_TOKEN"])],
    cpu=0.25,
    memory=512,
)
@modal.concurrent(max_inputs=20)
@modal.asgi_app(label="maatik-test-engine-api")
def api():
    import os

    from fastapi import Depends, FastAPI, HTTPException, Request
    import asyncio

    from fastapi.responses import PlainTextResponse, Response

    from maatik_engine.auth import token_matches

    expected = os.environ["MAATIK_API_TOKEN"]

    def auth(request: Request) -> None:
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or not token_matches(header[7:], expected):
            raise HTTPException(status_code=401, detail="unauthorized")

    def check(slug: str, page: int) -> None:
        if not SLUG_RE.match(slug) or not (1 <= page <= 9999):
            raise HTTPException(status_code=400, detail="bad slug or page")

    web = FastAPI(dependencies=[Depends(auth)], docs_url=None, redoc_url=None, openapi_url=None)

    # One request at a time per container. Reloading the volume while another request
    # of the same container was reading made files and whole directories look missing
    # (empty page lists, 404 on scans). Requests are short, and file bodies are read
    # into memory inside the lock, so nothing is read during a reload.
    one_at_a_time = asyncio.Lock()
    last_reload = [0.0]

    # These wait for another machine or for Modal (the guess takes the lock itself, for its files
    # only): they must not
    # hold everyone else back (22.12.2026: the writer's guess held the text and the scan of the page).
    no_files = re.compile(r"/v1/(health|jobs/[^/]+|manuscripts/[^/]+/pages/[0-9]+/writer-guess)")

    @web.middleware("http")
    async def serialize(request: Request, call_next):
        if request.method == "GET" and no_files.fullmatch(request.url.path):
            return await call_next(request)
        async with one_at_a_time:
            return await call_next(request)

    def fresh(max_age: float = 1.0) -> None:
        """See other containers' commits (training, recognition), at most once a second."""
        if time.monotonic() - last_reload[0] > max_age:
            volume.reload()
            last_reload[0] = time.monotonic()

    @web.get("/v1/health")
    def health():
        return {"ok": True}

    @web.put("/v1/manuscripts/{slug}/pages/{page}/image")
    async def put_image(slug: str, page: int, request: Request):
        check(slug, page)
        body = await request.body()
        if not body or len(body) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="empty or too large")
        if not body.startswith(b"\xff\xd8"):
            raise HTTPException(status_code=415, detail="JPEG only for now")
        dest = _page_dir(slug) / f"{page:04d}.jpg"
        fresh()
        if dest.exists():
            raise HTTPException(status_code=409, detail="page exists; originals are never replaced")
        from maatik_engine.pagestore import deleted_numbers

        if page in deleted_numbers(_read_json(_ms_dir(slug) / "manuscript.json", {})):
            # A deleted page keeps its number, so it can be restored (the uploader takes the next one).
            raise HTTPException(status_code=409, detail="page number belongs to a deleted page")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        log(request, "upload", slug=slug, page=page)
        volume.commit()
        return {"stored": f"{slug}/{page:04d}.jpg", "bytes": len(body)}

    @web.post("/v1/manuscripts/{slug}/pages/{page}/recognize")
    def start_recognize(slug: str, page: int, model: str = "active"):
        check(slug, page)
        if model.startswith("ms:"):
            from maatik_engine import shared

            src = model[3:]
            fresh()
            source = _read_json(_ms_dir(src) / "manuscript.json") if SLUG_RE.match(src) else None
            if source is None:
                raise HTTPException(status_code=404, detail="no such manuscript")
            if not shared.may_borrow(_read_json(_ms_dir(slug) / "manuscript.json", {}), src, source):
                raise HTTPException(status_code=403, detail="המודל של כתב יד אחר מותר רק לעותק שלו, או אם יש לו הרשאת אימון")
            if not source.get("active_model"):
                raise HTTPException(status_code=409, detail="לכתב היד הזה אין מודל מכויל")
        elif model != "active" and model not in BASE_MODELS:
            raise HTTPException(status_code=400, detail="unknown model")
        call = recognize.spawn(slug, page, model)
        return {"job_id": call.object_id}

    from maatik_engine import activity as act
    from maatik_engine import users as usr

    USERS = DATA / "users.json"
    ACTIVITY = DATA / "activity"
    writer = re.sub(r"[^A-Za-z0-9_-]", "", os.environ.get("MODAL_TASK_ID", "local"))[:64] or "local"

    def load_users() -> dict:
        return {u["username"]: u for u in _read_json(USERS, [])}

    def save_users(users: dict) -> None:
        USERS.parent.mkdir(parents=True, exist_ok=True)
        _write_json(USERS, sorted(users.values(), key=lambda u: u["created_at"]))

    def actor(request: Request) -> str | None:
        """The logged-in person, as passed on by the website (which holds the API token)."""
        name = request.headers.get("x-maatik-user", "")
        return name if usr.USERNAME_RE.match(name) else None

    def log(request: Request | None, kind: str, *, user: str | None = None, commit: bool = False, **fields) -> None:
        name = user or (actor(request) if request else None)
        if not name:
            return
        act.append(ACTIVITY, {"user": name, "kind": kind, **{k: v for k, v in fields.items() if v is not None}},
                   writer=writer)
        if commit:
            volume.commit()

    def require_admin(request: Request, users: dict) -> str:
        name = actor(request)
        if not name or users.get(name, {}).get("role") != "admin" or users[name].get("disabled"):
            raise HTTPException(status_code=403, detail="רק מנהל יכול לעשות את זה")
        return name

    # Who may do what (Uriel, 15.12.2026): an editor (מגיה) may do everything except train
    # models (shared-model training, calibrate-all, a manuscript's training permission),
    # manage users (users, invites), and the whole-library runs that cost the most: marking a
    # whole manuscript's doubtful words, rebuilding the lexicon and weighing every mark again. Those stay behind require_admin; the rest needs require_user.
    def require_user(request: Request, users: dict) -> str:
        name = actor(request)
        if not name or name not in users or users[name].get("disabled"):
            raise HTTPException(status_code=403, detail="צריך להתחבר")
        return name

    from maatik_engine import api_people
    from maatik_engine.kept_files import KeptFiles

    # What the many small files say: the statistics (activity, trainings, the assistant's use), and
    # the runs of every manuscript, for the cost estimates.
    kept_small = KeptFiles(DATA / "cache" / "kept-small.json", DATA)
    kept_runs = KeptFiles(DATA / "cache" / "kept-runs.json", DATA)

    def save_kept() -> None:
        if kept_small.save() | kept_runs.save():
            volume.commit()

    api_people.register(web, DATA=DATA, ACTIVITY=ACTIVITY, SLUG_RE=SLUG_RE, volume=volume, fresh=fresh,
                        actor=actor, log=log, require_admin=require_admin, load_users=load_users,
                        save_users=save_users, read_json=_read_json, write_json=_write_json,
                        kept=kept_small, save_kept=save_kept)

    def check_slug(slug: str) -> None:
        if not SLUG_RE.match(slug):
            raise HTTPException(status_code=400, detail="bad slug")

    def job_state(job_id: str) -> dict:
        call = modal.FunctionCall.from_id(job_id)
        try:
            return {"status": "done", "result": call.get(timeout=0)}
        except TimeoutError:
            return {"status": "running"}
        except Exception as e:  # noqa: BLE001
            return {"status": "failed", "error": str(e)[:2000]}

    def still_running(t: dict | None) -> bool:
        """Is the job of a training.json running? Modal stops a function after 24 hours at most, so
        an older one is over, and Modal is not asked about every training there ever was."""
        if not t:
            return False
        try:
            if datetime.now(timezone.utc) - datetime.fromisoformat(t["started_at"]) > timedelta(hours=25):
                return False
        except (KeyError, TypeError, ValueError):
            pass  # no time was kept: ask
        return job_state(t["job_id"])["status"] == "running"

    @web.get("/v1/manuscripts/{slug}")
    def get_manuscript(slug: str):
        check_slug(slug)
        fresh()
        d = _ms_dir(slug)
        if not d.exists():
            raise HTTPException(status_code=404, detail="no such manuscript")
        m = _read_json(d / "manuscript.json", {})
        return {"slug": slug, "name": m.get("name"), "source": m.get("source"),
                "active_model": m.get("active_model"), "split": m.get("split"),
                "page_labels": m.get("page_labels", {}), "script_type": m.get("script_type"),
                "training_permission": m.get("training_permission", "none"), "writer": m.get("writer"),
                "page_writers": m.get("page_writers", {}), "review_rules": m.get("review_rules") or "v1",
                "deleted_pages": [d for d in m.get("deleted_pages", []) if not d.get("restored_at")],
                "has_transcription": any((d / "transcription").glob("*")),
                "transcription_marks": m.get("transcription_marks") or {},
                # How many times the pages were renumbered: the browser asks for scans again.
                "numbering": len(m.get("renumbered", []))}

    @web.put("/v1/manuscripts/{slug}/meta")
    async def put_meta(slug: str, request: Request):
        """Set the display name and page labels (e.g. folio numbers). Nothing else."""
        check_slug(slug)
        body = await request.json()
        fresh(0)
        path = _ms_dir(slug) / "manuscript.json"
        if not _ms_dir(slug).exists():
            raise HTTPException(status_code=404, detail="no such manuscript")
        m = _read_json(path, {})
        if "name" in body:
            name = " ".join(body["name"].split()) if isinstance(body["name"], str) else ""
            if not (1 <= len(name) <= 200):
                raise HTTPException(status_code=422, detail="השם צריך להיות בין 1 ל-200 תווים")
            m["name"] = name
        if "script_type" in body:
            from maatik_engine import shared

            if body["script_type"] is not None and body["script_type"] not in shared.SCRIPT_TYPES:
                raise HTTPException(status_code=422, detail="סוג כתב לא מוכר")
            m["script_type"] = body["script_type"]
        if "training_permission" in body:
            from maatik_engine import shared

            # Who may let a manuscript teach the shared models: an admin only (CLAUDE.md rule 4).
            if load_users().get(actor(request) or "", {}).get("role") != "admin":
                raise HTTPException(status_code=403, detail="רק מנהל יכול לשנות הרשאת אימון")
            if body["training_permission"] not in shared.PERMISSIONS:
                raise HTTPException(status_code=422, detail="הרשאה לא מוכרת")
            m["training_permission"] = body["training_permission"]
            m["training_permission_set"] = {"by": actor(request), "at": datetime.now(timezone.utc).isoformat()}
        if "writer" in body:
            # Who wrote it, in the hand on the pages (not always the author: a copyist writes
            # another's book). Teaches the writer finder (writers.py); empty when unknown.
            w = " ".join(body["writer"].split()) if isinstance(body["writer"], str) else ""
            if len(w) > 200:
                raise HTTPException(status_code=422, detail="שם הכותב: עד 200 תווים")
            m["writer"] = w or None
        if "review_rules" in body:
            # Which rules the AI check of this manuscript uses (maatik_engine/rules_v2.py, test
            # site, 22.12.2026): v1 stays the default until the A/B says otherwise.
            from maatik_engine import rules_v2

            if body["review_rules"] not in rules_v2.VERSIONS:
                raise HTTPException(status_code=422, detail="גרסת כללים לא מוכרת")
            m["review_rules"] = body["review_rules"]
        if "page_writers" in body:
            # Who wrote each page, where a manuscript has more than one hand (letters, documents):
            # {"12": "name"}; an empty name removes the page's own writer (the manuscript's applies).
            pw = body["page_writers"]
            if not isinstance(pw, dict) or not all(str(k).isdigit() and isinstance(v, str) and len(v) <= 200 for k, v in pw.items()):
                raise HTTPException(status_code=422, detail="bad page_writers")
            cur = dict(m.get("page_writers") or {})
            for k, v in pw.items():
                v = " ".join(v.split())
                if v:
                    cur[str(int(k))] = v
                else:
                    cur.pop(str(int(k)), None)
            m["page_writers"] = cur
        if "page_labels" in body:
            labels = body["page_labels"]
            if not isinstance(labels, dict) or not all(
                    str(k).isdigit() and isinstance(v, str) and len(v) <= 40 for k, v in labels.items()):
                raise HTTPException(status_code=422, detail="bad page_labels")
            m["page_labels"] = {str(int(k)): v for k, v in labels.items()}
        _write_json(path, m)
        volume.commit()
        if "writer" in body or "page_writers" in body:
            build_writer_index.spawn(actor(request))
        return {"name": m.get("name"), "page_labels": m.get("page_labels", {}), "script_type": m.get("script_type"),
                "training_permission": m.get("training_permission", "none"), "writer": m.get("writer"),
                "page_writers": m.get("page_writers", {}), "review_rules": m.get("review_rules") or "v1"}

    @web.post("/v1/manuscripts/{slug}/recognize-all")
    def recognize_all(slug: str, request: Request):
        """Recognise every page nobody has worked on yet, with the active model."""
        check_slug(slug)
        fresh()
        pages = _untouched_pages(slug)
        jobs = {str(n): recognize.spawn(slug, n, "active").object_id for n in pages}
        log(request, "recognize_all", slug=slug, pages=len(pages), commit=True)
        return {"pages": pages, "jobs": jobs}

    def approved_to_train(slug: str, m: dict) -> int:
        """_approved_train_lines, from the pages' summaries instead of every page (the caller saves
        the index)."""
        test = set((m.get("split") or {}).get("test", []))
        return sum(p["approved_text"] for n, p in page_index.pages(slug, _page_dir(slug)).items() if n not in test)

    @web.get("/v1/manuscripts/{slug}/training")
    def training(slug: str):
        """State of "improve the model": the running or last job, its epochs so far,
        and how many approved lines were added since the last trained version."""
        check_slug(slug)
        fresh()
        d = _ms_dir(slug)
        t = _read_json(d / "training.json")
        versions = [_read_json(v / "metrics.json") for v in (d / "models").glob("v*")]
        versions = [v for v in versions if v]
        last = max(versions, key=lambda v: int(v["version"][1:]), default=None)
        approved = approved_to_train(slug, _read_json(d / "manuscript.json", {}))
        save_page_index()
        out = {"approved_train_lines": approved,
               "last_trained_lines": last["train_lines"] if last else 0,
               "last_version": last["version"] if last else None,
               "job": None}
        if t:
            state = job_state(t["job_id"])
            if state["status"] == "done":
                state["result"] = {k: state["result"].get(k) for k in ("status", "metrics", "seconds", "estimated_usd",
                                                                       "rerecognize_pages")}
                (state["result"].get("metrics") or {}).get("training", {}).pop("log_tail", None)
            out["job"] = dict(t, **state)
            if state["status"] == "running":
                out["job"]["epochs_done"] = _training_progress(slug)
        return out

    def _parse_export_pages(spec: str) -> set[int] | None:
        spec = (spec or "").strip()
        if not spec:
            return None
        wanted: set[int] = set()
        for part in spec.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                bits = part.split("-", 1)
                if not (bits[0].strip().isdigit() and bits[1].strip().isdigit()):
                    raise HTTPException(status_code=400, detail="רשימת עמודים לא תקינה (למשל: 1, 3, 5-10).")
                a, b = int(bits[0]), int(bits[1])
                if a < 1 or b < a or b > 9999:
                    raise HTTPException(status_code=400, detail="טווח עמודים לא תקין.")
                wanted.update(range(a, b + 1))
            elif part.isdigit():
                n = int(part)
                if n < 1 or n > 9999:
                    raise HTTPException(status_code=400, detail="מספר עמוד לא תקין.")
                wanted.add(n)
            else:
                raise HTTPException(status_code=400, detail="רשימת עמודים לא תקינה (למשל: 1, 3, 5-10).")
        return wanted or None

    def _check_export_source(source: str) -> str:
        if source not in ("current", "model"):
            raise HTTPException(status_code=400, detail="מקור ייצוא לא מוכר.")
        return source

    def _export_pages(slug: str, pages: str = ""):
        check_slug(slug)
        wanted = _parse_export_pages(pages)
        fresh()
        m = _read_json(_ms_dir(slug) / "manuscript.json", {})
        labels = m.get("page_labels", {})
        files = sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))
        total = len(files)
        selected = []
        for f in files:
            n = int(f.stem)
            if wanted is not None and n not in wanted:
                continue
            selected.append((n, labels.get(str(n)), _read_json(f)))
        if wanted is not None and not selected:
            raise HTTPException(status_code=404, detail="העמודים שביקשת לא נמצאו.")
        return m, selected, total, wanted is not None

    def _export_disp(slug: str, name: str, selected: list, total: int, filtered: bool, *,
                     ext: str, source: str, per_page: bool = False) -> str:
        from urllib.parse import quote

        ascii_bits, he_bits = [slug], [name]
        if filtered and len(selected) == 1:
            n = selected[0][0]
            ascii_bits.append(f"p{n:04d}")
            he_bits.append(f"עמוד {n}")
        elif filtered and len(selected) < total:
            ascii_bits.append(f"{len(selected)}pages")
            he_bits.append(f"{len(selected)} עמודים")
        if per_page:
            ascii_bits.append("pages")
            he_bits.append("לפי עמודים")
        if source == "model":
            ascii_bits.append("model")
            he_bits.append("קריאת המודל")
        ascii_name = "-".join(ascii_bits) + f".{ext}"
        he_name = " - ".join(he_bits) + f".{ext}"
        return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(he_name)}"

    @web.get("/v1/manuscripts/{slug}/export.txt")
    def export_txt(slug: str, approved_only: bool = False, source: str = "current",
                   pages: str = "", download: bool = False):
        """The manuscript (or chosen pages) as plain text, page by page, in reading order."""
        from maatik_engine import pagejson as pj

        source = _check_export_source(source)
        m, selected, total, filtered = _export_pages(slug, pages)
        parts = []
        for n, label, page in selected:
            head = f"עמוד {n}" + (f" ({label})" if label else "")
            parts.append(head + "\n" + pj.page_text(page, approved_only=approved_only, source=source))
        text = "\n\n".join(parts) + "\n"
        if download:
            name = m.get("name") or slug
            disp = _export_disp(slug, name, selected, total, filtered, ext="txt", source=source)
            return Response(text.encode("utf-8"), headers={"Content-Disposition": disp},
                            media_type="text/plain; charset=utf-8")
        return PlainTextResponse(text)

    @web.get("/v1/manuscripts/{slug}/export.docx")
    def export_docx(slug: str, approved_only: bool = False, source: str = "current", pages: str = ""):
        """The manuscript (or chosen pages) as a Word document, with a folio heading for every page."""
        from maatik_engine import export_docx as ex

        source = _check_export_source(source)
        m, selected, total, filtered = _export_pages(slug, pages)
        name = m.get("name") or slug
        title = f"{name} · קריאת המודל" if source == "model" else name
        data = ex.build(title, selected, approved_only=approved_only, source=source)
        disp = _export_disp(slug, name, selected, total, filtered, ext="docx", source=source)
        return Response(data, headers={"Content-Disposition": disp},
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    @web.get("/v1/manuscripts/{slug}/export.zip")
    def export_zip(slug: str, kind: str = "txt", approved_only: bool = False,
                   source: str = "current", pages: str = ""):
        """Each page (all or chosen) as its own separate .txt or .docx file inside a ZIP archive."""
        import io
        import zipfile

        from maatik_engine import export_docx as ex
        from maatik_engine import pagejson as pj

        if kind not in ("txt", "docx"):
            raise HTTPException(status_code=400, detail="פורמט לא מוכר (txt או docx).")
        source = _check_export_source(source)
        m, selected, total, filtered = _export_pages(slug, pages)
        name = m.get("name") or slug
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for n, label, page in selected:
                if kind == "txt":
                    head = f"עמוד {n}" + (f" ({label})" if label else "")
                    body = head + "\n" + pj.page_text(page, approved_only=approved_only, source=source) + "\n"
                    zf.writestr(f"{n:04d}.txt", body.encode("utf-8"))
                else:
                    title = f"{name} · {ex.page_heading(n, label)}" + (" · קריאת המודל" if source == "model" else "")
                    zf.writestr(f"{n:04d}.docx", ex.build(title, [(n, label, page)],
                                                          approved_only=approved_only, source=source))
        disp = _export_disp(slug, name, selected, total, filtered, ext="zip", source=source, per_page=True)
        return Response(buf.getvalue(), headers={"Content-Disposition": disp}, media_type="application/zip")

    @web.post("/v1/manuscripts/{slug}/transcription")
    async def import_transcription(slug: str, request: Request, filename: str = "transcription.docx",
                                   dry_run: bool = True, skip: str = "", from_last: bool = False):
        """Bring in a transcription (Word or text): split it over the recognised lines of every
        page (maatik_engine/transcription.py). With dry_run (the default) nothing is written:
        the report says what would happen. Pages already worked on in the editor are kept."""
        import copy

        from maatik_engine import transcription as tr

        check_slug(slug)
        if from_last:
            # The transcription brought in last, split again (after marking where it starts).
            kept = [f for f in sorted((_ms_dir(slug) / "transcription").glob("*")) if f.is_file()]
            if not kept:
                raise HTTPException(status_code=404, detail="לא הועלה קובץ תעתוק לכתב היד הזה.")
            data, name = kept[-1].read_bytes(), kept[-1].name.split("-", 2)[-1]
        else:
            data = await request.body()
            if not data or len(data) > tr.MAX_BYTES:
                raise HTTPException(status_code=422, detail="קובץ ריק או גדול מ-20MB")
            name = Path(filename).name[:200] or "transcription.docx"
        try:
            text = tr.read_file(data, name)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        except Exception as e:  # noqa: BLE001 - a broken file
            raise HTTPException(status_code=422, detail=f"לא הצלחתי לקרוא את הקובץ: {e}") from e
        fresh(0)
        if not _ms_dir(slug).exists():
            raise HTTPException(status_code=404, detail="no such manuscript")
        files = sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))
        if not files:
            raise HTTPException(status_code=409, detail="אין עדיין עמודים מזוהים. זהה את העמודים קודם.")
        pages = [(int(f.stem), _read_json(f)) for f in files]
        work = copy.deepcopy(pages) if dry_run else pages
        # Paragraphs the person left out (not on the pages: a catalogue line, a title).
        if not re.fullmatch(r"(\d{1,5}(,\d{1,5}){0,500})?", skip):
            raise HTTPException(status_code=422, detail="bad skip")
        skipped = frozenset(int(i) for i in skip.split(",") if i)
        marks = (_read_json(_ms_dir(slug) / "manuscript.json", {}) or {}).get("transcription_marks")
        try:
            rep = tr.apply(work, text, file_name=name, by=actor(request), skip=skipped, marks=marks)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        rep["dry_run"] = dry_run
        if dry_run:
            return rep
        keep = _ms_dir(slug) / "transcription"
        keep.mkdir(exist_ok=True)
        if not from_last:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            (keep / f"{stamp}-{name}").write_bytes(data)
        for (n, pg), info in zip(work, rep["pages"]):
            if info["written"]:
                _write_json(_page_dir(slug) / f"{n:04d}.json", pg)
        (_ms_dir(slug) / "reports").mkdir(exist_ok=True)
        _write_json(_ms_dir(slug) / "reports" / "transcription.json", rep)
        log(request, "transcription_import", slug=slug, pages=rep["pages_written"],
            approved=rep["totals"]["approved"], suggested=rep["totals"]["suggested"])
        volume.commit()
        return rep

    @web.post("/v1/manuscripts/{slug}/pages/{page}/realign")
    async def realign_transcription(slug: str, page: int, request: Request):
        """Split the last transcription brought in over this page's lines again, in their
        current order (after the person put them in reading order). Body: {"revision": n}.
        Returns the page as saved."""
        from maatik_engine import transcription as tr

        check(slug, page)
        body = await request.json()
        fresh(0)
        files = [f for f in sorted((_ms_dir(slug) / "transcription").glob("*")) if f.is_file()]
        pasted = _ms_dir(slug) / "transcription" / "pages" / f"{page:04d}.txt"
        if not files and not pasted.exists():
            raise HTTPException(status_code=404, detail="לא הועלה תעתוק לכתב היד הזה.")
        last = _read_json(_ms_dir(slug) / "reports" / "transcription.json", {}) or {}
        skipped = frozenset((last.get("transcription") or {}).get("skipped") or [])
        path = _page_dir(slug) / f"{page:04d}.json"
        pg = _read_json(path)
        if pg is None:
            raise HTTPException(status_code=404, detail="page not recognised yet")
        if body.get("revision") != pg["revision"]:
            raise HTTPException(status_code=409, detail={"message": "page changed since you loaded it",
                                                         "revision": pg["revision"]})
        try:
            if pasted.exists():
                # The person pasted this page's own transcription: only it is split again.
                info = {**tr.apply_page(pg, pasted.read_text(encoding="utf-8")), "page": page}
            else:
                text = tr.read_file(files[-1].read_bytes(), files[-1].name)
                pages = [(int(f.stem), pg if int(f.stem) == page else _read_json(f))
                         for f in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))]
                marks = (_read_json(_ms_dir(slug) / "manuscript.json", {}) or {}).get("transcription_marks")
                info = tr.realign_page(pages, text, page, skip=skipped, marks=marks)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        if info["changed"]:
            pg["revision"] += 1
            _write_json(path, pg)
            log(request, "transcription_realign", slug=slug, page=page, changed=info["changed"])
            volume.commit()
        return {**info, "page_json": pg}

    @web.post("/v1/manuscripts/{slug}/transcription/fix")
    async def fix_transcription(slug: str, request: Request):
        """Fix the placement of the transcription across the book (the assistant's fix_file;
        any signed-in user). Body: {"pages": [n, ...], "paragraphs": [i, ...], "dry_run": true,
        "revisions": {"n": revision}}. A job (transcription_fix): a dry run returns what would
        change on each page; applying needs the revisions the dry run returned."""
        check_slug(slug)
        fresh(0)
        who = require_user(request, load_users())
        body = await request.json()
        dry_run = body.get("dry_run", True) is not False
        try:
            targets = sorted({int(n) for n in body.get("pages") or []})
            include = sorted({int(i) for i in body.get("paragraphs") or []})
            revisions = {str(int(k)): int(v) for k, v in (body.get("revisions") or {}).items()}
        except (TypeError, ValueError, AttributeError):
            raise HTTPException(status_code=422, detail="bad pages, paragraphs or revisions")
        if not targets or len(targets) > 60:
            raise HTTPException(status_code=422, detail="צריך לבחור בין עמוד אחד ל-60 עמודים.")
        if not any((_ms_dir(slug) / "transcription").glob("*")):
            raise HTTPException(status_code=404, detail="לא הועלה קובץ תעתוק לכתב היד הזה.")
        call = transcription_fix.spawn(slug, targets, include, dry_run, revisions, who)
        if not dry_run:
            log(request, "transcription_fix", slug=slug, pages=targets, paragraphs=include)
        return {"job_id": call.object_id}

    @web.post("/v1/manuscripts/{slug}/transcription/fix/undo")
    async def undo_fix_transcription(slug: str, request: Request):
        """Undo a whole-file fix (any signed-in user). Body: {"undo": "<name the fix returned>"}. A job."""
        check_slug(slug)
        fresh(0)
        who = require_user(request, load_users())
        name = (await request.json()).get("undo")
        if not isinstance(name, str) or not re.fullmatch(r"fix-\d{8}T\d{6}", name):
            raise HTTPException(status_code=422, detail="bad undo name")
        call = transcription_fix_undo.spawn(slug, name, who)
        log(request, "transcription_fix_undo", slug=slug, undo=name)
        return {"job_id": call.object_id}

    @web.post("/v1/manuscripts/{slug}/pages/{page}/transcription")
    async def paste_page_transcription(slug: str, page: int, request: Request):
        """The person pasted the transcription of this one page. Body: {"revision": n, "text": "..."}.
        It is cleaned and split over the page's lines in their current order
        (transcription.apply_page), kept for a later realign of this page, and the page is
        saved. Returns the counts and the page as saved."""
        from maatik_engine import transcription as tr

        check(slug, page)
        body = await request.json()
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > tr.MAX_PAGE_CHARS:
            raise HTTPException(status_code=422, detail="הטקסט ריק או ארוך מדי (עד 50,000 תווים לעמוד).")
        fresh(0)
        path = _page_dir(slug) / f"{page:04d}.json"
        pg = _read_json(path)
        if pg is None:
            raise HTTPException(status_code=404, detail="page not recognised yet")
        if body.get("revision") != pg["revision"]:
            raise HTTPException(status_code=409, detail={"message": "page changed since you loaded it",
                                                         "revision": pg["revision"]})
        try:
            info = {**tr.apply_page(pg, text), "page": page}
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        keep = _ms_dir(slug) / "transcription" / "pages"
        keep.mkdir(parents=True, exist_ok=True)
        (keep / f"{page:04d}.txt").write_text(text, encoding="utf-8")
        pg["revision"] += 1
        _write_json(path, pg)
        log(request, "transcription_page", slug=slug, page=page, approved=info["approved"],
            suggested=info["suggested"], unmatched=info["unmatched"])
        volume.commit()
        return {**info, "page_json": pg}

    @web.post("/v1/manuscripts/{slug}/transcription-marks")
    async def set_transcription_marks(slug: str, request: Request):
        """Where the transcription starts or ends, marked by the person on a line, for when the
        engine does not find it alone. Body: {"which": "start"|"end", "page": n, "line": "l_…"},
        or {"which": …, "page": null} to take the mark off. Used by the next upload of a
        transcription and by "split the transcription again" (transcription.text_span)."""
        check_slug(slug)
        body = await request.json()
        which = body.get("which")
        if which not in ("start", "end"):
            raise HTTPException(status_code=422, detail="which must be start or end")
        fresh(0)
        mpath = _ms_dir(slug) / "manuscript.json"
        m = _read_json(mpath)
        if m is None:
            raise HTTPException(status_code=404, detail="no such manuscript")
        marks = dict(m.get("transcription_marks") or {})
        if body.get("page") is None:
            marks.pop(which, None)
        else:
            page, lid = body.get("page"), body.get("line")
            if not (isinstance(page, int) and isinstance(lid, str) and re.fullmatch(r"l_[0-9a-f]{12}", lid)):
                raise HTTPException(status_code=422, detail="page and line needed")
            pg = _read_json(_page_dir(slug) / f"{page:04d}.json")
            if not pg or not any(l["id"] == lid for l in pg["lines"]):
                raise HTTPException(status_code=404, detail="אין שורה כזו בעמוד")
            marks[which] = {"page": page, "line": lid}
        m["transcription_marks"] = marks
        _write_json(mpath, m)
        log(request, "transcription_mark", slug=slug, which=which, page=body.get("page"))
        volume.commit()
        return {"transcription_marks": marks}

    @web.post("/v1/manuscripts/{slug}/pages/order-from-transcription")
    async def order_pages_from_transcription(slug: str, request: Request):
        """Renumber the pages in the order their text comes in the last transcription brought in
        (admin or proofreader). Body: {"dry_run": true|false}. With dry_run, nothing changes: the answer
        says which page would get which number. Pages keep the numbers they have between them;
        everything that belongs to a page goes with it (pagestore.renumber_pages)."""
        from maatik_engine import pagestore, shared
        from maatik_engine import transcription as tr

        check_slug(slug)
        body = await request.json()
        dry_run = body.get("dry_run", True) is not False
        fresh(0)
        who = actor(request)
        if not who or load_users().get(who, {}).get("disabled"):
            raise HTTPException(status_code=403, detail="צריך להתחבר כדי לסדר את העמודים")
        files = [f for f in sorted((_ms_dir(slug) / "transcription").glob("*")) if f.is_file()]
        if not files:
            raise HTTPException(status_code=404, detail="לא הועלה קובץ תעתוק לכתב היד הזה, ולכן אין לפי מה לסדר.")
        last = _read_json(_ms_dir(slug) / "reports" / "transcription.json", {}) or {}
        skipped = frozenset((last.get("transcription") or {}).get("skipped") or [])
        pages = [(int(f.stem), _read_json(f)) for f in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))]
        pages = [(n, p) for n, p in pages if p]
        scans = sorted(int(p.stem) for p in _page_dir(slug).glob("[0-9][0-9][0-9][0-9].jpg"))
        if [n for n, _ in pages] != scans:
            raise HTTPException(status_code=409, detail="יש עמודים שעוד לא זוהו. זהה את כל העמודים קודם.")
        try:
            main, _, _ = tr.clean(tr.read_file(files[-1].read_bytes(), files[-1].name), skipped)
            order, where = tr.text_order(pages, main)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        mapping = {old: new for old, new in zip(order, scans) if old != new}
        out = {"order": order, "map": {str(k): v for k, v in mapping.items()},
               "not_found": [w["page"] for w in where if w["placed"] == "number"], "dry_run": dry_run}
        if dry_run or not mapping:
            return out
        busy = [_ms_dir(slug) / "training.json"] + [SHARED / shared.layer_name(t) / "training.json"
                                                    for t in [None, *shared.SCRIPT_TYPES]]
        for tpath in busy:
            t = _read_json(tpath)
            if t and job_state(t["job_id"])["status"] == "running":
                raise HTTPException(status_code=409, detail="רץ עכשיו אימון. אפשר לסדר את העמודים כשהוא יסתיים.")
        try:
            pagestore.renumber_pages(_ms_dir(slug), order, by=who)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        log(request, "pages_renumber", slug=slug, moved=len(mapping))
        volume.commit()
        return out

    @web.get("/v1/manuscripts/{slug}/transcription")
    def last_transcription_import(slug: str):
        """The report of the last transcription brought in, or 404."""
        check_slug(slug)
        fresh()
        rep = _read_json(_ms_dir(slug) / "reports" / "transcription.json")
        if rep is None:
            raise HTTPException(status_code=404, detail="no transcription imported yet")
        return rep

    # Modal's bill for the engine in December 2026 (29.32$) was 2.2 times what the runs logged
    # (13.12$): parallel workers whose records were overwritten, machines that stay up a little
    # after a job (STATUS.md, 15.12.2026). An estimate from the logged runs is shown with it.
    BILLED_OVER_LOGGED = 2.2

    def _logged_runs(paths, kinds: set[str]) -> list[dict]:
        from maatik_engine import runlog

        return [r for path in paths for r in runlog.read(path, kept_runs)
                if r.get("kind") in kinds and r.get("status") in ("ok", "partial") and r.get("estimated_usd") is not None]

    def _doubt_estimate(slug: str) -> dict:
        """What marking the whole manuscript would cost, from the doubt runs logged so far: this
        manuscript's own when it has some (its pages are like each other), otherwise all of them."""
        pages = sum(1 for _ in _page_dir(slug).glob("[0-9][0-9][0-9][0-9].json"))

        def per_page(runs):
            n = sum(len((r.get("summary") or {}).get("pages") or []) for r in runs)
            usd = sum(r["estimated_usd"] for r in runs if (r.get("summary") or {}).get("pages"))
            return (usd / n, n) if n else (None, 0)

        own = _logged_runs([_ms_dir(slug) / "runs.jsonl"], {"doubt"})
        rate, n = per_page(own)
        basis = "this manuscript"
        if rate is None:
            rate, n = per_page(_logged_runs((DATA / "manuscripts").glob("*/runs.jsonl"), {"doubt"}))
            basis = "all manuscripts"
        if rate is None:
            return {"pages": pages, "usd": None, "usd_billed": None, "based_on_pages": 0, "basis": None}
        return {"pages": pages, "usd_per_page": round(rate, 4), "usd_billed_per_page": round(rate * BILLED_OVER_LOGGED, 4),
                "usd": round(rate * pages, 2),
                "usd_billed": round(rate * pages * BILLED_OVER_LOGGED, 2), "based_on_pages": n, "basis": basis}

    def _lexicon_estimate(kind: str) -> dict:
        """The cost of the last (up to 5) logged runs of build_lexicon or rescore_doubt."""
        runs = _logged_runs([DATA / "lexicon" / "runs.jsonl"], {kind})[-5:]
        if not runs:
            return {"kind": kind, "usd": None, "usd_billed": None, "based_on_runs": 0}
        usd = sum(r["estimated_usd"] for r in runs) / len(runs)
        sec = sum(r.get("seconds") or 0 for r in runs) / len(runs)
        return {"kind": kind, "usd": round(usd, 2), "usd_billed": round(usd * BILLED_OVER_LOGGED, 2),
                "minutes": round(sec / 60, 1), "based_on_runs": len(runs)}

    @web.get("/v1/manuscripts/{slug}/doubt/estimate")
    def doubt_estimate(slug: str, request: Request):
        """What "mark doubtful words" on the whole manuscript would cost (admin only)."""
        check_slug(slug)
        fresh()
        if actor(request):
            require_admin(request, load_users())
        est = _doubt_estimate(slug)
        save_kept()
        return est

    @web.post("/v1/manuscripts/{slug}/doubt")
    def start_doubt(slug: str, request: Request):
        """Mark the doubtful words on every recognised page (admin only: BEREL on 8 cores, the
        dearest run of December 2026; see /doubt/estimate). Since 15.12.2026 pages are not marked
        by themselves when they are read: an admin starts this, or the page's own run below."""
        check_slug(slug)
        fresh()
        if actor(request):  # through the site: admins only; without a user: the engine token holder
            require_admin(request, load_users())
        if not LEXICON.exists():
            raise HTTPException(status_code=409, detail="המילון עוד לא נבנה. מנהל בונה אותו פעם אחת.")
        if not any(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json")):
            raise HTTPException(status_code=409, detail="אין עמודים מזוהים")
        return {"job_id": doubt_all.spawn(slug, actor(request)).object_id}

    @web.post("/v1/manuscripts/{slug}/pages/{page}/doubt")
    def start_page_doubt(slug: str, page: int, request: Request):
        """Mark the doubtful words on one page (admin only, the editor's button; 15.12.2026)."""
        check(slug, page)
        fresh()
        if actor(request):
            require_admin(request, load_users())
        if not LEXICON.exists():
            raise HTTPException(status_code=409, detail="המילון עוד לא נבנה. מנהל בונה אותו פעם אחת.")
        if not (_page_dir(slug) / f"{page:04d}.json").exists():
            raise HTTPException(status_code=409, detail="העמוד עוד לא זוהה")
        log(request, "doubt_page", slug=slug, page=page)
        return {"job_id": doubt_pages.spawn(slug, [page], actor(request)).object_id}

    @web.get("/v1/manuscripts/{slug}/doubt-stats")
    def doubt_stats(slug: str):
        """How well the marks did, on the lines the person approved: of the words the engine
        read wrong, how many were marked. Only lines with marks for the same engine reading."""
        from maatik_engine import doubt
        from maatik_engine.metrics import normalize

        check_slug(slug)
        fresh()
        pages_with = 0
        t = {"words": 0, "wrong": 0, "wrong_marked": 0, "marked": 0, "high": 0, "high_wrong": 0}
        for f in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].doubt.json")):
            d = _read_json(f)
            pg = _read_json(f.with_name(f.name.replace(".doubt", "")))
            if not d or not pg:
                continue
            pages_with += 1
            for l in pg["lines"]:
                v = d["lines"].get(l["id"])
                if (not v or l["status"] != "approved" or l["source"] != "engine"
                        or l.get("engine_text", "") != v["engine_text"]):
                    continue
                words = [w for w in l["words"] if normalize(w.get("text", ""))]
                hw = [normalize(w["text"]) for w in words]
                ref = doubt.word_align(hw, normalize(l["text"]).split(" "))
                for h, r, m in zip(hw, ref, v["marks"]):
                    bad = r != h
                    t["words"] += 1
                    t["wrong"] += bad
                    t["marked"] += m["level"] is not None
                    t["wrong_marked"] += bad and m["level"] is not None
                    t["high"] += m["level"] == "high"
                    t["high_wrong"] += bad and m["level"] == "high"
        return dict(t, pages_with_marks=pages_with)

    @web.post("/v1/lexicon")
    def start_build_lexicon(request: Request):
        """Build (or rebuild) the word-form lexicon from Sefaria. Admin only; about 10 minutes."""
        if actor(request):  # through the site: admins only; without a user: the engine token holder
            require_admin(request, load_users())
        return {"job_id": build_lexicon.spawn(actor(request)).object_id}

    @web.post("/v1/lexicon/rescore")
    def start_rescore(request: Request):
        """Weigh the marks already made against today's lexicon (rescore_doubt). Admin only."""
        if actor(request):
            require_admin(request, load_users())
        return {"job_id": rescore_doubt.spawn(None, actor(request)).object_id}

    @web.get("/v1/lexicon/estimate")
    def lexicon_estimate(request: Request):
        """What rebuilding the lexicon and weighing the marks again would cost (admin only)."""
        fresh()
        if actor(request):
            require_admin(request, load_users())
        return {"build": _lexicon_estimate("build_lexicon"), "rescore": _lexicon_estimate("rescore_doubt")}

    @web.get("/v1/lexicon")
    def lexicon_info():
        fresh()
        meta = _read_json(LEXICON.with_name("sefaria-forms.meta.json"))
        if meta is None:
            raise HTTPException(status_code=404, detail="no lexicon yet")
        return meta

    @web.get("/v1/dictionary")
    def get_dictionary():
        """The words added to the dictionary, newest first, and the sources of the lexicon."""
        fresh()
        words = sorted(_user_words().values(), key=lambda w: w.get("at", ""), reverse=True)
        sources = {"sefaria": _read_json(LEXICON.with_name("sefaria-forms.meta.json"))}
        for n in EXTRA_LEXICONS:
            m = _read_json(LEXICON.with_name(f"extra-{n}.meta.json"))
            if m:
                sources[n] = {k: m.get(k) for k in ("forms", "tokens", "built_at", "licence", "versions_used", "files", "pages")
                              if m.get(k) is not None}
        # The words of approved lines (approved_words.py): each with the number of pages it is
        # approved on, and the words the person took out.
        from maatik_engine import approved_words as aw

        index = _approved_index()
        c = aw.counts(index)
        approved = {"words": [{"w": w, "pages": n} for w, n in sorted(c.items(), key=lambda x: (-x[1], x[0]))],
                    "removed": sorted(({"w": w, **v} for w, v in index.get("removed", {}).items()),
                                      key=lambda x: x.get("at", ""), reverse=True),
                    "built_at": index.get("built_at"), "rule": APPROVED_RULE,
                    "counts_ready": _counts_db().exists()}
        return {"words": words, "sources": sources, "approved": approved}

    @web.post("/v1/dictionary")
    async def add_to_dictionary(request: Request):
        """Add a word to the dictionary: it is not marked as doubtful any more, anywhere."""
        from maatik_engine import doubt

        name = actor(request)
        if not name:
            raise HTTPException(status_code=403, detail="צריך להתחבר")
        body = await request.json()
        f = doubt.valid_user_word(str(body.get("word", "")))
        if not f:
            raise HTTPException(status_code=422, detail="אפשר להוסיף למילון רק מילה עברית אחת")
        fresh(0)
        # A word of approved lines that was taken out comes back with it.
        from maatik_engine import approved_words as aw

        index = _approved_index()
        if f in index.get("removed", {}):
            _write_json(_approved_path(), aw.unremove(index, f))
            volume.commit()
        words = _user_words()
        if f not in words:
            words[f] = {"w": f, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "by": name,
                        **({"slug": body["slug"]} if SLUG_RE.match(str(body.get("slug", ""))) else {})}
            USER_WORDS.parent.mkdir(parents=True, exist_ok=True)
            _write_json(USER_WORDS, {"words": list(words.values())})
            log(request, "dictionary_add", word=f)
            volume.commit()
        return {"word": f, "count": len(words)}

    @web.post("/v1/dictionary/remove")
    async def remove_from_dictionary(request: Request):
        """Take a word out of the dictionary: it is marked again where the engine doubts it."""
        from maatik_engine import doubt

        name = actor(request)
        if not name:
            raise HTTPException(status_code=403, detail="צריך להתחבר")
        body = await request.json()
        f = doubt.valid_user_word(str(body.get("word", ""))) or str(body.get("word", ""))
        fresh(0)
        words = _user_words()
        changed = words.pop(f, None) is not None
        if changed:
            _write_json(USER_WORDS, {"words": list(words.values())})
        # A word of approved lines stays out until it is added by hand again.
        from maatik_engine import approved_words as aw

        index = _approved_index()
        if f in aw.known(index):
            _write_json(_approved_path(), aw.remove(index, f, datetime.now(timezone.utc).isoformat(timespec="seconds"), name))
            changed = True
        if changed:
            log(request, "dictionary_remove", word=f)
            volume.commit()
        return {"word": f, "count": len(words)}

    @web.post("/v1/dictionary/approved/rebuild")
    def rebuild_approved_words(request: Request):
        """Make the index of approved words again from every page (file reads only, no model).
        Keeps the words the person took out."""
        from maatik_engine import approved_words as aw

        fresh(0)
        require_user(request, load_users())
        index = _approved_rebuild()
        log(request, "dictionary_approved_rebuild")
        volume.commit()
        return {"pages": len(index["pages"]), "words": len(aw.known(index)), "built_at": index["built_at"]}

    @web.get("/v1/manuscripts/{slug}/learning")
    def get_learning(slug: str):
        """What the AI check learns about this manuscript (maatik_engine/learning.py): the engine's
        usual mistakes, the glossary and the AI's own mistakes, as last built after an approval;
        built now, without saving, when no approval has built them yet."""
        from maatik_engine import learning as ln

        check_slug(slug)
        fresh()
        d = _ms_dir(slug)
        if not d.exists():
            raise HTTPException(status_code=404, detail="no such manuscript")
        data = _read_json(d / ln.LEARN_DIR / "lists.json") or ln.build(d)
        meta = _read_json(d / "manuscript.json") or {}
        return {**data, "name": meta.get("name") or slug, "model": REVIEW_MODEL,
                "score_over": data.get("score_over"), "rules": ln.rules_of(d)}

    @web.get("/v1/manuscripts/{slug}/error-report")
    def get_error_report(slug: str):
        """The last report of where the model goes wrong (see error_report), or 404."""
        check_slug(slug)
        fresh()
        rep = _read_json(_ms_dir(slug) / "reports" / "errors.json")
        if rep is None:
            raise HTTPException(status_code=404, detail="no report yet")
        return rep

    @web.post("/v1/manuscripts/{slug}/error-report")
    def start_error_report(slug: str, request: Request):
        """Make a new report with the active model. A few minutes, a few cents."""
        check_slug(slug)
        fresh()
        m = _read_json(_ms_dir(slug) / "manuscript.json")
        if m is None:
            raise HTTPException(status_code=404, detail="no such manuscript")
        if not (m.get("split") or {}).get("test"):
            raise HTTPException(status_code=409, detail="אין עדיין עמודי בדיקה. הם נקבעים באימון הראשון.")
        return {"job_id": error_report.spawn(slug, actor(request)).object_id}

    @web.get("/v1/manuscripts/{slug}/search")
    def search(slug: str, q: str, whole: bool = True):
        """Lines across the manuscript whose text contains `q`, page by page."""
        from maatik_engine import textops as tx

        check_slug(slug)
        try:
            pat = tx.pattern(q, whole)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="מה לחפש: 1 עד 200 תווים") from e
        fresh()
        hits, total = [], 0
        for f in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json")):
            for h in tx.search_page(_read_json(f), pat):
                total += 1
                if len(hits) < tx.MAX_HITS:
                    hits.append(dict(h, page=int(f.stem)))
        return {"hits": hits, "total": total, "truncated": total > len(hits)}

    @web.post("/v1/manuscripts/{slug}/replace")
    async def replace(slug: str, request: Request):
        """Replace `find` with `replace` in the chosen lines (from a search), on every page they
        are on. Each changed page gets a new revision, so an editor still holding the old one
        must reload it rather than overwrite the replacement."""
        from maatik_engine import textops as tx

        check_slug(slug)
        body = await request.json()
        find, repl, targets = body.get("find"), body.get("replace"), body.get("targets")
        if not isinstance(find, str) or not isinstance(repl, str) or len(repl) > tx.MAX_FIND:
            raise HTTPException(status_code=422, detail="find and replace must be text, up to 200 characters")
        if not isinstance(targets, list) or not (1 <= len(targets) <= 2000):
            raise HTTPException(status_code=422, detail="targets: 1 to 2000 lines")
        try:
            pat = tx.pattern(find, bool(body.get("whole", True)))
        except ValueError as e:
            raise HTTPException(status_code=422, detail="מה לחפש: 1 עד 200 תווים") from e
        by_page: dict[int, set[str]] = {}
        for t in targets:
            if not (isinstance(t, dict) and isinstance(t.get("page"), int) and isinstance(t.get("line_id"), str)):
                raise HTTPException(status_code=422, detail="bad target")
            check(slug, t["page"])
            by_page.setdefault(t["page"], set()).add(t["line_id"])
        fresh(0)
        revisions, lines_changed = {}, 0
        for n, ids in sorted(by_page.items()):
            path = _page_dir(slug) / f"{n:04d}.json"
            pg = _read_json(path)
            if pg is None:
                continue
            before = [dict(l) for l in pg["lines"]]
            k = tx.replace_in_page(pg, pat, repl, ids)
            if k:
                pg["revision"] += 1
                _write_json(path, pg)
                log(request, "save", slug=slug, page=n, changes=act.save_diff(before, pg["lines"]))
                revisions[str(n)] = pg["revision"]
                lines_changed += k
        if revisions:
            volume.commit()
        return {"lines_changed": lines_changed, "pages_changed": len(revisions), "revisions": revisions}

    @web.post("/v1/manuscripts/{slug}/pages/{page}/sideways")
    def start_sideways(slug: str, page: int, request: Request):
        """Read the writing that runs sideways on a page (a job, like recognition)."""
        check(slug, page)
        call = read_sideways.spawn(slug, page, actor(request))
        log(request, "read_sideways", slug=slug, page=page)
        return {"job_id": call.object_id}

    @web.post("/v1/manuscripts/{slug}/pages/{page}/reading-order")
    def fix_reading_order(slug: str, page: int):
        """Put the page's lines in reading order (right column before left). Text and
        approvals are untouched; only the order changes."""
        from maatik_engine.layout import reading_order

        check(slug, page)
        fresh(0)
        path = _page_dir(slug) / f"{page:04d}.json"
        pg = _read_json(path)
        if pg is None:
            raise HTTPException(status_code=404, detail="page not recognised yet")
        before = [l["id"] for l in sorted(pg["lines"], key=lambda l: l["order"])]
        pg["lines"] = reading_order(sorted(pg["lines"], key=lambda l: l["order"]))
        changed = before != [l["id"] for l in pg["lines"]]
        if changed:
            pg["revision"] += 1
            _write_json(path, pg)
            volume.commit()
        return {"changed": changed, "revision": pg["revision"]}

    @web.post("/v1/manuscripts")
    async def create_manuscript(request: Request):
        """A new, empty manuscript. Its address (slug) is made up here; the name is free text."""
        import secrets as _secrets

        body = await request.json()
        name = str(body.get("name", "")).strip()
        if not (1 <= len(name) <= 200):
            raise HTTPException(status_code=422, detail="שם כתב היד: 1 עד 200 תווים")
        fresh(0)
        slug = "ms-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + _secrets.token_hex(2)
        while _ms_dir(slug).exists():
            slug = "ms-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + _secrets.token_hex(2)
        (_ms_dir(slug) / "pages").mkdir(parents=True)
        same_as = body.get("same_as")
        if same_as is not None and not (isinstance(same_as, str) and SLUG_RE.match(same_as)
                                        and (_ms_dir(same_as) / "manuscript.json").exists()):
            raise HTTPException(status_code=422, detail="same_as: no such manuscript")
        _write_json(_ms_dir(slug) / "manuscript.json",
                    {"name": name, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "created_by": actor(request), "source": str(body.get("source", "")).strip()[:500] or None,
                     **({"same_as": same_as} if same_as else {})})
        log(request, "create_manuscript", slug=slug)
        volume.commit()
        return {"slug": slug, "name": name}

    # The pages' summaries for the lists, ready to read (maatik_engine/page_index.py).
    page_index = PageIndex(DATA / "cache" / "page-index.json")
    # What a shared model would learn from each page (maatik_engine/train_lines.py).
    train_lines = TrainLines(DATA / "cache" / "train-lines.json", page_index)

    def save_page_index(slugs: set[str] | None = None) -> None:
        if page_index.save(slugs) | train_lines.save():
            volume.commit()

    def lines_to_learn(mss: dict[str, dict], slugs: list[str], seconds: float | None = None) -> dict[str, int]:
        """Lines per manuscript, as shared.collect(skip_test_pages=True) finds them. With `seconds`,
        what is not counted by then is counted at the next call (a little more until then)."""
        deadline = time.monotonic() + seconds if seconds is not None else None
        out = {s: train_lines.count(s, _page_dir(s), set((mss[s].get("split") or {}).get("test", [])), deadline)
               for s in slugs}
        save_page_index()
        return {s: n for s, n in out.items() if n}

    def last_change(d: Path) -> str | None:
        """When the manuscript or one of its pages last changed (ISO, UTC), for sorting the home
        page. The pages' times come from the page index, which already holds each page file's time
        (page_index.pages ran just before), so no page is read or looked at again here."""
        times = [e["sig"][1] for k, e in (page_index.entries or {}).items() if k.startswith(d.name + "/")]
        try:
            times.append(int((d / "manuscript.json").stat().st_mtime))
        except OSError:
            pass
        return datetime.fromtimestamp(max(times), timezone.utc).isoformat(timespec="seconds") if times else None

    @web.get("/v1/manuscripts")
    def list_manuscripts(progress: bool = False):
        """Every manuscript. With `progress`, also what its card on the home page shows
        ("progress": first page, lines, approved, …), so the home page asks once. Right after a
        change of the rules many pages are summed up again: it stops after PROGRESS_SECONDS with
        "progress": null for the rest, and goes on from there the next time."""
        from maatik_engine import shared
        from maatik_engine.page_index import progress as card

        fresh()
        root = DATA / "manuscripts"
        deadline = time.monotonic() + PROGRESS_SECONDS
        out = []
        for d in sorted(root.iterdir()) if root.exists() else []:
            if d.is_dir() and SLUG_RE.match(d.name):
                m = _read_json(d / "manuscript.json", {})
                # What a new reading uses when the manuscript has no calibrated model of its own:
                # "script-<type>:vN", "general:vN", or "base:<model>" (see recognize, model "active").
                reads_with = shared.fallback(SHARED, m, Path("/nonexistent"), f"base:{DEFAULT_MODEL}")[1]
                row = {"slug": d.name, "name": m.get("name"), "active_model": m.get("active_model"),
                       "reads_with": reads_with, "created_at": m.get("created_at"),
                       "script_type": m.get("script_type"), "training_permission": m.get("training_permission", "none"),
                       "pages": len(list((d / "pages").glob("[0-9][0-9][0-9][0-9].jpg"))),
                       "numbering": len(m.get("renumbered", []))}
                if progress:
                    pages = page_index.pages(d.name, d / "pages", deadline)
                    row["progress"] = card(pages) if pages is not None else None
                    row["updated_at"] = last_change(d)
                out.append(row)
        if progress:
            save_page_index({r["slug"] for r in out})
        return out

    @web.delete("/v1/manuscripts/{slug}/pages/{page}")
    def delete_page(slug: str, page: int, request: Request):
        """Move a page aside (any signed-in user). Nothing is erased; it can be restored."""
        from maatik_engine import pagestore

        check(slug, page)
        fresh(0)
        who = require_user(request, load_users())
        try:
            entry = pagestore.delete_page(_ms_dir(slug), page, by=who)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="אין עמוד כזה")
        log(request, "page_delete", slug=slug, page=page)
        _approved_refresh(slug, page)
        _learning_refresh(slug)
        volume.commit()
        return entry

    @web.post("/v1/manuscripts/{slug}/pages/{page}/restore")
    def restore_page(slug: str, page: int, request: Request):
        from maatik_engine import pagestore

        check(slug, page)
        fresh(0)
        who = require_user(request, load_users())
        try:
            entry = pagestore.restore_page(_ms_dir(slug), page, by=who)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="העמוד הזה לא נמצא בין העמודים שנמחקו")
        except FileExistsError:
            raise HTTPException(status_code=409, detail="כבר יש עמוד במספר הזה, ולכן לא שוחזר")
        log(request, "page_restore", slug=slug, page=page)
        _approved_refresh(slug, page)
        _learning_refresh(slug)
        volume.commit()
        return entry

    @web.post("/v1/manuscripts/{slug}/pages/{page}/lines/{line_id}/box")
    async def set_line_box(slug: str, page: int, line_id: str, request: Request):
        """New box for a line (dragged in the editor), then the engine reads that line again.
        Body: {"revision": n, "box": [x0, y0, x1, y1]} or {"revision": n, "quad": [[x, y] x4]} (corners
        top right, top left, bottom left, bottom right) in image pixels. Returns a job id; the
        job's result is {"status": "ok", "revision", "line"} or {"status": "conflict", "revision"}."""
        check(slug, page)
        if not re.fullmatch(r"l_[0-9a-f]{12}", line_id):
            raise HTTPException(status_code=400, detail="bad line id")
        body = await request.json()
        box = body.get("box")
        quad = body.get("quad")
        polygon = body.get("polygon")
        baseline = body.get("baseline")
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        if baseline is not None:
            if not (isinstance(baseline, list) and 2 <= len(baseline) <= 200
                    and all(isinstance(p, list) and len(p) == 2 and all(num(v) for v in p) for p in baseline)):
                raise HTTPException(status_code=422, detail="baseline must be 2 to 200 [x, y] points")
            box = {"baseline": [[float(v) for v in p] for p in baseline]}
        elif polygon is not None:
            if not (isinstance(polygon, list) and 3 <= len(polygon) <= 2000
                    and all(isinstance(p, list) and len(p) == 2 and all(num(v) for v in p) for p in polygon)):
                raise HTTPException(status_code=422, detail="polygon must be 3 to 2000 [x, y] points")
            box = {"polygon": [[float(v) for v in p] for p in polygon]}
        elif quad is not None:
            if not (isinstance(quad, list) and len(quad) == 4
                    and all(isinstance(p, list) and len(p) == 2 and all(num(v) for v in p) for p in quad)):
                raise HTTPException(status_code=422, detail="quad must be four [x, y] corners")
            box = [[float(v) for v in p] for p in quad]
        elif not (isinstance(box, list) and len(box) == 4 and all(num(v) for v in box)):
            raise HTTPException(status_code=422, detail="box must be [x0, y0, x1, y1]")
        if not isinstance(body.get("revision"), int):
            raise HTTPException(status_code=422, detail="revision missing")
        # A job, as for recognition: the request returns at once (this container serves one
        # request at a time), and the editor asks /v1/jobs/{id} until the line is read.
        call = reread_line.spawn(slug, page, line_id, box, body["revision"], actor(request))
        log(request, "reread_line", slug=slug, page=page)
        return {"job_id": call.object_id}

    @web.post("/v1/manuscripts/{slug}/pages/{page}/lines/cut-and-read")
    async def cut_and_read_lines(slug: str, page: int, request: Request):
        """Lines made in the editor (added by hand, or pieces of a split line), already saved:
        cut each around its baseline as the line finder cuts, then read them. Body:
        {"revision": n, "lines": [{"id": "l_…", "baseline": [[x, y], …]}, …]}. Returns a job id;
        the job's result is {"status": "ok", "revision", "lines", "uncut"} or
        {"status": "conflict", "revision"}."""
        check(slug, page)
        body = await request.json()
        items = body.get("lines")
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        if not (isinstance(items, list) and 1 <= len(items) <= 300):
            raise HTTPException(status_code=422, detail="lines must be 1 to 300 lines")
        clean, seen = [], set()
        for it in items:
            bl = it.get("baseline") if isinstance(it, dict) else None
            lid = it.get("id") if isinstance(it, dict) else None
            if not (isinstance(lid, str) and re.fullmatch(r"l_[0-9a-f]{12}", lid)) or lid in seen:
                raise HTTPException(status_code=400, detail="bad line id")
            if not (isinstance(bl, list) and 2 <= len(bl) <= 200
                    and all(isinstance(p, list) and len(p) == 2 and all(num(v) for v in p) for p in bl)):
                raise HTTPException(status_code=422, detail="baseline must be 2 to 200 [x, y] points")
            seen.add(lid)
            clean.append({"id": lid, "baseline": [[float(v) for v in p] for p in bl]})
        if not isinstance(body.get("revision"), int):
            raise HTTPException(status_code=422, detail="revision missing")
        call = reread_cut_lines.spawn(slug, page, clean, body["revision"], actor(request))
        log(request, "cut_and_read_lines", slug=slug, page=page, lines=len(clean))
        return {"job_id": call.object_id}

    @web.post("/v1/manuscripts/{slug}/pages/delete")
    async def delete_pages(slug: str, request: Request):
        """Move several pages aside at once (any signed-in user). Body: {"pages": [n, ...]}."""
        from maatik_engine import pagestore

        check_slug(slug)
        body = await request.json()
        pages = body.get("pages")
        if not (isinstance(pages, list) and 0 < len(pages) <= 500 and all(isinstance(n, int) and 1 <= n <= 9999 for n in pages)):
            raise HTTPException(status_code=422, detail="pages must be a list of page numbers")
        fresh(0)
        who = require_user(request, load_users())
        done, missing = [], []
        for n in sorted(set(pages)):
            try:
                done.append(pagestore.delete_page(_ms_dir(slug), n, by=who))
            except FileNotFoundError:
                missing.append(n)
        for e in done:
            log(request, "page_delete", slug=slug, page=e["page"])
            _approved_refresh(slug, e["page"])
        volume.commit()
        return {"deleted": [e["page"] for e in done], "missing": missing}

    @web.post("/v1/manuscripts/{slug}/delete")
    async def delete_manuscript(slug: str, request: Request):
        """Erase a whole manuscript from the Volume, to free its space (any signed-in user; cannot be
        undone). Body: {"confirm": "<the manuscript's name>"}. Its cost log is kept under
        /data/deleted (see pagestore.delete_manuscript)."""
        from maatik_engine import pagestore

        check_slug(slug)
        body = await request.json()
        confirm = body.get("confirm")
        if not isinstance(confirm, str):
            raise HTTPException(status_code=422, detail="צריך להקליד את שם כתב היד")
        fresh(0)
        who = require_user(request, load_users())
        try:
            rec = pagestore.delete_manuscript(DATA / "manuscripts", slug, DATA / "deleted", confirm=confirm, by=who)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="אין כתב יד כזה")
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        except PermissionError as e:
            raise HTTPException(status_code=409, detail=str(e))
        log(request, "manuscript_delete", slug=slug, pages=rec["pages"], bytes=rec["bytes"])
        _approved_refresh(slug)
        volume.commit()
        return {"deleted": slug, "pages": rec["pages"], "mb": round(rec["bytes"] / 1e6, 1)}

    @web.get("/v1/manuscripts/{slug}/pages")
    def list_pages(slug: str):
        check(slug, 1)
        fresh()
        m = _read_json(_ms_dir(slug) / "manuscript.json", {})
        labels = m.get("page_labels", {})
        test = set((m.get("split") or {}).get("test", []))
        out = [{"page": n, "label": labels.get(str(n)), "test": n in test,
                **{k: v for k, v in p.items() if k != "approved_text"}}
               for n, p in page_index.pages(slug, _page_dir(slug)).items()]
        save_page_index()
        return out

    @web.get("/v1/manuscripts/{slug}/pages/{page}")
    def get_page(slug: str, page: int):
        check(slug, page)
        fresh()
        pg = _read_json(_page_dir(slug) / f"{page:04d}.json")
        if pg is None:
            raise HTTPException(status_code=404, detail="page not recognised yet")
        # The doubt marks, for the lines that still hold what the engine read when they were made.
        d = _read_json(_page_dir(slug) / f"{page:04d}.doubt.json")
        if d:
            by_id = {l["id"]: l for l in pg["lines"]}
            pg["doubt"] = {lid: v["marks"] for lid, v in d["lines"].items()
                           if lid in by_id and by_id[lid].get("engine_text", "") == v["engine_text"]}
        # The page's words that are in the dictionary (added by hand, or in an approved line of
        # any page): the editor does not mark them.
        from maatik_engine import doubt as _doubt

        pg["known_words"] = _doubt.known_forms(pg, _dictionary_words(slug))
        # Erased words and holes: back in place if the text changed elsewhere (review, assistant).
        from maatik_engine import textmarks

        for l in pg["lines"]:
            if "marks" in l:
                ms = textmarks.clean(l["text"], l["marks"])
                if ms:
                    l["marks"] = ms
                else:
                    l.pop("marks")
        return pg

    @web.put("/v1/manuscripts/{slug}/pages/{page}")
    async def put_page(slug: str, page: int, request: Request):
        """Save a page. The body's revision must equal the stored one (no lost updates)."""
        check(slug, page)
        body = await request.json()
        body_in = body
        path = _page_dir(slug) / f"{page:04d}.json"
        fresh(0)
        current = _read_json(path)
        if current is None:
            raise HTTPException(status_code=404, detail="page not recognised yet")
        if body.get("revision") != current["revision"]:
            raise HTTPException(status_code=409, detail={"message": "page changed since you loaded it",
                                                         "revision": current["revision"]})
        if body.get("schema_version") != 1 or not isinstance(body.get("lines"), list):
            raise HTTPException(status_code=422, detail="not a schema 1 page")
        from maatik_engine import pagejson as pj
        from maatik_engine import textmarks

        old = {l["id"]: l for l in current["lines"]}
        # Lines deleted in the editor are kept aside, so an undo restores them exactly
        # (with what the engine read), instead of coming back as new manual lines.
        removed = {l["id"]: l for l in current.get("removed_lines", [])}
        known = {**removed, **old}
        W, H = current["image"]["width"], current["image"]["height"]
        lines, seen = [], set()
        for l in body["lines"]:
            if not isinstance(l, dict):
                raise HTTPException(status_code=422, detail="bad line")
            # The column the person set on the line (R / L / full), or none (15.12.2026).
            column = l.get("column") if l.get("column") in ("R", "L", "full") else None
            # Erased words and holes the proofreader marked in the text (16.12.2026, textmarks.py).
            text_marks = l.get("marks")
            # The line a word between the lines belongs to, as the person set it (or none).
            of = l.get("of") if isinstance(l.get("of"), str) else None
            of_sent = "of" in l
            if l.get("id") in known:
                # Geometry and origin of a known line come from the stored page, not the client.
                o = known[l["id"]]
                # Moved inside the image: pages read before the line finder's points were
                # clamped can have a line a few pixels below the scan's edge.
                o["baseline"], o["boundary"] = pj.clamp_points(o["baseline"], W, H), pj.clamp_points(o["boundary"], W, H)
                l = dict(l, source=o["source"], baseline=o["baseline"], boundary=o["boundary"])
            problem = pj.check_line(l, W, H)
            if problem or l["id"] in seen:
                raise HTTPException(status_code=422, detail=f"{problem or 'duplicate id'} on line {l.get('id')}")
            seen.add(l["id"])
            if l["id"] in known:
                # What the engine read (text, words, confidences, model) is never changed by a save.
                o = known[l["id"]]
                l = dict(l, text=pj._nfc(l["text"]), engine_text=o["engine_text"], words=o["words"],
                         llm=o["llm"], source=o["source"], model_version=o["model_version"])
                l = {k: l.get(k, o.get(k)) for k in o}
            elif l.get("derived_from"):
                # Merged or split in the editor: the engine's reading comes from the originals.
                missing = [i for i in l["derived_from"] if i not in known]
                if missing:
                    raise HTTPException(status_code=422, detail=f"unknown line {missing[0]} in derived_from")
                l = pj.derived_line(l, [known[i] for i in l["derived_from"]])
            else:
                l = pj.manual_line(l)
            if column:
                l["column"] = column
            else:
                l.pop("column", None)
            text_marks = textmarks.clean(l["text"], text_marks)
            if text_marks:
                l["marks"] = text_marks
            else:
                l.pop("marks", None)
            if of_sent:
                l["of"] = of
            lines.append(l)
        # "of" names a line on this page, never the line itself.
        ids = {l["id"] for l in lines}
        for l in lines:
            if l.get("of") is not None and (l["of"] not in ids or l["of"] == l["id"]):
                l["of"] = None
        lines.sort(key=lambda l: l["order"])
        for i, l in enumerate(lines):
            l["order"] = i
        changes = act.save_diff(current["lines"], lines)
        if any(changes.values()):
            log(request, "save", slug=slug, page=page, changes=changes)
        body = {"schema_version": 1, "revision": current["revision"] + 1, "image": current["image"], "lines": lines,
                "removed_lines": [l for i, l in known.items() if i not in seen][-500:]}
        # "The lines on this page are right": the person checked the line finding (for training
        # the line model later). Kept until the person takes it back.
        request_layout = body_in.get("layout_checked")
        checked = current.get("layout_checked")
        if request_layout is True and not checked:
            checked = {"by": actor(request), "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        elif request_layout is False:
            checked = None
        if checked:
            body["layout_checked"] = checked
        _write_json(path, body)
        # The words of the page's approved lines go into the dictionary (approved_words.py); a
        # failure there never fails the save, the next save or a rebuild makes it up.
        known_words = None
        try:
            _approved_refresh(slug, page)
            from maatik_engine import doubt as _doubt

            known_words = _doubt.known_forms(body, _dictionary_words(slug))
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"approved_words_failed": type(e).__name__, "slug": slug, "page": page}))
        # Test site (the owner, 20.12.2026): every approval updates what the AI check learns.
        _learning_refresh(slug)
        volume.commit()
        return {"revision": body["revision"], **({"known_words": known_words} if known_words is not None else {})}

    @web.get("/v1/manuscripts/{slug}/pages/{page}/image")
    def get_image(slug: str, page: int, filter: str = "original", size: str = "full"):
        """The scan. With `filter`, a filtered copy made on the fly for reading in the editor:
        nothing is written, and recognition and training always use the scan itself.
        With size=read, a lighter copy for the screen (maatik_engine/scancopy.py), made once."""
        from maatik_engine import filters as flt

        if filter != "original" and filter not in flt.FILTERS:
            raise HTTPException(status_code=400, detail="unknown filter")
        check(slug, page)
        path = _page_dir(slug) / f"{page:04d}.jpg"
        # Scans never change, so reload the volume only for a scan this container has not seen.
        # (Reloading on every request, with several requests in flight, made files look missing.)
        if not path.exists():
            fresh()
        if not path.exists():
            raise HTTPException(status_code=404, detail="no such page")
        if filter == "original" and size == "read":
            from maatik_engine import scancopy

            made = scancopy.read_copy_path(path).exists()
            try:
                body = scancopy.make_read_copy(path).read_bytes()
            except Exception as e:  # noqa: BLE001 - the scan itself is always an answer
                print(f"read copy failed: {type(e).__name__}")
            else:
                if not made:
                    volume.commit()
                return Response(body, media_type="image/webp")
        if filter == "original":
            return Response(path.read_bytes(), media_type="image/jpeg")
        import cv2
        import numpy as np

        bgr = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        out = flt.apply(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), filter)
        ok, buf = cv2.imencode(".jpg", cv2.cvtColor(out, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])
        return Response(buf.tobytes(), media_type="image/jpeg")

    @web.get("/v1/manuscripts/{slug}/pages/{page}/thumb")
    def get_thumb(slug: str, page: int):
        """A small copy of the scan for page lists (made once, kept next to the scan)."""
        from PIL import Image

        check(slug, page)
        src = _page_dir(slug) / f"{page:04d}.jpg"
        thumb = _page_dir(slug) / f"{page:04d}.thumb.jpg"
        if thumb.exists():
            return Response(thumb.read_bytes(), media_type="image/jpeg")
        if not src.exists():
            fresh()
        if not src.exists():
            raise HTTPException(status_code=404, detail="no such page")
        if not thumb.exists():
            with Image.open(src) as im:
                im.thumbnail((360, 540))
                im.convert("RGB").save(thumb, "JPEG", quality=80)
            volume.commit()
        return Response(thumb.read_bytes(), media_type="image/jpeg")

    def all_manuscripts() -> dict:
        root = DATA / "manuscripts"
        return {d.name: (_read_json(d / "manuscript.json", {}) or {}) for d in sorted(root.iterdir())
                if root.exists() and d.is_dir() and SLUG_RE.match(d.name)} if root.exists() else {}

    @web.get("/v1/experiments/proofread")
    def proofread_experiment(slug: str = "", set: str = "base"):
        """What the AI proofreading experiments did, line by line (the test site's "ניסוי הגהה"
        page). Reads the experiments' own files only; nothing is run or paid for."""
        from maatik_engine import experiment_view as ev

        fresh()
        compare_root = DATA / "experiments" / "proofread-compare"
        all_slugs = ev.slugs(compare_root, SILVER_ROOT)
        if slug and not SLUG_RE.match(slug):
            raise HTTPException(status_code=400, detail="bad slug")
        if set not in ev.SETS:
            raise HTTPException(status_code=400, detail="unknown set")
        slug = slug or (all_slugs[-1] if all_slugs else "")
        if not slug:
            return {"slugs": [], "sets": ev.SETS, "lines": []}
        out = ev.view(slug, set, compare_root, SILVER_ROOT)
        manuscript = _read_json(_ms_dir(slug) / "manuscript.json", {}) or {}
        return {**out, "slugs": all_slugs, "sets": ev.SETS, "name": manuscript.get("name") or manuscript.get("title")}

    @web.get("/v1/shared-models")
    def shared_models():
        """The general model and the script-type models: versions, scores, who may train them,
        a running training if any, and a cost estimate for training on everything permitted."""
        from maatik_engine import shared

        fresh()
        mss = all_manuscripts()
        out = shared.summary(SHARED, mss)
        lines = lines_to_learn(mss, sorted({s for layer in out["layers"] for s in layer["eligible"]}), seconds=3)
        for layer in out["layers"]:
            layer["estimate_all"] = shared.estimate(sum(lines[s] for s in layer["eligible"] if s in lines), 6)
            t = _read_json(SHARED / layer["layer"] / "training.json")
            layer["job"] = dict(t, **job_state(t["job_id"])) if t else None
            if layer["job"] and layer["job"].get("status") == "done":
                layer["job"].pop("result", None)
        out["manuscripts"] = [{"slug": s, "name": m.get("name"), "script_type": m.get("script_type"),
                               "training_permission": m.get("training_permission", "none")} for s, m in mss.items()
                              if not s.startswith("synthetic-")]
        # The line finder (segtrain.py): which version recognition uses, and each version's
        # measurement on the pages set aside (lines right, merged, cut, missing; signatures found).
        from maatik_engine import segtrain
        reg = segtrain.registry(SHARED).get(segtrain.SEG_LAYER) or {}
        lf = []
        for d in sorted((SHARED / segtrain.SEG_LAYER).glob("v*"), key=lambda p: int(p.name[1:]) if p.name[1:].isdigit() else 0):
            m = _read_json(d / "metrics.json")
            if not m:
                continue
            pick = lambda r: r and {"all": r.get("all"), "signatures": r.get("signatures")}  # noqa: E731
            lf.append({"version": m.get("version", d.name), "created_at": m.get("created_at"), "started_by": m.get("started_by"),
                       "train_pages": m.get("train_pages"), "test_pages": m.get("test_pages"), "seconds": m.get("seconds"),
                       "before": pick(m.get("before")), "after": pick(m.get("after")), "promoted": m.get("promoted")})
        out["line_finder"] = {"active": reg.get("active"), "since": reg.get("since"), "reason": reg.get("reason"), "versions": lf}
        return out

    @web.post("/v1/shared-models/{layer}/train")
    def train_shared(layer: str, request: Request, holdout: str, epochs: int = 6, approved_usd: float = 0.0):
        """Start a new version of a shared model. Admin only. A run expected to cost more than
        $2 needs approved_usd at least as high as the estimate (CLAUDE.md rule 2)."""
        from maatik_engine import shared

        if layer != "general" and layer[7:] not in shared.SCRIPT_TYPES:
            raise HTTPException(status_code=404, detail="no such model")
        fresh(0)
        if load_users().get(actor(request) or "", {}).get("role") != "admin":
            raise HTTPException(status_code=403, detail="רק מנהל יכול לאמן מודל משותף")
        if not (1 <= epochs <= 30):
            raise HTTPException(status_code=400, detail="epochs 1..30")
        hold = [h for h in holdout.split(",") if h]
        mss = all_manuscripts()
        el = shared.eligible(mss, layer)
        problem = shared.check_plan(el, hold)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        lines = sum(lines_to_learn(mss, [s for s in el if s not in hold]).values())
        est = shared.estimate(lines, epochs)
        if est["usd"] > 2 and approved_usd < est["usd"]:
            raise HTTPException(status_code=409, detail={"message": f"ההרצה צפויה לעלות כ-{est['usd']}$. צריך לאשר את העלות.",
                                                         "estimate": est})
        tpath = SHARED / layer / "training.json"
        t = _read_json(tpath)
        if t and job_state(t["job_id"])["status"] == "running":
            raise HTTPException(status_code=409, detail={"message": "כבר רץ אימון למודל הזה", "job_id": t["job_id"]})
        call = train_shared_model.spawn(layer, hold, epochs, actor(request))
        tpath.parent.mkdir(parents=True, exist_ok=True)
        _write_json(tpath, {"job_id": call.object_id, "holdout": hold, "epochs": epochs, "estimate": est,
                            "started_by": actor(request), "started_at": datetime.now(timezone.utc).isoformat()})
        volume.commit()
        return {"job_id": call.object_id, "estimate": est}

    @web.post("/v1/manuscripts/{slug}/experiments/filters")
    def start_filter_experiment(slug: str):
        """Measure each page filter on the test pages (nothing in the manuscript changes)."""
        check_slug(slug)
        return {"job_id": filter_experiment.spawn(slug).object_id}

    @web.post("/v1/manuscripts/{slug}/calibrate")
    def start_calibrate(slug: str, request: Request, epochs: int = 6):
        check(slug, 1)
        if not (1 <= epochs <= 60):
            raise HTTPException(status_code=400, detail="epochs 1..60")
        fresh()
        tpath = _ms_dir(slug) / "training.json"
        t = _read_json(tpath)
        if t and job_state(t["job_id"])["status"] == "running":
            raise HTTPException(status_code=409, detail={"message": "a training run is already going",
                                                         "job_id": t["job_id"]})
        who = actor(request)
        call = calibrate_manuscript.spawn(slug, epochs, 3, who)
        _write_json(tpath, {"job_id": call.object_id, "epochs": epochs, "started_by": who,
                            "started_at": datetime.now(timezone.utc).isoformat()})
        log(request, "train_start", slug=slug, job_id=call.object_id)
        volume.commit()
        return {"job_id": call.object_id}

    CALIBRATE_ALL_MIN_LINES = 30   # a manuscript's own model needs at least this many approved lines
    CALIBRATE_ALL_MIN_NEW = 20     # ... and this many new ones since its last training

    @web.post("/v1/calibrate-all")
    async def calibrate_all(request: Request):
        """"Improve all the models": for every manuscript with enough approved lines that are new
        since its last training, start its own "improve the model". With dry_run (the default)
        only says which ones and what it would cost. Admin only (it spends credit); over $2 in
        all it needs confirm_over_2 (CLAUDE.md rule 2)."""
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001 - an empty body is a dry run
            body = {}
        # Not in the event loop: it reads files and asks Modal, and every other request would wait.
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(_calibrate_all, body, request)

    def _calibrate_all(body: dict, request: Request) -> dict:
        from maatik_engine import shared

        dry = body.get("dry_run", True) is not False
        if load_users().get(actor(request) or "", {}).get("role") != "admin":
            raise HTTPException(status_code=403, detail="רק מנהל יכול להפעיל אימון לכל כתבי היד")
        fresh(0)
        rows = []
        for d in sorted((DATA / "manuscripts").iterdir()):
            mf = d / "manuscript.json"
            if not mf.exists() or not SLUG_RE.match(d.name) or d.name.startswith("synthetic"):
                continue
            m = _read_json(mf, {})
            versions = [v for v in (_read_json(x / "metrics.json") for x in (d / "models").glob("v*")) if v]
            last = max(versions, key=lambda v: int(v["version"][1:]), default=None)
            approved = approved_to_train(d.name, m)
            last_lines = last["train_lines"] if last else 0
            t = _read_json(d / "training.json")
            running = still_running(t)
            new = approved - last_lines
            why = ("running" if running else "few_lines" if approved < CALIBRATE_ALL_MIN_LINES
                   else "few_new" if new < CALIBRATE_ALL_MIN_NEW else None)
            est = shared.estimate(approved, 6)
            rows.append({"slug": d.name, "name": m.get("name"), "approved_train_lines": approved,
                         "last_trained_lines": last_lines, "last_version": last["version"] if last else None,
                         "new_lines": new, "will_train": why is None, "why_not": why,
                         "estimated_usd": est["usd"], "estimated_seconds": est["seconds"]})
        save_page_index()
        chosen = [r for r in rows if r["will_train"]]
        total = round(sum(r["estimated_usd"] for r in chosen), 2)
        out = {"manuscripts": rows, "chosen": len(chosen), "estimated_usd": total,
               "estimated_minutes": round(max((r["estimated_seconds"] for r in chosen), default=0) / 60),
               "started": []}
        if dry or not chosen:
            return out
        if total > 2 and body.get("confirm_over_2") is not True:
            raise HTTPException(status_code=409, detail=f"העלות המשוערת {total}$ גבוהה מ-2$. צריך אישור מפורש.")
        who = actor(request)
        for r in chosen:
            call = calibrate_manuscript.spawn(r["slug"], 6, 3, who)
            _write_json(_ms_dir(r["slug"]) / "training.json",
                        {"job_id": call.object_id, "epochs": 6, "started_by": who,
                         "started_at": datetime.now(timezone.utc).isoformat(), "from": "calibrate-all"})
            log(request, "train_start", slug=r["slug"], job_id=call.object_id)
            out["started"].append(r["slug"])
        volume.commit()
        return out

    @web.get("/v1/manuscripts/{slug}/models")
    def list_models(slug: str):
        check(slug, 1)
        fresh()
        d = _ms_dir(slug)
        m = _read_json(d / "manuscript.json", {})
        versions = []
        for v in sorted((d / "models").glob("v*"), key=lambda p: int(p.name[1:]) if p.name[1:].isdigit() else 0):
            met = _read_json(v / "metrics.json")
            if met:
                met.get("training", {}).pop("log_tail", None)
                versions.append(met)
        return {"active_model": m.get("active_model"), "split": m.get("split"), "versions": versions}

    @web.get("/v1/storage")
    def storage():
        """Read-only: bytes on the volume per top-level area and per manuscript, and leftovers."""
        fresh()

        def size(p: Path) -> int:
            return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

        areas = {d.name: size(d) for d in DATA.iterdir() if d.is_dir()} if DATA.exists() else {}
        manuscripts = {}
        for d in sorted((DATA / "manuscripts").iterdir()) if (DATA / "manuscripts").exists() else []:
            if d.is_dir():
                manuscripts[d.name] = {"total": size(d), "models": size(d / "models"),
                                       "model_versions": len(list((d / "models").glob("v*")))}
        ckpts = [{"path": str(f.relative_to(DATA)), "bytes": f.stat().st_size}
                 for f in DATA.rglob("*.ckpt")] if DATA.exists() else []
        return {"total": sum(areas.values()), "areas": areas, "manuscripts": manuscripts,
                "leftover_checkpoints": ckpts}

    @web.get("/v1/backup/parts")
    def backup_parts(request: Request):
        """The backup's parts (maatik_engine.backup), each with a stamp that changes with its files.
        Engine token only: the website's allow-list does not include it, and a site user is refused."""
        from maatik_engine import backup

        if actor(request):
            raise HTTPException(status_code=403, detail="not for site users")
        fresh()
        return {"parts": backup.parts(DATA)}

    @web.get("/v1/backup/part/{name}")
    def backup_part(name: str, request: Request):
        """One part of the backup as a tar (written to the container's disk, then sent)."""
        import tempfile

        from fastapi.responses import FileResponse
        from starlette.background import BackgroundTask

        from maatik_engine import backup

        if actor(request):
            raise HTTPException(status_code=403, detail="not for site users")
        if not re.fullmatch(r"system|[a-z0-9][a-z0-9-]{0,63}", name):
            raise HTTPException(status_code=400, detail="bad part")
        fresh()
        tmp = Path(tempfile.mkdtemp()) / f"{name}.tar.gz"
        try:
            backup.write_tar(DATA, name, tmp)
        except ValueError:
            raise HTTPException(status_code=404, detail="no such part")
        return FileResponse(tmp, media_type="application/gzip", filename=f"{name}.tar.gz",
                            background=BackgroundTask(lambda: shutil.rmtree(tmp.parent, ignore_errors=True)))

    @web.post("/v1/storage/delete-leftover-checkpoints")
    def delete_leftover_checkpoints():
        """Delete only *.ckpt files (intermediate training state left by an interrupted
        run). Scans, page JSON, ALTO and exported model weights are never touched."""
        fresh()
        deleted = []
        for f in list(DATA.rglob("*.ckpt")) if DATA.exists() else []:
            if f.is_file() and f.suffix == ".ckpt":
                deleted.append({"path": str(f.relative_to(DATA)), "bytes": f.stat().st_size})
                f.unlink()
        volume.commit()
        return {"deleted": deleted, "bytes_freed": sum(d["bytes"] for d in deleted)}

    @web.post("/v1/e2e/synthetic")
    def start_e2e(pages: int = 8, n_test: int = 2, epochs: int = 10):
        if not (4 <= pages <= 20) or not (1 <= n_test < pages) or not (1 <= epochs <= 30):
            raise HTTPException(status_code=400, detail="bad parameters")
        call = e2e_synthetic.spawn(pages, n_test, epochs)
        return {"job_id": call.object_id}

    @web.post("/v1/feasibility/c")
    def start_feasibility_c(model: str = DEFAULT_MODEL, lines: int = 60, epochs: int = 2):
        if model not in BASE_MODELS or not (10 <= lines <= 500) or not (1 <= epochs <= 5):
            raise HTTPException(status_code=400, detail="bad parameters")
        call = feasibility_c.spawn(model, lines, epochs)
        return {"job_id": call.object_id}

    @web.post("/v1/manuscripts/{slug}/pages/{page}/assistant")
    async def ask_assistant(slug: str, page: int, request: Request):
        """The owner asks the assistant about this page (any signed-in user). Body: {"question": "..."}.
        A job: its result is {answer, actions, usd, month_usd, cap_usd} or {error}."""
        from maatik_engine import assistant as asst

        check(slug, page)
        fresh()
        name = require_user(request, load_users())
        body = await request.json()
        q = str(body.get("question") or "").strip()
        if not q or len(q) > asst.MAX_QUESTION:
            raise HTTPException(status_code=422, detail="השאלה ריקה או ארוכה מדי (עד 1,000 תווים).")
        if not (_page_dir(slug) / f"{page:04d}.json").exists():
            raise HTTPException(status_code=404, detail="העמוד עוד לא זוהה.")
        spent = asst.month_spent(ASSISTANT_USAGE, kept=kept_small)
        if spent >= asst.CAP_USD:
            raise HTTPException(status_code=409, detail=f"העוזר הגיע לתקרה החודשית ({asst.CAP_USD:.0f}$).")
        conv = body.get("conversation") or None
        if conv is not None and not (isinstance(conv, str) and asst.CONV_ID.fullmatch(conv)):
            raise HTTPException(status_code=422, detail="bad conversation")
        call = assistant_ask.spawn(slug, page, q, name, conv)
        log(request, "assistant", slug=slug, page=page)
        return {"job_id": call.object_id}

    @web.get("/v1/manuscripts/{slug}/assistant/conversations")
    def assistant_conversations(slug: str, request: Request):
        """The owner's conversations with the assistant on this manuscript, newest first."""
        from maatik_engine import assistant as asst

        check_slug(slug)
        fresh()
        require_user(request, load_users())
        return {"conversations": asst.list_conversations(_ms_dir(slug) / "assistant")}

    @web.get("/v1/manuscripts/{slug}/assistant/conversations/{conv_id}")
    def assistant_conversation(slug: str, conv_id: str, request: Request):
        """One conversation, with every question and answer."""
        from maatik_engine import assistant as asst

        check_slug(slug)
        fresh()
        require_user(request, load_users())
        conv = asst.load_conversation(_ms_dir(slug) / "assistant", conv_id)
        if conv is None:
            raise HTTPException(status_code=404, detail="השיחה לא נמצאה.")
        return conv

    @web.get("/v1/manuscripts/{slug}/pages/{page}/writer-guess")
    async def get_writer_guess(slug: str, page: int, ask: bool = False):
        """Who probably wrote this page (our own writer finder, not an AI service): the guess made
        when the page was read, or null. With `ask` (the owner opened "the page's writer"), a new
        guess if there is none or something changed: on another machine, without holding the lock."""
        from starlette.concurrency import run_in_threadpool

        check(slug, page)

        def kept():
            fresh()
            return _kept_writer_guess(slug, page, current=ask)

        async with one_at_a_time:
            known = await run_in_threadpool(kept)
        if known or not ask:
            return known
        return await run_in_threadpool(writer_guess.remote, slug, page)

    @web.post("/v1/writers/rebuild")
    def rebuild_writers(request: Request):
        """Build the writer finder's references again (after writers were set)."""
        return {"job_id": build_writer_index.spawn(actor(request)).object_id}

    @web.post("/v1/manuscripts/{slug}/signatures")
    async def start_signatures(slug: str, request: Request):
        """Copy the printed reading of every empty signature on these pages (body: {"pages": [..]},
        or none for the whole manuscript) from the scan into its line. Any signed-in user; nothing approved."""
        check_slug(slug)
        require_user(request, load_users())
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        pages = body.get("pages") if isinstance(body, dict) else None
        if pages is not None and not (isinstance(pages, list) and all(isinstance(p, int) for p in pages)):
            raise HTTPException(status_code=422, detail="pages: a list of page numbers")
        return {"job_id": fill_signatures.spawn(slug, pages, actor(request)).object_id}

    def _review_scope_pages(slug: str) -> dict:
        """Recognised pages of `slug` grouped by whether they are fully approved or already AI-reviewed."""
        rev_dir = _review_dir(slug)
        all_pages, unapproved, unreviewed = [], [], []
        already_approved = already_reviewed = 0
        for f in sorted(_page_dir(slug).glob("[0-9][0-9][0-9][0-9].json")):
            n = int(f.stem)
            pg = _read_json(f) or {}
            lines = pg.get("lines") or []
            is_approved = bool(lines) and all(l.get("status") == "approved" for l in lines)
            has_review = (rev_dir / f"{n:04d}.json").exists()
            all_pages.append(n)
            if is_approved:
                already_approved += 1
            else:
                unapproved.append(n)
                if not has_review:
                    unreviewed.append(n)
            if has_review:
                already_reviewed += 1
        return {
            "all": all_pages, "unapproved": unapproved, "unreviewed": unreviewed,
            "counts": {
                "total": len(all_pages), "unapproved": len(unapproved), "unreviewed": len(unreviewed),
                "already_approved": already_approved, "already_reviewed": already_reviewed,
            },
        }

    def _review_estimate(slug: str, scope: str = "unreviewed") -> dict:
        """Real cost and time estimate for manuscript-wide AI review, from logged review runs of the
        current review model only (older Claude reviews cost differently). With none logged yet, the
        Neon low rules experiment's measured cost per page (REVIEW_EXPERIMENT_USD_PER_PAGE)."""
        from maatik_engine import assistant as asst
        from maatik_engine import runlog

        if scope not in ("unreviewed", "unapproved", "all"):
            raise HTTPException(status_code=400, detail="טווח בדיקה לא מוכר.")
        groups = _review_scope_pages(slug)
        target = groups[scope]
        rows = [r for r in runlog.read(ASSISTANT_USAGE, kept_small)
                if r.get("kind") == "review" and r.get("model") == REVIEW_MODEL
                and not r.get("error") and float(r.get("usd") or 0) > 0]
        own = [r for r in rows if r.get("slug") == slug]
        sample, basis = (own, "this manuscript") if own else (rows, "all manuscripts") if rows else ([], None)
        if sample:
            usd_per_page = round(sum(float(r["usd"]) for r in sample) / len(sample), 4)
            sec_vals = [float(r["seconds"]) for r in sample if float(r.get("seconds") or 0) > 0]
            sec_per_page = round(sum(sec_vals) / len(sec_vals), 1) if sec_vals else None
        else:
            # no time from the experiment: it ran in bands, not page by page as the site does
            usd_per_page, sec_per_page, basis = REVIEW_EXPERIMENT_USD_PER_PAGE, None, "experiment"
        month_usd = asst.month_spent(ASSISTANT_USAGE, kept=kept_small)
        remaining_usd = round(max(0.0, asst.CAP_USD - month_usd), 4)
        est_usd = round(usd_per_page * len(target), 2) if usd_per_page is not None else None
        est_minutes = round((sec_per_page * len(target)) / REVIEW_BATCH_CHUNK / 60.0, 1) if sec_per_page is not None and target else None
        return {
            "scope": scope, "pages": target, "page_count": len(target),
            "counts": groups["counts"],
            "usd_per_page": usd_per_page, "usd": est_usd,
            "seconds_per_page": sec_per_page, "minutes": est_minutes,
            "based_on_pages": len(sample), "basis": basis,
            "month_usd": month_usd, "cap_usd": asst.CAP_USD, "remaining_usd": remaining_usd,
            "over_cap": bool(est_usd is not None and est_usd > remaining_usd),
            "model": REVIEW_MODEL, "effort": "low",
        }

    def _review_batch_status(slug: str) -> dict | None:
        state = _read_json(_review_dir(slug) / "batch.json")
        if not state:
            return None
        jid = state.get("job_id")
        if state.get("status") == "running" and jid:
            js = job_state(jid)
            if js["status"] == "failed":
                state["status"] = "failed"
                state["error"] = js.get("error") or "הריצה הופסקה."
            elif js["status"] == "done" and isinstance(js.get("result"), dict):
                state = dict(js["result"], job_id=jid)
        return state

    @web.get("/v1/manuscripts/{slug}/review/estimate")
    def review_estimate(slug: str, request: Request, scope: str = "unreviewed"):
        """Cost estimate for AI review on the manuscript (admin only; nothing runs yet)."""
        check_slug(slug)
        fresh()
        if actor(request):
            require_admin(request, load_users())
        return _review_estimate(slug, scope)

    @web.get("/v1/manuscripts/{slug}/review/status")
    def review_batch_status(slug: str, request: Request):
        """Current or last batch AI review status for this manuscript."""
        check_slug(slug)
        fresh(0)
        if actor(request):
            require_admin(request, load_users())
        return {"batch": _review_batch_status(slug)}

    @web.post("/v1/manuscripts/{slug}/review")
    async def start_review_all(slug: str, request: Request):
        """Start AI review on many pages of this manuscript (admin only, after explicit approval).
        Body: {"scope": "unreviewed" | "unapproved" | "all"} (or {"pages": [1, 2, ...]})."""
        from maatik_engine import assistant as asst

        check_slug(slug)
        fresh(0)
        name = require_admin(request, load_users()) if actor(request) else None
        cur = _review_batch_status(slug)
        if cur and cur.get("status") == "running":
            raise HTTPException(status_code=409, detail="בדיקת AI על כתב היד הזה כבר רצה כרגע.")
        if asst.month_spent(ASSISTANT_USAGE, kept=kept_small) >= asst.CAP_USD:
            raise HTTPException(status_code=409, detail=f"הגעת לתקרה החודשית של Claude ({asst.CAP_USD:.0f}$).")
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        body = body if isinstance(body, dict) else {}
        explicit = body.get("pages")
        if explicit is not None:
            if not (isinstance(explicit, list) and all(isinstance(p, int) and 1 <= p <= 9999 for p in explicit)):
                raise HTTPException(status_code=422, detail="רשימת עמודים לא תקינה.")
            avail = {int(f.stem) for f in _page_dir(slug).glob("[0-9][0-9][0-9][0-9].json")}
            target = sorted(set(explicit) & avail)
            scope = "custom"
        else:
            scope = str(body.get("scope") or "unreviewed")
            if scope not in ("unreviewed", "unapproved", "all"):
                raise HTTPException(status_code=400, detail="טווח בדיקה לא מוכר.")
            target = _review_scope_pages(slug)[scope]
        if not target:
            raise HTTPException(status_code=409, detail="אין עמודים לבדיקה בבחירה הזו.")
        call = review_all.spawn(slug, target, name)
        _review_dir(slug).mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write_json(_review_dir(slug) / "batch.json", {
            "status": "running", "job_id": call.object_id, "slug": slug, "by": name,
            "started_at": now, "updated_at": now, "total": len(target), "done": 0,
            "done_pages": [], "failed": [], "suggestions": 0, "usd": 0.0,
            "current_pages": [], "stopped_cap": False, "error": None,
        })
        volume.commit()
        log(request, "ai_review_all", slug=slug, scope=scope, pages=len(target))
        return {"job_id": call.object_id, "pages": target}

    @web.post("/v1/manuscripts/{slug}/pages/{page}/review")
    def start_review(slug: str, page: int, request: Request):
        """AI review of this page (any signed-in user). A job: {review, usd, month_usd, cap_usd} or {error}."""
        from maatik_engine import assistant as asst

        check(slug, page)
        fresh(0)
        name = require_user(request, load_users())
        if not (_page_dir(slug) / f"{page:04d}.json").exists():
            raise HTTPException(status_code=404, detail="העמוד עוד לא זוהה.")
        if asst.month_spent(ASSISTANT_USAGE, kept=kept_small) >= asst.CAP_USD:
            raise HTTPException(status_code=409, detail=f"הגעת לתקרה החודשית של בדיקות ה-AI ({asst.CAP_USD:.0f}$).")
        call = review_page.spawn(slug, page, name)
        log(request, "ai_review", slug=slug, page=page)
        return {"job_id": call.object_id}

    @web.get("/v1/manuscripts/{slug}/pages/{page}/review")
    def get_review(slug: str, page: int):
        """The last AI review of this page, or 404."""
        check(slug, page)
        fresh()
        rv_ = _read_json(_review_dir(slug) / f"{page:04d}.json")
        if rv_ is None:
            raise HTTPException(status_code=404, detail="no review yet")
        return rv_

    @web.post("/v1/manuscripts/{slug}/pages/{page}/review/decide")
    async def decide_review(slug: str, page: int, request: Request):
        """The owner's choices on the last review. Body: {"revision": n, "accept": [ids],
        "reject": [ids]}. Returns {page_json, review, result}."""
        from maatik_engine import review as rv

        check(slug, page)
        fresh(0)
        name = require_user(request, load_users())
        body = await request.json()
        path = _page_dir(slug) / f"{page:04d}.json"
        pg = _read_json(path)
        rev_path = _review_dir(slug) / f"{page:04d}.json"
        review = _read_json(rev_path)
        if pg is None or review is None:
            raise HTTPException(status_code=404, detail="no page or no review")
        if body.get("revision") != pg["revision"]:
            raise HTTPException(status_code=409, detail={"message": "page changed since you loaded it", "revision": pg["revision"]})
        accept = [str(x) for x in body.get("accept") or []]
        reject = [str(x) for x in body.get("reject") or []]
        result = rv.decide(review, pg, accept, reject, name)
        if result["accepted"] or result["undone"]:
            pg["revision"] += 1
            _write_json(path, pg)
        review["revision"] = pg["revision"]
        _write_json(rev_path, review)
        log(request, "ai_review_decide", slug=slug, page=page, accepted=result["accepted"], undone=result["undone"],
            rejected=result["rejected"])
        _learning_refresh(slug)  # a correction turned down goes into the AI's own mistakes
        volume.commit()
        return {"page_json": pg, "review": review, "result": result}

    @web.get("/v1/assistant/usage")
    def assistant_usage(days: int = 30):
        """The assistant's use: this month against the cap, and the period (statistics screen)."""
        from maatik_engine import assistant as asst

        fresh()
        rep = asst.usage_report(ASSISTANT_USAGE, max(1, min(days, 366)), kept=kept_small)
        save_kept()
        for slug, row in rep["by_manuscript"].items():
            row["name"] = (_read_json(_ms_dir(slug) / "manuscript.json", {}) or {}).get("name") if SLUG_RE.match(slug) else None
        return rep

    @web.get("/v1/jobs/{job_id}")
    def job(job_id: str):
        if not re.match(r"^fc-[A-Za-z0-9]+$", job_id):
            raise HTTPException(status_code=400, detail="bad job id")
        return job_state(job_id)

    @web.get("/v1/manuscripts/{slug}/pages/{page}/alto")
    def get_alto(slug: str, page: int, model: str = DEFAULT_MODEL):
        check(slug, page)
        if model != "active" and model not in BASE_MODELS:
            raise HTTPException(status_code=400, detail="unknown model")
        fresh()
        path = _page_dir(slug) / f"{page:04d}.{model}.alto.xml"
        if not path.exists():
            raise HTTPException(status_code=404, detail="no result yet")
        return Response(path.read_bytes(), media_type="application/xml")

    @web.get("/v1/manuscripts/{slug}/runs")
    def runs(slug: str):
        if not SLUG_RE.match(slug):
            raise HTTPException(status_code=400, detail="bad slug")
        fresh()
        from maatik_engine import runlog

        return PlainTextResponse(runlog.as_jsonl(DATA / "manuscripts" / slug / "runs.jsonl"))

    return web
