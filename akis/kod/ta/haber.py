"""Son haberler. Her haberin kendi sayfasına linki olur; linksiz haber karara katılmaz."""
import datetime as dt
import email.utils
import functools
import json
import os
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


ABD_YORUM = re.compile(r"(is|are) watching|year ahead|\b(stocks?|shares?)\b(?! (buyback|repurchase|split|sale|offering))|better buy|\bbuy or\b|price target|\bvs\b|^letter:|^opinion|^watch\b|\?|what it means|cramer|analysts?\b|"
                       r"here[’']s (why|what|how)|^why |^how |best pick|billionaire|dividend stock|to watch|podcast|: live|review", re.I)
# Adı günlük bir söz ya da başka bir şey de olan şirketler: başlıkta açıkça şirket geçmeli
ABD_AD = {"SNAP": "Snap Inc|Snapchat|Snap[’']s", "TGT": "Target Corp|Target[’']s|Target (to|says|CEO|stores|names|plans|cuts|raises|reports)", "DOW": "Dow Inc|Dow Chemical", "V": "Visa Inc|Visa[’']s|Visa (to|says|CEO|and Mastercard)|Mastercard and Visa",
          "FOXA": "Fox Corp|Fox News|Fox Sports", "GE": "GE Aerospace", "GOOGL": "Alphabet|Google", "META": "Meta|Facebook|Instagram|WhatsApp", "F": "Ford", "MS": "Morgan Stanley", "C": "Citi|Citigroup", "GS": "Goldman", "JPM": "JPMorgan|JP Morgan",
          "XOM": "Exxon", "COP": "ConocoPhillips", "BA": "Boeing", "LLY": "Eli Lilly|Lilly", "AMD": "AMD|Advanced Micro Devices", "MU": "Micron", "UNH": "UnitedHealth", "CI": "Cigna", "AMZN": "Amazon", "KO": "Coca-Cola|Coke", "DIS": "Disney",
          "MCD": "McDonald[’']s", "LOW": "Lowe[’']s", "BMY": "Bristol[- ]Myers", "T": "AT&T", "MMM": "3M", "O": "Realty Income", "LIN": "Linde", "EL": "Est[eé]e Lauder", "MO": "Altria", "SO": "Southern Co(mpany)?", "USB": "U\\.?S\\.? Bancorp",
          "CCL": "Carnival Corp|Carnival Cruise", "BKNG": "Booking Holdings|Booking\\.com", "BLK": "BlackRock", "WBD": "Warner Bros", "CAT": "Caterpillar", "DE": "Deere", "TMUS": "T-Mobile", "NOW": "ServiceNow", "HOOD": "Robinhood", "MAR": "Marriott",
          "IP": "International Paper", "PSA": "Public Storage", "SPG": "Simon Property", "SLB": "SLB|Schlumberger", "PM": "Philip Morris", "WELL": "Welltower", "IRM": "Iron Mountain", "APA": "APA Corp", "EQT": "EQT Corp", "LNG": "Cheniere", "COIN": "Coinbase"}
EK = re.compile(r",? \b(Group|Companies|Company|Technologies|Technology|Corporation|Holdings|International|Entertainment|Interactive Software|Communications|Pharmaceuticals|Platforms|Scientific|Laboratories|Networks|Systems|Global|Wholesale|Petroleum|Automotive|Motor|Brands|Industries|Beverage|Markets|Financial Services|Financial|Properties|Realty Trust|Realty|Trust|Energy)$")


def abd_adi(sem, ad):
    """Başlıkta aranacak ad kalıbı. Kod tek başına yetmez (COP, NOW, LOW gibi kodlar başka anlama gelir)."""
    if sem in ABD_AD:
        return ABD_AD[sem]
    kisa = EK.sub("", ad)
    return re.escape(kisa if len(kisa) >= 5 and kisa not in ("Delta", "General", "United", "American", "Southern", "Applied", "Monster", "Target", "Realty") else ad)


def abd_haber(veri, sem, ad):
    """Büyük kaynakların şirkete ait haberleri: adı başlıkta geçen, fiyat yorumu ya da tavsiye olmayan."""
    from . import kaynak
    kalip, c = re.compile(r"(?<!\w)(%s)(?!\w)" % abd_adi(sem, ad)), []
    for it in _xml(veri).iter("item"):
        k = it.find("source")
        yayinci = temiz(it.findtext("source")) or "bilinmiyor"
        baslik = temiz(it.findtext("title")).removesuffix(" - " + yayinci)
        link = link_temizle(it.findtext("link"))
        try:
            z = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").timestamp()
        except (TypeError, ValueError):
            continue
        if link and kaynak.buyuk(yayinci, k.get("url") if k is not None else None) and kalip.search(baslik) and not ABD_YORUM.search(baslik):
            c.append({"baslik": baslik, "yayinci": yayinci, "t": z, "link": link, "resmi": False, "tur": ""})
    return c


def topla(sembol, simdi, saat=24, getir=indir, piyasa="ABD", ad=None):
    """(haberler, ulaşılamayan kaynaklar). Ulaşılamayan kaynak gizlenmez.

    Yalnızca büyük kaynaklar (config/kaynaklar.json) ve SEC bildirimleri. Aynı olayı birkaç kaynak yazdıysa ilk duyuran kalır."""
    from . import gunhaber, haber_suzgec, kaynak
    pz = {"ABD": "abd", "BIST": "bist"}.get(piyasa, "kripto")
    kisa = sembol.removesuffix(".IS").removesuffix("-USD")
    with open(os.path.join(os.path.dirname(kaynak.YOL), "adlar.json"), encoding="utf-8") as f:
        A = json.load(f)[pz]
    if pz == "kripto" and kisa not in A:   # Yahoo kodu sayı taşıyabilir: UNI7083
        kisa = re.sub(r"\d+$", "", kisa)
    ad = A.get(kisa) or ad or kisa
    gun = dt.datetime.fromtimestamp(simdi, dt.timezone.utc).date()
    hepsi, sorun = [], []
    try:
        if pz == "abd":
            soz = " OR ".join('intitle:"%s"' % x for x in re.sub(r"\\|\([^)]*\)\??|\[[^]]*\]", "", abd_adi(kisa, ad)).split("|")[:3])
            url = GOOGLE.replace("hl=tr&gl=TR&ceid=TR:tr", "hl=en-US&gl=US&ceid=US:en") % urllib.parse.quote("(%s) %s after:%s" % (soz, kaynak.site(pz), gun - dt.timedelta(1)))
            hepsi += abd_haber(getir(url), kisa, ad)
        else:
            url = gunhaber.google_toplu([kisa], A, pz, True)
            for h in gunhaber.google_oku(getir(url), kisa, ad, pz):
                if kaynak.guvenilir(h) and not (pz == "bist" and haber_suzgec.baska_kurum(h["b"], kisa, ad)):
                    hepsi.append({"baslik": h["b"], "yayinci": h["y"], "t": h["t"], "link": h["l"], "resmi": False, "tur": h["tur"]})
    except p.Hata as e:
        sorun.append("Google Haberler: %s" % e)
    if pz == "abd":   # kriptoda ortak bildirim akışı yok; KAP'ın otomatik servisi sözleşme ister
        try:
            kod = sirket_kodlari(getir)
            if sembol in kod:
                hepsi += sec(getir(SEC % kod[sembol], SEC_UA))
            else:
                sorun.append("SEC: %s için şirket kodu bulunamadı" % sembol)
        except (p.Hata, ValueError, KeyError) as e:
            sorun.append("SEC: %s" % e)
    c = []
    for h in sorted((h for h in hepsi if simdi - saat * 3600 <= h["t"] <= simdi), key=lambda h: h["t"]):
        k = lambda x: {"b": x["baslik"], "tur": x.get("tur", "")}
        if h["resmi"] and not any(x["link"] == h["link"] for x in c) or not h["resmi"] and not any(haber_suzgec.ayni_olay(k(x), k(h), kisa, ad) for x in c if not x["resmi"]):
            c.append(h)
    return sorted(c, key=lambda h: (not h["resmi"], -h["t"])), sorun
