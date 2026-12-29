"""Yahoo Finance 5 dakikalık mumları (ücretsiz, resmî olmayan kaynak)."""
import gzip
import json
import math
import os
import re
import time
import urllib.error
import urllib.request

from .piyasa import Hata

UA = "Mozilla/5.0 (compatible; trading-assistant/1.0)"
SEMBOL = re.compile(r"^[A-Z]{1,5}(-[A-Z])?$|^[A-Z]{2,7}\d{0,5}-USD$|^[A-Z]{4,5}\.IS$|^XU\d{3}\.IS$|^TRY=X$")


def indir(url, ua=UA, bekle=20):
    ist = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
    for deneme in (0, 1):
        try:
            with urllib.request.urlopen(ist, timeout=bekle) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and deneme == 0:
                time.sleep(5)
                continue
            raise Hata("%s yanıtı: HTTP %d" % (url.split("/")[2], e.code))
        except (urllib.error.URLError, OSError) as e:
            raise Hata("%s adresine ulaşılamadı (%s)" % (url.split("/")[2], getattr(e, "reason", e)))


def ayristir(metin, sembol):
    try:
        r = json.loads(metin)["chart"]["result"][0]
        if r["meta"]["symbol"] != sembol:
            raise Hata("%s istendi, %s geldi." % (sembol, r["meta"]["symbol"]))
        q = r["indicators"]["quote"][0]
        zaman = r.get("timestamp") or []
        satir = zip(zaman, q["open"], q["high"], q["low"], q["close"], q["volume"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise Hata("%s için okunabilir fiyat verisi yok." % sembol)
    cikti = []
    for t, o, h, l, c, v in satir:
        f = (o, h, l, c)
        if any(x is None or not math.isfinite(x) or x <= 0 for x in f):
            continue
        if l > min(o, c) or h < max(o, c):
            continue
        cikti.append({"t": t, "o": o, "h": h, "l": l, "c": c, "v": v or 0})
    return cikti


class Yahoo:
    def __init__(self, ad=str, ara=0.3):
        self.ad, self.ara = ad, ara

    def dakikadan(self, sembol):
        """Son 5 günün 5 dakikalık mumlarını 1 dakikalıklardan kurar; yalnızca 5 dakikası da olanlar."""
        sembol, g = self.ad(sembol), {}
        time.sleep(self.ara)
        for m in ayristir(indir("https://query2.finance.yahoo.com/v8/finance/chart/%s?range=5d&interval=1m" % sembol), sembol):
            g.setdefault(int(m["t"]) // 300 * 300, []).append(m)
        return [{"t": t, "o": v[0]["o"], "h": max(m["h"] for m in v), "l": min(m["l"] for m in v), "c": v[-1]["c"],
                 "v": sum(m["v"] for m in v)} for t, v in sorted(g.items()) if len(v) == 5]

    def mumlar(self, sembol, aralik="60d"):
        sembol = self.ad(sembol)
        if not SEMBOL.match(sembol):
            raise Hata("Geçersiz sembol: %r" % sembol)
        time.sleep(self.ara)
        return ayristir(indir("https://query2.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=5m"
                              % (sembol, aralik)), sembol)


class Dosya:
    """Kayıtlı veriyle prova: klasörde SEMBOL.json veya SEMBOL.json.gz."""

    def __init__(self, klasor, ad=str):
        self.klasor, self.ad = klasor, ad

    def mumlar(self, sembol, aralik="60d"):
        sembol = self.ad(sembol)
        if not SEMBOL.match(sembol):
            raise Hata("Geçersiz sembol: %r" % sembol)
        for uz, ac in ((".json.gz", gzip.open), (".json", open)):
            yol = os.path.join(self.klasor, sembol + uz)
            if os.path.exists(yol):
                with ac(yol, "rb") as f:
                    return ayristir(f.read(), sembol)
        raise Hata("%s için kayıtlı veri yok." % sembol)
