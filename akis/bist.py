"""BIST fiyatlarını Yahoo Finance'ten (yaklaşık 15 dk gecikmeli) toplar, `veri` dalına yazar.
Sayfa bu dalı okur. Emir göndermez, anahtar istemez."""
import datetime as dt, json, pathlib, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
TR = ZoneInfo("Europe/Istanbul"); K = pathlib.Path(__file__).resolve().parent
LISTE = ["XU100"] + json.loads((K / "liste.json").read_text())
ARALIK = 180


def al(s):
    u = "https://query2.finance.yahoo.com/v8/finance/chart/%s.IS?interval=1m&range=1d" % s
    try:
        r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=15))["chart"]["result"][0]
        q, m = r["indicators"]["quote"][0], r["meta"]
        L = [[t, *(round(x, 4) for x in v)] for t, *v in zip(r.get("timestamp", []), q["open"], q["high"], q["low"], q["close"]) if None not in v]
        return s, L, m.get("chartPreviousClose") or m.get("previousClose")
    except Exception as h:
        return s, type(h).__name__ + " " + str(getattr(h, "code", "")), None


def tur(yer):
    with ThreadPoolExecutor(6) as h:
        S = list(h.map(al, LISTE))
    iyi = [(s, L, o) for s, L, o in S if isinstance(L, list) and L]
    simdi = int(time.time())
    ozet = {"an": simdi, "f": {s: [L[-1][4], round((L[-1][4] / o - 1) * 100, 2) if o else None, min(L[-1][0] + 60, simdi)] for s, L, o in iyi}}
    for s, L, o in iyi:
        (yer / (s + ".json")).write_text(json.dumps({"o": o, "m": L}, separators=(",", ":")))
    (yer / "ozet.json").write_text(json.dumps(ozet, separators=(",", ":")))
    print(dt.datetime.now(TR).strftime("%H:%M:%S"), len(iyi), "/", len(LISTE), next((L for _, L, _ in S if isinstance(L, str)), ""), flush=True)
    return len(iyi), ozet["f"].get("XU100", [0, 0, 0])[2]


def git(yer, *a):
    return subprocess.run(["git", "-C", str(yer), *a]).returncode


def main():
    yer, bitis, ilk = pathlib.Path(sys.argv[1]), dt.time.fromisoformat(sys.argv[2]), True
    while True:
        simdi, bas = dt.datetime.now(TR), time.time()
        if not ilk and simdi.time() >= bitis:
            return
        if ilk or simdi.time() >= dt.time(10, 5):
            n, son = tur(yer)
            if n:   # geçmiş büyümesin diye `veri` dalında tek kayıt tutulur; bu dala başka kimse yazmaz
                git(yer, "add", "-A"); git(yer, "commit", "-q", "--amend", "-m", "BIST fiyat kaydı")
                if git(yer, "push", "-q", "-f", "origin", "HEAD:veri"):
                    print("Yüklenemedi, sonraki turda yeniden denenecek", flush=True)
            if simdi.time() > dt.time(10, 45) and dt.datetime.fromtimestamp(son, TR).date() != simdi.date():
                print("Bugün seans yok"); return
        ilk = False
        time.sleep(max(5, ARALIK - (time.time() - bas)))


if __name__ == "__main__":
    main()
