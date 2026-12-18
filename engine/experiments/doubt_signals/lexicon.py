"""Word-form counts from Sefaria's Hebrew texts (streamed; the texts are not kept)."""
import collections, concurrent.futures as cf, json, re, sys, unicodedata, urllib.request, pickle
urls = json.load(open("/tmp/claude-0/corpus/urls.json"))
TAG = re.compile(r"<[^>]+>")
MARKS = re.compile(r"[֑-ׇ]")      # niqqud and cantillation
WORD = re.compile(r"[א-ת][א-ת\"'״׳]*[א-ת'׳]|[א-ת]")
def norm(w):
    return w.replace("״", '"').replace("׳", "'")
def count(url):
    c = collections.Counter()
    try:
        raw = urllib.request.urlopen(url, timeout=120).read().decode("utf-8", "replace")
    except Exception as e:
        return c, 0
    t = MARKS.sub("", TAG.sub(" ", unicodedata.normalize("NFC", raw)))
    for w in WORD.findall(t):
        c[norm(w)] += 1
    return c, len(raw)
total = collections.Counter(); size = 0; done = 0
with cf.ThreadPoolExecutor(16) as ex:
    for c, n in ex.map(count, urls):
        total.update(c); size += n; done += 1
        if done % 500 == 0:
            print(done, len(urls), len(total), size // 1_000_000, "MB", flush=True)
pickle.dump(total, open("/tmp/claude-0/exp/lexicon.pkl", "wb"))
print("done", done, "forms", len(total), "tokens", sum(total.values()), "MB", size // 1_000_000)
