"""Hangi haber kaynağı ciddiye alınır? Liste: config/kaynaklar.json (31.12.2026, kullanıcı istedi).

Google Haberler toplayıcıdır: haberin sahibi olan yayının adresine bakılır. Adres bilinmiyorsa (eski kayıtlar) yayının tam adına bakılır."""
import functools
import json
import os
import urllib.parse

YOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "kaynaklar.json")
GRUP = {"bist": ("tr", "dunya"), "abd": ("dunya",), "kripto": ("kripto", "dunya")}


@functools.lru_cache(maxsize=1)
def _liste():
    with open(YOL, encoding="utf-8") as f:
        d = json.load(f)
    alan = {a for g in ("resmi", "tr", "dunya", "kripto") for v in d[g].values() for a in v}
    return d, alan, {x.casefold() for g in ("resmi", "tr", "dunya", "kripto") for x in d[g]} | {x.casefold() for x in d["adlar"]}


def buyuk(ad, adres=None):
    """Kaynak listede mi? Adres varsa yalnızca adrese bakılır: alt alan adları sayılır, benzeyen adlar sayılmaz."""
    _, alan, adlar = _liste()
    if adres:
        h = (urllib.parse.urlsplit(adres).hostname or "").lower().split(".")
        return any(".".join(h[i:]) in alan for i in range(len(h) - 1))
    return (ad or "").strip().casefold() in adlar


def guvenilir(h):
    """Haber kaydı: {"y": yayıncı, "k": 1/0 (adresine bakıldıysa)}."""
    return bool(h["k"]) if "k" in h else buyuk(h.get("y"))


def site(pz):
    """Google Haberler sorgusuna eklenecek süzgeç; aramada küçük sitelerin yer kaplamasını önler."""
    d, a = _liste()[0], []
    for g in GRUP[pz]:
        a += [x for v in d[g].values() for x in v if x not in a]
    if pz == "bist":   # Türkçe aramada yabancı kaynaklardan yalnızca Türkçe yayını olanlar
        a = [x for v in d["tr"].values() for x in v] + ["reuters.com", "bbc.com"]
    return "(%s)" % " OR ".join("site:" + x for x in a)
