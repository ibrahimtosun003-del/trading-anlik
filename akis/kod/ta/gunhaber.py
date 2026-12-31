"""Her varlığın kendi geçmiş haber günleri: kaynak linkiyle, fiyat hareketine bakılmadan seçilir.

ABD: SEC 8-K bildirimleri (resmî, saati belli). BIST ve kripto: Google Haberler başlıkları.
Başlığında şirket/coin adı ve bir olay kelimesi geçenler alınır; fiyat yorumu yapan başlıklar atılır.
"""
import bisect
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import statistics
import time
import urllib.parse

from . import haber, kaynak
from . import piyasa as p
from .veri import ayristir, indir

GUN = 730
TUR = {
    "bilanco": ("Bilanço", r"bilanço|finansal sonuç|net kâr|net kar\b|çeyrek|kâr açıkla|kar açıkla|zarar açıkla"),
    "temettu": ("Temettü", r"temettü|kâr payı|kar payı"),
    "sermaye": ("Sermaye ve pay işlemi", r"bedelsiz|bedelli|sermaye artır|geri al[ıi]m|pay satış|tahvil|bono ihra|halka arz"),
    "anlasma": ("Sözleşme ve anlaşma", r"sözleşme|anlaşma|ihale|sipariş|iş ?birliği|imzala"),
    "dava": ("Ceza ve soruşturma", r"\bceza|soruşturma|\bdava|rekabet kurumu|tedbir"),
    "yonetim": ("Yönetim değişikliği", r"atandı|atama|genel müdür|istifa|yönetim kurulu"),
    "yatirim": ("Yatırım ve satın alma", r"yatırım|fabrika|tesis|teşvik|satın al|devral|birleş|kapasite|rezerv"),
}
FIYAT = r"hedef fiyat|teknik analiz|yorum|tavan|taban ol|kaç tl|ne kadar|ne zaman|nedir|nasıl|indirim|kampanya|en çok (kazan|düş|yüksel)|hisse(leri|si)? (düş|yüksel|çakıl|uç|rekor|ral)|\bvadeli|kredi faiz|maç|alım satım|yüklü al[ıi]m|bofa|aracı kurum|stad|fenerbahçe|galatasaray|beşiktaş|trabzonspor|beklentiyi|bu hafta|yarı final|sponsor|son durum|kritik seviye|hisse analiz|KAP Haberleri|hisseleri[^|]*yüksel|askerlik"
TUR_K = {
    "guvenlik": ("Güvenlik ve arıza", r"\bhack|exploit|breach|outage|vulnerab|stolen|\bhalts?\b"),
    "duzenleme": ("Dava ve düzenleme", r"(?-i:\bSEC\b)|lawsuit|court|regulat|settle|\bban(s|ned)?\b|commodity|indict|\bfined?\b"),
    "etf": ("ETF ve borsaya eklenme", r"\bETFs?\b|\bETP\b|\blist(s|ed|ing)\b|delist|futures"),
    "arz": ("Kilit açılışı ve arz", r"unlock|\bburns?\b|buyback|airdrop|tokenomics|halving|staking"),
    "guncelleme": ("Güncelleme ve yeni ürün", r"upgrade|hard fork|mainnet|testnet|launch|unveil|roll(s|ing)? ?out|roadmap|debut"),
    "ortaklik": ("Ortaklık ve yatırım", r"partner|integrat|adopt|invests?\b|investment|backs\b|acqui|treasury|stablecoin"),
    "yonetim": ("Vakıf ve yönetim", r"foundation|layoff|\bCEO\b|steps down|appoint"),
}
FIYAT_K = (r"\bprices?\b|predict|surg|soar|\brall(y|ies)|jump|plung|\bdrop|\bfall|\bfell\b|crash|slump|\bgain|\brise|\brose\b|climb|tumbl|\bslid|\bdip|"
           r"bullish|bearish|\bbulls?\b|\bbears?\b|breakout|support at|resistance|\btarget|\$\d[\d.,]*(?![\d.,]*\s?(?:million|billion|trillion|[mb]n?\b))|\d%|analy|forecast|\bcould\b|\bshould\b|\bbest\b|how to|"
           r"what is|\bwhy\b|\bvs\b|next big|to buy|outlook|whale|liquidat|presale|100x|casino|bet(ting)?\b|"
           r"\?$|good invest|\bforget\b|\bthings\b|guide|pros and cons|live market|street|council|explained|insights|risk/reward|\bworth\b")
SEC_TUR = [("2.02", "bilanco", "Bilanço"), ("2.01", "satinalma", "Satın alma tamamlandı"), ("1.01", "anlasma", "Önemli sözleşme"), ("5.02", "yonetim", "Yönetim değişikliği"),
           ("2.05", "yeniden", "Yeniden yapılanma"), ("2.06", "yeniden", "Yeniden yapılanma"), ("8.01", "diger", "Önemli açıklama"), ("7.01", "diger", "Önemli açıklama")]
DIGER_AD = {"XRP": "XRP|Ripple", "FET": r"Fetch\.ai|ASI Alliance|FET", "TON": "Toncoin|TON", "BNB": "BNB", "OKB": "OKB", "CRO": "Cronos", "GRT": "The Graph|GRT", "TRX": "TRON",
            "HBAR": "Hedera|HBAR", "SNX": "Synthetix", "LDO": "Lido", "NEAR": "NEAR Protocol|NEAR", "CRV": "Curve Finance|Curve DAO|CRV", "SAND": "The Sandbox", "ICP": "Internet Computer|ICP",
            "WIF": "dogwifhat|WIF", "AVAX": "Avalanche|AVAX", "UNI": "Uniswap", "IMX": "Immutable", "RENDER": "Render Network|RENDER", "COMP": "Compound", "TAO": "Bittensor", "WLD": "Worldcoin"}
BELIRSIZ = {"SUI", "GALA", "COMP", "PEPE", "ATOM", "XLM", "IMX", "SAND", "APT", "AVAX", "GRT", "ENA", "ICP", "TON", "NEAR", "FLOKI", "BONK", "AAVE", "TRX", "CRO", "RENDER", "PENDLE", "WIF", "APE", "MANA"}
KRIPTO_SOZ = r"crypto|token|blockchain|network|protocol|\bLabs\b|foundation|\bDAO\b|DeFi|meme ?coin|\bcoin\b|web3|stablecoin|staking|\bETF"


BASKA_VARLIK = {"ULKER": r"(?:Vural|Murat|Sabri|Ali|Yahya|Şef) Ülker", "ETH": r"Ethereum Classic", "BTC": r"Bitcoin Cash|Bitcoin SV|Bitcoin\.Tax|Brasil Bitcoin|Bitcoin Magazine"}   # adı içeren ama başka bir varlığı ya da kurumu anlatan sözler
KOD_KELIME = {"KONYA", "AFYON", "LINK", "LOGO", "FORTE", "ARENA", "MAVI", "DESA", "MARTI", "AKSA", "BERA", "DEVA", "GOODY", "TRENJ"}   # kodu günlük bir kelime olanlar


def turler(pz):
    return {a: b[0] for a, b in (TUR_K if pz == "kripto" else TUR).items()} if pz != "abd" else {a: b for _, a, b in SEC_TUR}


def ad_kalibi(sem, ad, pz):
    if pz == "kripto":
        return DIGER_AD.get(sem) or re.escape(ad)
    if sem == "THYAO":
        ad = "Türk Hava Yolları|THY"
    elif sem != ad:
        ad = re.escape(ad.split(",")[0])
    return "(?i:%s)" % ad + ("" if sem in KOD_KELIME else "|" + sem)


def sinifla(baslik, sem, ad, pz):
    """Olay türü ya da None. Yalnızca başlığa bakar; o günkü fiyat hiç kullanılmaz."""
    if sem in BASKA_VARLIK:
        baslik = re.sub(BASKA_VARLIK[sem], " ", baslik, flags=re.I)
    if not re.search(r"(?<!\w)(%s)(?!\w)" % ad_kalibi(sem, ad, pz), baslik) or haber.SPOR.search(baslik):
        return None
    if pz == "kripto":
        if re.search(FIYAT_K, baslik, re.I) or (sem in BELIRSIZ and not re.search(KRIPTO_SOZ + r"|(?-i:\b%s\b)" % sem, baslik, re.I)):
            return None
    elif re.search(FIYAT, baslik, re.I) or len(re.findall(r"\b(?!BIST)[A-Z]{4,5}\b", baslik)) > 3:
        return None
    for k, (_, r) in (TUR_K if pz == "kripto" else TUR).items():
        if re.search(r, baslik, re.I):
            return k
    return None


def google_url(sem, ad, pz, a, b):
    ad = ad_kalibi(sem, ad, pz).replace("\\", "").replace("(?i:", "").replace(")", "").split("|")
    q = "(%s) after:%s before:%s" % (" OR ".join('intitle:"%s"' % x for x in ad), a, b)
    if pz == "kripto" and sem in BELIRSIZ:
        q = "crypto " + q
    dil = dict(hl="tr", gl="TR", ceid="TR:tr") if pz == "bist" else dict(hl="en-US", gl="US", ceid="US:en")
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(dict(q=q, **dil))


def google_toplu(L, adlar, pz, site=False):
    """`site`: yalnızca listedeki büyük kaynaklar sorulur (Google bu sorguda "when:1d" sözünü dinlemez, süreyi çağıran eler).

    Birkaç varlığın son bir günü tek sorguda. Sorgu yalnızca ilk adı kullanır, başlık yine sinifla() ile elenir."""
    ad = [ad_kalibi(s, adlar.get(s, s), pz).replace("\\", "").replace("(?i:", "").replace(")", "").split("|")[0] for s in L]
    dil = dict(hl="tr", gl="TR", ceid="TR:tr") if pz == "bist" else dict(hl="en-US", gl="US", ceid="US:en")
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(dict(q="(%s) %s" % (" OR ".join('intitle:"%s"' % x for x in ad), "%s after:%s" % (kaynak.site(pz), dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(1)) if site else "when:1d"), **dil))


def _adres(it):
    k = it.find("source")
    return k.get("url") if k is not None else None


def google_oku(veri, sem, ad, pz):
    c = []
    for it in haber._xml(veri).iter("item"):
        yay = haber.temiz(it.findtext("source")) or "bilinmiyor"
        baslik = haber.temiz((it.findtext("title") or "").replace("*", " ")).removesuffix(" - " + yay)
        link, tur = haber.link_temizle(it.findtext("link")), sinifla(baslik, sem, ad, pz)
        try:
            z = haber.email.utils.parsedate_to_datetime(it.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        if tur and link:
            # Eski sonuçlarda saat hep 07:00/08:00 GMT gelir: yalnızca gün bilinir.
            c.append({"t": int(z.timestamp()), "saat": not (z.minute == z.second == 0 and z.hour in (7, 8)), "tur": tur, "b": baslik[:140], "y": yay[:40], "k": int(kaynak.buyuk(yay, _adres(it))), "l": link.replace("?oc=5", "")})
    return c


def sec_oku(veri, en_eski):
    c = []
    for h in haber.sec(veri):
        tur = next(((k, ad) for m, k, ad in SEC_TUR if m in h["baslik"]), None)
        if tur and h["link"] and h["t"] >= en_eski:
            c.append({"t": int(h["t"]), "saat": True, "tur": tur[0], "b": tur[1] + " (8-K)", "y": "SEC", "l": h["link"]})
    return c


def islem_gunu(h, gunler, cfg):
    """Haberin fiyata ilk yansıyabileceği seans; kapanıştan sonra gelen haber ertesi seansa yazılır.

    `gunler`: fiyat verisi olan günler (sıralı); tatil takvimi eski yılları kapsamadığı için veriden alınır."""
    gun = p.gun_of(h["t"], cfg)
    if h["saat"] and h["t"] >= p.an(gun, p.SEANS[cfg["piyasa"]][2], cfg):
        gun += dt.timedelta(1)
    i = bisect.bisect_left(gunler, gun.isoformat())
    return gunler[i] if i < len(gunler) and (dt.date.fromisoformat(gunler[i]) - gun).days <= 11 else None


def gunle(haberler, gunler, cfg):
    """(gün -> haberler, yayın eşiği). Çok haberli varlıkta günlerin en çok dörtte biri kalana dek gereken yayın sayısı artar."""
    g, esik = {}, 1
    for h in haberler:
        d = islem_gunu(h, gunler, cfg)
        if d:
            g.setdefault(d, []).append(h)
    while len(g) > len(gunler) / 4:
        esik += 1
        g = {d: v for d, v in g.items() if len({h["y"] for h in v}) >= esik}
    return g, esik


def saatlik_gunler(mumlar, cfg):
    """Gün -> [(seans başından dakika, o, h, l, c)], önceki mumun kapanışına oranla; ilk mum kendi açılışına."""
    g = {}
    for m in mumlar:
        gun = p.gun_of(m["t"], cfg)
        s = [p.an(gun, x, cfg) for x in p.SEANS[cfg["piyasa"]][1:]]
        if s[0] - 3599 <= m["t"] < s[1]:
            g.setdefault(gun, []).append((int((m["t"] - s[0]) // 60), m, (s[1] - s[0]) / 60))
    c = {}
    for gun, v in sorted(g.items()):
        v.sort(key=lambda x: x[0])
        if v[0][0] > 0 or v[-1][0] + 60 < v[0][2] - 1 or any(b[0] - a[0] > 61 for a, b in zip(v, v[1:])):
            continue
        once, L = v[0][1]["o"], []
        for dk, m, _ in v:
            L.append((dk, m["o"] / once, m["h"] / once, m["l"] / once, m["c"] / once))
            once = m["c"]
        c[gun.isoformat()] = L
    return c


def indir_haber(pz, liste, adlar, eski, simdi, getir=indir, isci=4):
    """Eski kayda eksik dönemi ekler. Ulaşılamayan varlık bir sonraki seferde yeniden denenir."""
    bugun, sorun = dt.datetime.fromtimestamp(simdi, dt.timezone.utc).date(), []
    en_eski = simdi - GUN * 86400
    kod = haber.sirket_kodlari(getir) if pz == "abd" else {}

    def bir(sem):
        e = eski.get(sem) or {"son": None, "h": []}
        L = list(e["h"])
        try:
            if pz == "abd":
                if sem not in kod:
                    raise p.Hata("SEC kaydı yok")
                time.sleep(0.6)
                L += sec_oku(getir((haber.SEC % kod[sem]).replace("count=10&", "count=100&"), haber.SEC_UA), en_eski)
            else:
                a = dt.date.fromisoformat(e["son"]) - dt.timedelta(3) if e["son"] else bugun - dt.timedelta(GUN)
                while a <= bugun:
                    b = min(a + dt.timedelta(92), bugun + dt.timedelta(1))
                    L += google_oku(getir(google_url(sem, adlar.get(sem, sem), pz, a, b)), sem, adlar.get(sem, sem), pz)
                    a = b
                    time.sleep(0.2)
                    if b > bugun:
                        break
        except p.Hata as x:
            sorun.append("%s: %s" % (sem, x))
            return sem, e
        tek = {(h["l"], h["b"]): h for h in L if h["t"] >= en_eski}
        return sem, {"son": bugun.isoformat(), "h": sorted(tek.values(), key=lambda h: h["t"])}

    with cf.ThreadPoolExecutor(isci) as h:
        return dict(h.map(bir, liste)), sorun


def indir_saatlik(sembol, getir=indir):
    url = "https://query2.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=1h"
    try:
        return ayristir(getir(url % (sembol, "730d")), sembol)
    except p.Hata as x:
        if "422" not in str(x):
            raise
        return ayristir(getir(url % (sembol, "1y")), sembol)   # yeni halka açılanlar


def sonraki_bilanco(k, simdi):
    """Geçen yılın aynı döneminden tahmin; resmî takvim değildir."""
    t = [h["t"] + 364 * 86400 for h in (k or {}).get("h", []) if h["tur"] == "bilanco" and h["y"] == "SEC"]
    return min((x for x in t if simdi < x < simdi + 100 * 86400), default=None)


def sayfa_dosyasi(kayit, pz, simdi):
    """Sayfanın istendiğinde yüklediği liste: her haber günü, o günkü değişim ve kaynağı."""
    c = {}
    for s, k in kayit.items():
        o = k.get("olcum")
        c[s] = {"gun": [g for g in reversed(o["gun"])] if o else [], "bil": sonraki_bilanco(k, simdi)}
    return {"tur": turler(pz), "L": c}


def _yuzde(L):
    """Gün içi değişim: seansın ilk mumunun açılışından son kapanışa, %."""
    f = 1.0
    for _, _, _, _, c in L:
        f *= c
    return (f - 1) * 100


def olc(haberler, mumlar, cfg, ortak):
    """Bir varlığın haber günleri, o günlerin saatlik oranları ve sıradan günlerle kıyası."""
    tam = saatlik_gunler(mumlar, cfg)
    gunler = sorted({p.gun_of(m["t"], cfg).isoformat() for m in mumlar})
    if not tam:
        return None
    g, esik = gunle([h for h in haberler if kaynak.guvenilir(h)], gunler, cfg)   # küçük kaynakların haberi haber günü yapmaz
    g = {d: v for d, v in sorted(g.items()) if d in tam}
    ek = [d for d in sorted(ortak) if d in tam and d not in g]
    diger = [_yuzde(v) for d, v in tam.items() if d not in g]
    return {"bas": min(tam), "esik": esik,
            "gun": [[d, round(_yuzde(tam[d]), 2), v[0]["tur"], len(v), v[0]["b"], v[0]["y"], v[0]["l"]] for d, v in g.items()],
            "ek": ek, "normal": [len(diger), round(statistics.median(map(abs, diger)), 2)] if diger else None,
            "oran": {d: [[x[0]] + [round(y, 6) for y in x[1:]] for x in tam[d]] for d in [*g, *ek]}}


def calistir(pz, liste, adlar, ad, cfg, yol, simdi, getir=indir):
    """Haberleri ve saatlik fiyatları yeniler; `yol` dosyasına yazar. Sorunları döndürür."""
    from . import olay
    try:
        with open(yol, encoding="utf-8") as f:
            eski = json.load(f)
    except (OSError, ValueError):
        eski = {}
    kayit, sorun = indir_haber(pz, liste, adlar, eski, simdi, getir)
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "olaylar.json"), encoding="utf-8") as f:
        ortak = {g.isoformat() for g in olay.olay_gunleri(json.load(f), pz)}

    def bir(sem):
        try:
            m = [x for x in indir_saatlik(ad(sem), getir) if x["t"] < p.an(p.gun_of(simdi, cfg), dt.time(0), cfg)]
            return sem, olc(kayit[sem]["h"], m, cfg, ortak)
        except p.Hata as x:
            sorun.append("%s: %s" % (sem, x))
            return sem, (eski.get(sem) or {}).get("olcum")

    with cf.ThreadPoolExecutor(6) as h:
        for sem, o in h.map(bir, liste):
            kayit[sem]["olcum"] = o
    gecici = yol + ".yeni"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(kayit, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(gecici, yol)
    return kayit, sorun


def kullan(k, simdi, az=20):
    """Senaryoda kullanılacak günler ve açıklaması.

    Son 3 günde haber varsa ve aynı türden yeterli gün varsa yalnızca o tür; yoksa kendi bütün haber günleri;
    o da azsa piyasanın ortak haber günleri eklenir.
    """
    o = k and k.get("olcum")
    if not o:
        return None
    son = next((h for h in reversed(k["h"]) if h["t"] > simdi - 3 * 86400 and h["t"] <= simdi and kaynak.guvenilir(h)), None)
    kendi, ayni = o["gun"], []
    if son:
        ayni = [g for g in kendi if g[2] == son["tur"]]
    tip = "tur" if len(ayni) >= az else "kendi" if len(kendi) >= az else "karma"
    sec = [g[0] for g in (ayni if tip == "tur" else kendi)] + (o["ek"] if tip == "karma" else [])
    if not sec:
        return None
    return {"tip": tip, "kendi": len(kendi), "ek": len(o["ek"]) if tip == "karma" else 0, "bas": o["bas"], "son": son, "gunler": [o["oran"][d] for d in sec],
            "ayni": [len(ayni), sum(1 for g in ayni if g[1] > 0), round(statistics.median(abs(g[1]) for g in ayni), 2)] if ayni else None,
            "hareket": round(statistics.median(abs(g[1]) for g in kendi), 2) if kendi else None, "normal": o["normal"]}
