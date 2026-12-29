"""Son haberler. Her haberin kendi sayfasına linki olur; linksiz haber karara katılmaz."""
import datetime as dt
import email.utils
import functools
import json
import re
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET

from . import piyasa as p
from .veri import indir

RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%s&region=US&lang=en-US"
GOOGLE = "https://news.google.com/rss/search?q=%s&hl=tr&gl=TR&ceid=TR:tr"
SEC_KOD = "https://www.sec.gov/files/company_tickers.json"
SEC = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=%010d&type=8-K&count=10&output=atom"
SEC_UA = "trading-assistant/1.0"
SPOR = re.compile(r"basketbol|voleybol|futbol|deplasman|\bmaç", re.I)   # sponsor adı taşıyan takımlar
ANA_SAYFA = re.compile(r"^/?$")


def temiz(x, n=200):
    x = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in x or "")
    return re.sub(r"\s+", " ", x).strip()[:n]


def link_temizle(url):
    """Yalnızca http(s) ve bir haber sayfası; ana sayfa veya bozuk link -> None."""
    try:
        u = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not u.hostname or ANA_SAYFA.match(u.path):
        return None
    q = [(a, b) for a, b in urllib.parse.parse_qsl(u.query) if not a.lstrip(".").startswith(("tsrc", "utm_"))]
    return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, urllib.parse.urlencode(q), ""))


def _xml(veri):
    try:
        return ET.fromstring(veri)
    except ET.ParseError:
        raise p.Hata("Haber akışı okunamadı.")


def yahoo(veri):
    c = []
    for it in _xml(veri).iter("item"):
        al = lambda a: it.findtext(a) or ""
        link = link_temizle(al("link"))
        try:
            z = email.utils.parsedate_to_datetime(al("pubDate")).timestamp()
        except (TypeError, ValueError):
            continue
        alan = urllib.parse.urlsplit(link).hostname.removeprefix("www.") if link else "bilinmiyor"
        c.append({"baslik": temiz(al("title")), "yayinci": alan, "t": z, "link": link, "resmi": False})
    return c


def google(veri, kod, ad=None):
    """Google Haberler araması; yalnızca başlığında hisse kodu veya şirket adı geçenler."""
    kalip = re.compile(r"(?<!\w)(%s)(?!\w)" % "|".join(map(re.escape, filter(None, (kod, ad)))))
    c = []
    for it in _xml(veri).iter("item"):
        yayinci = temiz(it.findtext("source")) or "bilinmiyor"
        baslik = temiz((it.findtext("title") or "").replace("*", " ")).removesuffix(" - " + yayinci)
        try:
            z = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").timestamp()
        except (TypeError, ValueError):
            continue
        # Art arda birçok kod sayan bültenler şirkete özel haber değildir.
        if kalip.search(baslik) and not SPOR.search(baslik) and len(re.findall(r"\b(?!BIST)[A-Z]{4,5}\b", baslik)) <= 3:
            c.append({"baslik": baslik, "yayinci": yayinci, "t": z,
                      "link": link_temizle(it.findtext("link")), "resmi": False})
    return c


def sec(veri):
    c = []
    for e in _xml(veri).iter():
        if e.tag.rsplit("}", 1)[-1] != "entry":
            continue
        d = {"link": None}
        for x in e.iter():
            ad = x.tag.rsplit("}", 1)[-1]
            if ad == "link":
                d["link"] = link_temizle(x.get("href"))
            elif ad in ("title", "updated", "items-desc"):
                d[ad] = x.text or ""
        try:
            z = dt.datetime.fromisoformat(d["updated"]).timestamp()
        except (KeyError, ValueError):
            continue
        c.append({"baslik": temiz(d.get("title", "8-K") + " " + d.get("items-desc", "")),
                  "yayinci": "SEC EDGAR", "t": z, "link": d["link"], "resmi": True})
    return c


@functools.lru_cache(maxsize=1)
def sirket_kodlari(getir):
    """Sembol -> SEC şirket kodu; dosya büyük olduğu için bir kez indirilir."""
    return {v["ticker"]: v["cik_str"] for v in json.loads(getir(SEC_KOD, SEC_UA)).values()}


def topla(sembol, simdi, saat=24, getir=indir, piyasa="ABD", ad=None):
    """(haberler, ulaşılamayan kaynaklar). Ulaşılamayan kaynak gizlenmez."""
    hepsi, sorun = [], []
    try:
        hepsi += yahoo(getir(RSS % sembol))
    except p.Hata as e:
        sorun.append("Yahoo Finance: %s" % e)
    if piyasa == "BIST":
        kisa = sembol.removesuffix(".IS")
        ara = "(%s%s) when:1d" % (kisa + " hisse", ' OR "%s"' % ad if ad else "")
        try:
            hepsi += google(getir(GOOGLE % urllib.parse.quote(ara)), kisa, ad)
        except p.Hata as e:
            sorun.append("Google Haberler: %s" % e)
    try:
        kod = sirket_kodlari(getir) if piyasa == "ABD" else {}
        if piyasa != "ABD":
            pass   # kriptoda ortak bildirim akışı yok; KAP'ın otomatik servisi sözleşme ister
        elif sembol in kod:
            hepsi += sec(getir(SEC % kod[sembol], SEC_UA))
        else:
            sorun.append("SEC: %s için şirket kodu bulunamadı" % sembol)
    except (p.Hata, ValueError, KeyError) as e:
        sorun.append("SEC: %s" % e)
    gorulen, c = set(), []
    for h in sorted(hepsi, key=lambda h: (not h["resmi"], -h["t"])):
        a = h["link"] or h["baslik"]
        if simdi - saat * 3600 <= h["t"] <= simdi and a not in gorulen:
            gorulen.add(a)
            c.append(h)
    return c, sorun
