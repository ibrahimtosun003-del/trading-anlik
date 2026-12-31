"""Haber süzgeci: bir başlık alım sebebi sayılabilir mi?

Beş soru: haber bu şirket hakkında mı, somut bir olay mı, olumlu mu, yeni mi, fiyattan önce mi (sonuncusu çağıranın `an` sınırı).
Şüpheli başlık elenir. Yalnızca başlığa bakar, fiyata bakmaz. Süzgeç yanlış sebepleri azaltır; haberle almanın kazandırdığını göstermez.
"""
import re

from . import gunhaber, kaynak

BITISIK = r"[’'\w]*"
# Şirket adından sonra gelince haberi başka bir kuruma ait yapan sözler
BAGLI = (r"emeklilik|kripto|portföy|leasing|faktoring|sigorta|teknik\b|destek hizmetleri|kültür|spor\b|voleybol|basketbol|vakfı|müzesi|üniversite|menkul|yatırım bankası|yatırım(?=[’'])|carrier")
ARACI = r"(yatırım|menkul( değerler)?|securities|portföy) (announces|:|hedef)|target price|hedef fiyat|price target|\brating\b"
KOTU = (r"ara ver|arası\b|durdur|duruyor|kapat|kapanıyor|kapandı|istifa|görevden|ayrıl|\bceza(?!yir)|satışını tamam|dağıtmayacak|kâr payı yok|soruşturma|iddia|\bdava|yangın|kaza\b|zehir|\bzarar|düştü|düşüş|geriledi|gerile|yapılandır|"
        r"borç|tasfiye|iptal|azalt|azal|bedelli|sona er|yasa[kğ]|işten çık|\bkriz|devrediyor|satıyor|pay satış|altında kal|altında\b|kredi|tahvil|bono|sendikasyon|\bgrev|temerrüt|konkordato|"
        r"haciz|geri çek|erteley|erteledi|ertelen|uyarı|devretti|görevini|eurobond|bankalar|finansal anlaşma|işsiz|suçla|mobbing|feci|devredildi")
YAZI = (r"\?|analiz|tahmin|\bözet|kimdir|kararını açıkla|ziyaret|memnuniyet|sevin[cç]|moral|umutlandır|destek\b|konuğu|değerlendirme|mesajı|sertifika|yılını|\d+ yılda|teklif|spor\b|\bfk\b|belli oldu$|\d+ ayda [\d.,]+ (milyon|milyar)[^|]*yatırım|neler söyledi|diyor|görüşmeleri|önerdiğ|aday|iddialı|"
        r"esas sözleşme|toplu iş|başlıyor$|talep toplama|müdürü [^ ]+( [^ ]+)?:|başkanı [^ ]+:|ceo['’]?su|bekleniyor|gündem|yıl dönümü|yaşında|tarihi\b")
TUTAR = r"\d[\d.,]*\s*(bin\s+\d+\s+)?(milyon|milyar|mw\b|megavat|adet|uçak)|\d{2,3}[’']?(den|dan|ten|tan) fazla uçak"
IYI = {
    "anlasma": (r"(?=.*(sözleşme|anlaşma|ihale|sipariş|\biş\b))(?=.*(%s|imzala|imzalar atıldı|imzayı attı|imzaland|kazand|(sipariş|ihale|\biş|sözleşme)[^|]{0,20} aldı\b|birinci oldu|başarısı|yeni sözleşme|ihale sözleşmesi|anlaşma[a-zıöüçşğ]* (büyüt|genişlet|tamamla|yenile)))" % TUTAR),
    "yatirim": (r"(%s)[^|]*yatırım(?!cı)|birleşme[a-zıöüçşğ]* (karar|tamamla)|dev yatırım|yeni yatırımını aç|süper teşvik|yatırım(?!cı)[^|]*(%s|yapacak|kararı)|(fabrika|tesis|santral|depo)[^|]*(açıldı|açtı|kuruyor|kuracak|devreye|işletmeye|yatırımı)|devreye al|devrede\b|ticari işletme|satın al(dı|ıyor|acak|ma)|"
                r"devral(dı|ıyor|acak|mak)|rezerv[^|]*(tespit|keşf|müjde|buldu)|kapasite[^|]*(art|yüksel|devreye)|üretime başla|üretilecek" % (TUTAR, TUTAR)),
    "sermaye": r"bedelsiz|geri al[ıi]m[^|]*(karar|başlat|genişlet|dev )|dev geri al",
    "bilanco": r"(kâr|kar|ciro|hasılat|satış gelir)[a-zıöüçşğâ’']*[^|]*(arttı|artır|artış|yüksel|katla|rekor|büyü)|zarardan kâra|beklenti[^|]*(üzerinde|aştı|aşan|katla)",
    "temettu": r"dağıtacak|ödeyecek|temettü kararı|dağıtma karar|temettü ödemesi yapılacak",
    "dava": r"(dava[^|]*(kazandı|reddedildi|düştü)|beraat|takipsizlik)",
}
YANLIS_AD = r"Lido House|Lido Advisors|Wingerworth|WIF India|Rooftop|Hamlet|[Ss]ubsea|VisualDVR|Graphene|Education|printery|\bNEAR (you|me)\b"
KOTU_K = (r"delist|reverse split|\bhack|exploit|breach|outage|vulnerab|stolen|\bhalts?\b|resign|steps? down|stepping down|layoff|\bpulls?\b|withdraw|reject|denie|delay|postpone|\bloses?\b|\blost\b|"
          r"\bexit|lawsuit|\bsues?\b|court|indict|\bfined?\b|\bban(s|ned)?\b|unlock|debt|decline|\blow\b|warning|warns|\brisks?\b|crisis|freeze|bankrupt|\bends?\b|\bcuts?\b|split from|threat|quantum")
YAZI_K = (r"\?|review|guide|here are|biggest|companies|company|proposal|charity|makeover|roadmap|proposes?|\bplans?\b|filings?\b|\bfiles?\b|race|year|winter|commitment|history|anniversary|summit|conference|chart|reward|win this|tasks|"
          r"soccer|club|selloff|could|might|expected|vote|draft|podcast|interview|sponsor|\b[A-Z]{2}00[A-Z0-9]{8}\b|form 10|key facts|compare|believes")
IYI_K = {
    "etf": r"approv|(launch|debut|begins? trading|goes live|starts? trading|lists)[^|]*(ETF|ETP)|(ETF|ETP)[^|]*(launch|debut|begins? trading|goes live|starts? trading)",
    "ortaklik": r"partner(s|ed)? (with|to)|integrates?|adopts?|invests?|acquires?|backs|adds|enables|selects|tests?|sign",
    "guncelleme": r"launch(es|ed)?\b|activat|goes live|rolls? out|unveils?|debuts?|completes?|introduc",
    "arz": r"buyback|\bburns?\b|completes?",
    "duzenleme": r"approv|selects|partner|dismiss|drops? (case|lawsuit)|wins?\b|clear(s|ed)",
    "yonetim": r"\bMOU\b|partner",
}
KUCUK = "büyük bir haber kaynağında çıkmadı"
SEC_IYI = {"bilanco", "anlasma", "satinalma"}
BOS = set("ile ve için dan den tan ten nin nın nun nün in ın un ün da de ta te bir yeni son dakika arasında bin tl lira liralık dolar dolarlık milyon milyar euro the of for to on and with its a an by as at from is are".split())


def kucuk(s):
    return s.replace("İ", "i").replace("I", "ı").lower()


def degerlendir(h, sem, ad, pz):
    """(uygun mu, eleme sebebi). h: {"b": başlık, "tur": olay türü}"""
    b, tur = h["b"], h["tur"]
    if pz == "abd":   # 8-K yalnızca olayın türünü söyler, iyi mi kötü mü olduğunu söylemez
        return (True, "") if tur in SEC_IYI else (False, "bildirimin içeriği alım için açık değil")
    if pz == "kripto":
        m = re.search(r"(?<!\w)(%s)(?!\w)" % gunhaber.ad_kalibi(sem, ad, pz), b)
        if re.search(YANLIS_AD, b) or not m:
            return False, "haber bu varlık hakkında değil"
        if re.search(KOTU_K, b, re.I):
            return False, "haber olumsuz ya da belirsiz"
        if re.search(YAZI_K, b, re.I):
            return False, "gerçekleşmiş bir olay değil"
        # varlık ya cümlenin öznesi ya da ortağı olmalı; "Solana's Drift" gibi sözler başka bir projeyi anlatır
        if re.match(r"[’']s\b", b[m.end():]) or tur != "etf" and m.start() > 0 and not re.search(r"(news: *|\b(with|on|to|for|selects|and) )\$?$", b[:m.start()], re.I):
            return False, "haber bu varlık hakkında değil"
        return (True, "") if re.search(IYI_K.get(tur, r"(?!)"), b, re.I) else (False, "olumlu bir olay seçilemedi")
    k = kucuk(b)
    if re.search(ARACI, k):
        return False, "aracı kurum yorumu"
    ad_k = kucuk(ad)
    son = r"(?:%s|\b%s\b)" % (re.escape(ad_k), kucuk(sem))
    m = re.search(son + r"[’'a-zçğıöşü]*\s*(?:\([a-z]+\)\s*)?(%s)" % BAGLI, k)
    if (m and not re.search(BAGLI, ad_k)) or (re.search(r"\biştirak|bağlı ortaklı", k) and not re.search(TUTAR, k)):
        return False, "haber başka bir kurum hakkında"
    if re.search(KOTU, k):
        return False, "haber olumsuz ya da belirsiz"
    if re.search(YAZI, k):
        return False, "gerçekleşmiş bir olay değil"
    # şirket adları içindeki "yatırım" olay sayılmaz
    k = re.sub(r"\b[a-zçğıöşü]+ yatırım(?= holding| ortaklığı| bankası|[’']|\s*\()", " ", k.replace(ad_k, " "))
    return (True, "") if re.search(IYI.get(tur, r"(?!)"), k) else (False, "olumlu bir olay seçilemedi")


def baska_kurum(b, sem, ad):
    """Başlık şirketin kendisini değil, adını taşıyan başka bir kurumu mu anlatıyor? (Garanti BBVA Emeklilik, Yapı Kredi Yatırım)"""
    ad_k = kucuk(ad)
    return bool(not re.search(BAGLI, ad_k) and re.search(r"(?:%s|\b%s\b)[’'a-zçğıöşü]*\s*(?:\([a-z]+\)\s*)?(%s)" % (re.escape(ad_k), kucuk(sem), BAGLI), kucuk(b)))


def tekille(L, adlar):
    """Aynı olayı yazan kaynaklardan ilk duyuran kalır. L: [{m, s, t, tur, b, ...}]; sırası korunur."""
    c = []
    for h in sorted(L, key=lambda h: h["t"]):
        if h.get("y") == "SEC" or not any(x["s"] == h["s"] and x["m"] == h["m"] and ayni_olay(x, h, h["s"], adlar.get(h["m"], {}).get(h["s"], h["s"])) for x in c):
            c.append(h)
    kalan = {id(h) for h in c}
    return [h for h in L if id(h) in kalan]


def _imza(b, sem, ad):
    k = kucuk(b)
    for x in (kucuk(ad), kucuk(sem)):
        k = k.replace(x, " ")
    sayi = {float(x.replace(".", "").replace(",", ".")) for x in re.findall(r"\d+(?:\.\d{3})*(?:,\d+)?", k) if len(x) < 15}
    soz = {re.split(r"[’']", w)[0][:6] for w in re.findall(r"[a-zçğıöşüâ’']{3,}", k)} - {x[:6] for x in BOS}
    return {x for x in sayi if x >= 10 and x not in range(2020, 2035)}, {w for w in soz if len(w) > 2}


def ayni_olay(a, b, sem, ad):
    """İki başlık aynı olayı mı anlatıyor? Aynı tutar ya da büyük ölçüde aynı sözcükler."""
    if kucuk(a["b"]) == kucuk(b["b"]):
        return True
    (s1, k1), (s2, k2) = _imza(a["b"], sem, ad), _imza(b["b"], sem, ad)
    if any(abs(x - y) <= 0.01 * max(x, y) for x in s1 for y in s2):
        return True
    ortak = len(k1 & k2)
    return a["tur"] == b["tur"] and ortak >= 2 and ortak / min(len(k1), len(k2)) >= 0.5


def sec(L, sem, ad, pz, bas, an):
    """(alım sebebi olan haber ya da None, eleme sebebi, elenen en yeni haber).

    L: son günlerin haberleri, `bas`tan (önceki seansın bitişi) eskiler dahil. Olayın zamanı ilk duyulduğu andır."""
    L = sorted((h for h in L if h["t"] <= an), key=lambda h: h["t"])
    sebep, elenen, yeni = "", None, [h for h in L if h["t"] >= bas]
    for h in reversed(yeni):
        # Küçük kaynak alım sebebi olamaz; yine de aşağıda olayın daha önce duyulup duyulmadığını gösterir
        ok, n = degerlendir(h, sem, ad, pz) if kaynak.guvenilir(h) else (False, KUCUK)
        if not ok:
            if not elenen or sebep == KUCUK:
                sebep, elenen = n, h
            continue
        if pz != "abd":
            # zincirleme eşleşme: kopyanın kopyası da aynı olaydır
            olay, arti = [h], True
            while arti:
                arti = [x for x in L if x not in olay and any(ayni_olay(x, y, sem, ad) for y in olay)]
                olay += arti
            h = min(olay, key=lambda x: x["t"])
            if h["t"] < bas:
                sebep, elenen = "eski haberin tekrarı", olay[0]
                continue
            h = next(x for x in sorted(olay, key=lambda x: x["t"]) if kaynak.guvenilir(x) and degerlendir(x, sem, ad, pz)[0])
        return h, "", None
    return None, sebep, elenen
