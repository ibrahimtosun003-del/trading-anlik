"""Haber başlıklarını Türkçeye çevirir (yalnızca göstermek için). Açık kaynak dil modeli GitHub'ın makinesinde çalışır; hesap ve anahtar gerekmez.
Taramadan ayrı bir görevdir: asıl başlığa ve haber süzgecine dokunmaz, durursa tarama etkilenmez.
Sayılar, yüzdeler, hisse kodları ve yön korunmamışsa çeviri yazılmaz; sayfa o haberde İngilizce başlığı gösterir.
python3 ceviri.py <depo> <ceviri dalının klasörü> <kaç dakika>"""
import collections, json, pathlib, re, subprocess, sys, time, urllib.request
SUNUCU, ARALIK, SAKLA = "http://127.0.0.1:8080", 60, 14 * 86400
SURUM = 1   # istem değişip eski çeviriler yenilensin istenirse artır

ISTEM = """Finans haberi çevirmenisin. Verilen İngilizce haber başlığını doğal, kolay anlaşılır Türkçeye çevir. Okuyan İngilizce bilmiyor ve bu başlığa bakarak yatırım kararı verebilir.
Kurallar:
- Yalnızca Türkçe başlığı yaz. Açıklama, not, tırnak ekleme. Başlıkta olmayan bilgi ekleme, olanı atlama.
- Anlam ve yön birebir korunsun: kim kime ne yapıyor, yükseliş mi düşüş mü, kesin mi ihtimal mi, soru mu.
- Şirket, coin, kurum, ürün ve kişi adları ile hisse kodları olduğu gibi kalsın. Türkçe ekler kesme işaretiyle gelsin: Bitcoin'in, Nvidia'nın.
- Bütün sayılar kalsın, Türkçe yazılsın: $7.4 Billion = 7,4 milyar dolar; $400,000 = 400.000 dolar; $80K = 80.000 dolar; 25% = %25; $1.05 = 1,05 dolar.
- Her kelimenin ilk harfini büyütme; normal cümle gibi yaz.
Terimler: stock, shares = hisse; earnings = bilanço; revenue = gelir; dividend = temettü; buyback = geri alım; price target = hedef fiyat; upgrade/downgrade (analist) = not artırımı/not indirimi; undervalued/overvalued = ucuz/pahalı; rally = yükseliş; surge, jump = sert yükselmek; drop, slide, fall = düşmek; plunge, tumble = sert düşmek; bounce = toparlanmak; outflow/inflow = para çıkışı/para girişi; holdings = elde tutulan miktar; bullish/bearish = yükseliş beklentili/düşüş beklentili; token burn = token yakımı; token unlock = kilit açılışı; hack, exploit = siber saldırı; mainnet = ana ağ; upgrade (ağ) = güncelleme; staking = staking; stablecoin = stablecoin; futures = vadeli işlem; spot ETF = spot ETF; treasury firm = hazinesinde coin tutan şirket; Bitcoin treasury = Bitcoin hazinesi; lawsuit = dava; settlement = uzlaşma; Fed rate cut = Fed faiz indirimi; Wall Street = Wall Street; layoffs = işten çıkarma."""
ORNEK = [("Tesla Stock Slides 4% After Deliveries Miss Estimates", "Teslimatlar tahminlerin altında kalınca Tesla hissesi %4 düştü"),
         ("Why Is Solana Lagging Ethereum Despite $1.2B in ETF Inflows?", "ETF'lere 1,2 milyar dolar girmesine rağmen Solana neden Ethereum'un gerisinde kalıyor?"),
         ("Apple (AAPL) Could Fall Below $180, Analyst Warns", "Analist uyardı: Apple (AAPL) 180 doların altına düşebilir")]

# ---- hangi başlık İngilizce
ING = set("the of and for with its after into amid from says will is are was has have why how what could should here as at by to this these that than over about more your you it "
          "announces signs stock stocks shares price launches launch reports company buy sell new news market network adds unveils raises receives awarded completes appoints target contract between".split())
TRK = re.compile(r"[ğşıİĞŞ]|(?i:\b(ve|ile|için|bir|bu|yeni|milyar|milyon|hisse|hisseleri)\b)")


def ingilizce(b, pz="kripto"):
    """BIST başlıkları Türkçedir, orada İngilizce olduğu belli olmalı; ABD ve kriptoda tersi."""
    k = re.findall(r"(?<!['’])\b[A-Za-z]+", b); n = sum(w.lower() in ING for w in k)
    return n >= 2 and n >= len(k) / 6 if pz == "bist" or TRK.search(b) else True


# ---- çeviri doğru mu: sayılar, para birimi, yüzde, kod, yön
CARP = {"k": 1e3, "thousand": 1e3, "bin": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "milyon": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "milyar": 1e9, "t": 1e12, "trillion": 1e12, "trilyon": 1e12}
YAZI = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|first|second|third|fourth|fifth|half|double[sd]?|triple[sd]?|twice|twin|single|hundred|thousand|million|billion|trillion|quarter|back-to-back|both|decade|century|jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)\b", re.I)


def sayilar(b, tr):
    c = collections.Counter()
    for m in re.finditer(r"(\d+(?:[.,]\d+)*)(?:[ -]?(k|thousand|bin|mn|million|milyon|m|bn|billion|milyar|b|trillion|trilyon|t)\b)?", b, re.I):
        s = m[1]
        if tr:
            s = re.sub(r"\.(?=\d{3}(?:\D|$))", "", s).replace(",", ".")
        else:
            s = re.sub(r",(?=\d{3}(?:\D|$))", "", s).replace(",", ".")
        try:
            c[round(float(s) * CARP.get((m[2] or "").lower(), 1), 6)] += 1
        except ValueError:
            c[s] += 1
    return c


UP = r"\b(rises?|rose|jumps?|jumped|surges?|surged|soars?|soared|gains?|climbs?|climbed|rall(?:y|ies|ied))\b"
DN = r"\b(falls?|fell|drops?|dropped|slides?|slid|plunges?|plunged|tumbles?|tumbled|sinks?|sank|declines?|declined|slumps?|slumped|crash(?:es|ed)?)\b"
YK, DS = r"yüksel|\bart(?:tı|ış|ıyor|ar|acak|abil)|sıçra|tırman|kazan|fırla|ralli|toparlan|zirve", r"düş|geril|azal|çakıl|çök|kayıp|kaybet|kaybed|değer kayb|sert sat|in(?:di|iyor)\b"


def hata(b, t):
    """Çeviride güven bozan bir şey varsa kısa açıklaması, yoksa None."""
    if not t or "\n" in t or len(t) > 3 * len(b) + 20 or len(t) < len(b) / 3:
        return "uzunluk"
    if re.search(r"[\u0400-\u04ff\u0600-\u06ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", t):
        return "yabancı harf"
    a, c = sayilar(b, 0), sayilar(t, 1)
    if a - c:
        return "sayı eksik ya da farklı: " + ", ".join("%g" % x if isinstance(x, float) else x for x in (a - c))
    if c - a and not YAZI.search(b):
        return "başlıkta olmayan sayı"
    if re.search(r"\d ?%|percent", b, re.I) and not re.search("%|yüzde", t, re.I):
        return "yüzde kayıp"
    if re.search(r"\$ ?\d", b) and not re.search(r"dolar|\$|USD", t, re.I):
        return "dolar kayıp"
    for k in re.findall(r"\(([A-Z][A-Z.]{1,5})\)", b):
        if k not in t:
            return "kod kayıp: " + k
    u, d, y, s = (re.search(x, z, re.I) for x, z in ((UP, b), (DN, b), (YK, t), (DS, t)))
    if u and not d and s and not y or d and not u and y and not s:
        return "yön ters olabilir"
    if ("?" in b) != ("?" in t):
        return "soru işareti"
    return None


# ---- model
def sor(b, uyari=None):
    m = [{"role": "system", "content": ISTEM}]
    for a, c in ORNEK:
        m += [{"role": "user", "content": a}, {"role": "assistant", "content": c}]
    m.append({"role": "user", "content": b + ("\n\n(Dikkat, önceki çeviride sorun vardı: %s. Yalnızca düzeltilmiş başlığı yaz.)" % uyari if uyari else "")})
    v = {"messages": m, "temperature": 0, "max_tokens": 200, "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False}}
    r = urllib.request.Request(SUNUCU + "/v1/chat/completions", json.dumps(v).encode(), {"Content-Type": "application/json"})
    t = json.load(urllib.request.urlopen(r, timeout=180))["choices"][0]["message"]["content"]
    return t.strip().strip('"“”').strip()


def cevir(b):
    """(çeviri ya da None, sorun)"""
    b = re.sub(r"\s+", " ", b).strip()
    t = sor(b); h = hata(b, t)
    if h:
        t = sor(b, h); h = hata(b, t)
    return (None if h else t), h
