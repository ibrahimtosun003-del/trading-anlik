"""ALL TRADE: üç piyasayı birlikte tarar, kuralın sinyallerini kaydeder. Gerçek emir göndermez.

Kural (2025 verisiyle 24 kural x 2 pozisyon sayısı arasından seçildi, sonradan değiştirilmez):
- Piyasa uygun: S&P 500 / BIST 100 / Bitcoin son fiyatı 50 günlük ortalamasının üstünde.
- Varlık uygun: fiyat > 20 günlük ortalama > 50 günlük ortalama.
- Alış: saatlik kapanış son 20 günün tepesini aşınca, bir sonraki saatin açılışından.
- Satış: alıştan 2,5 günlük hareket (ATR14) aşağısı ya da 20 işlem günü. Sabit kâr noktası denendi, sonucu kötüleştirdi.
- Aynı saatte birden çok varsa 20 günlük yükselişi oynaklığına göre en güçlü 3'ü yazılır.
- Haber fırsatı (kullanıcı istedi): piyasa uygunken o gün haberi olan varlığın son fiyatı, önceki günün kapanışından
  en az 1 günlük hareket (ATR14) yukarıdaysa; saatin bitmesi beklenmez. Zarar noktası aynı, en çok 5 işlem günü, kasada en çok 1 haber pozisyonu.
  Geçmişte işlem başına küçük kâr çıktı ama rastlantıdan ayrılamadı (arastirma/alltrade/haber*.py).
Kasa (300 $, en çok 3 pozisyon) sayfada, düğmeye basılan andan itibaren bu sinyallerden hesaplanır.
"""
import concurrent.futures as cf
import datetime as dt
import json
import os
import statistics as st

from . import gunhaber, haber, haber_suzgec, kaynak, piyasa as p, seviye
from .veri import ayristir, indir

SAAT, ATR_KAT, GUN, ILK, SAKLA = 3600, 2.5, 20, 3, 100
HABER_ATR, HABER_GUN, HABER_EN = 1, 5, 12
URL = "https://query2.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=1h"
OLCUT = {"abd": ("SPY", "S&P 500"), "bist": ("XU100.IS", "BIST 100"), "kripto": ("BTC-USD", "Bitcoin")}
TAVAN = 0.097   # BIST günlük fiyat marjı %10 (Yıldız ve Ana Pazar); fiyat adımı yuvarlaması için pay bırakılır
BOLGE = {"abd": p.NY, "bist": p.TR, "kripto": dt.timezone.utc}
# 15.03.2025 - 28.12.2026, 3 pozisyon, masraf dahil; arastirma/alltrade/
# dolar karşılığı, risk sınırlarıyla: arastirma/denetim/sinir.py (29.12.2026). sp: aynı dönemde S&P 500 fonu
GECMIS = {"son": 291, "islem": 104, "kazanan": 46, "dusus": 27, "gun60": [-10, 0, 15], "gun60_art": 46, "deneme": 59, "sp": 394, "sp_dusus": 14}

# Günlük al-sat (kullanıcı istedi, 29.12.2026): aynı alış işareti, piyasa başına günde en çok 1 işlem, aynı gün satış.
# TP ve SL'yi sistem alış anında saatlik mumlardan kendisi koyar (kullanıcı istedi, 31.12.2026): ta/seviye.py. Öncesinde stop 1 günlük hareketti, TP yoktu.
# ABD yok: Midas'ta emir başına 1,50 $ komisyon küçük kasada her kazancı siler. Geçmişi: arastirma/denetim/gunluk.py
GUN_SAT = {"bist": (17, 30), "kripto": (23, 0)}   # İstanbul saati
GUN_KALAN = 2 * SAAT
# Günün adayı (kullanıcı istedi: her gün işlem açılsın): o piyasada o gün işaret çıkmadıysa endeks şartı aranmadan en güçlü varlık. Saatler İstanbul, dakika olarak.
ADAY = (("bist", 705, 930), ("kripto", 1140, 1260))
# Kullanıcı kabul etti (31.12.2026): BIST'te o gün %5 ve üstü yükselmiş hisse alınmaz; akşam yalnızca o gün artıda olan coin seçilir.
# Kanıt: arastirma/izleme/bulgular.md
YUKSELMIS = 0.05
GECMIS_G = {"son": 91, "islem": 1060, "kazanan": 40, "dusus": 85, "ort": -0.20, "masrafsiz": 612, "gun60": [-27, -14, 16], "gun60_art": 29, "deneme": 119,
            "isaret": {"n": 460, "ort": -0.12}, "aday": {"n": 621, "ort": -0.25}, "pz": {"bist": 203, "kripto": 135}}   # arastirma/seviye/cift.py: iki piyasa kendi gününe bakar, tek kasa; alış sınırları aynı veride bulundu, iyimser


def gunler(mumlar, pz):
    """Günlük özet ve her mumun günü. [(tarih, yüksek, düşük, kapanış)], [gün sırası]"""
    G, sira = [], []
    for m in mumlar:
        g = dt.datetime.fromtimestamp(m["t"], BOLGE[pz]).date()
        if not G or G[-1][0] != g:
            G.append([g, m["h"], m["l"], m["c"]])
        else:
            G[-1][1:] = [max(G[-1][1], m["h"]), min(G[-1][2], m["l"]), m["c"]]
        sira.append(len(G) - 1)
    return G, sira


def gostergeler(G, k):
    """k. gün dahil, o güne kadarki değerler; veri yetmezse None."""
    if k < 50:
        return None
    c = [x[3] for x in G[k - 49:k + 1]]
    tr = [(max(G[i][1], G[i - 1][3]) - min(G[i][2], G[i - 1][3])) / G[i - 1][3] for i in range(k - 13, k + 1)]
    atr = sum(tr) / 14
    return {"o20": sum(c[-20:]) / 20, "o50": sum(c) / 50, "tepe": max(x[1] for x in G[k - 19:k + 1]), "atr": atr,
            "guc": (c[-1] / G[k - 20][3] - 1) / (atr * 20 ** 0.5) if atr else 0}


def piyasa_uygun(olcut, pz):
    """[(mum zamanı, uygun mu, fiyat, 50 günlük ortalama)]; ölçütün önceki kapanmış gününe göre."""
    G, sira = gunler(olcut, pz)
    c, onbellek = [], {}
    for m, k in zip(olcut, sira):
        if k - 1 not in onbellek:
            onbellek[k - 1] = gostergeler(G, k - 1)
        g = onbellek[k - 1]
        c.append((m["t"], bool(g and m["c"] > g["o50"]), m["c"], g and g["o50"]))
    return c


def tara(sembol, mumlar, pz, uygun, bas):
    """(sinyaller, şimdiki durum). Yalnızca kapanmış mumlar verilmeli; karar anında sonrası bilinmez."""
    G, sira = gunler(mumlar, pz)
    c, j, onb, durum = [], -1, {}, None
    for i, (m, k) in enumerate(zip(mumlar, sira)):
        while j + 1 < len(uygun) and uygun[j + 1][0] <= m["t"]:
            j += 1
        if m["t"] < bas and i < len(mumlar) - 1 or i == 0:
            continue
        if k - 1 not in onb:
            onb[k - 1] = gostergeler(G, k - 1)
        g = onb[k - 1]
        if not g:
            continue
        yon = m["c"] > g["o20"] > g["o50"] and g["atr"] > 0.005
        if m["t"] >= bas and j >= 0 and uygun[j][1] and yon and m["c"] > g["tepe"] >= mumlar[i - 1]["c"]:
            c.append({"m": pz, "s": sembol, "t": int(m["t"] + SAAT), "f": m["c"], "atr": round(g["atr"], 5), "guc": round(g["guc"], 3), "gi": round(m["c"] / G[k - 1][3] - 1, 4)})
        if i == len(mumlar) - 1:
            durum = {"m": pz, "s": sembol, "f": m["c"], "t": int(m["t"] + SAAT), "yon": yon, "esik": g["tepe"], "guc": round(g["guc"], 3), "atr": round(g["atr"] * 100, 2),
                     "ust": m["c"] > g["tepe"], "gi": round(m["c"] / G[k - 1][3] - 1, 4), "d20": round((m["c"] / G[max(0, k - 20)][3] - 1) * 100, 1)}
    return c, durum


def acik_mi(pz, simdi):
    """Fiyat değişebilir mi? Seans saatleri, gecikme payıyla."""
    z = dt.datetime.fromtimestamp(simdi, BOLGE[pz])
    a, b = {"abd": (565, 1010), "bist": (595, 1130), "kripto": (0, 1441)}[pz]
    return pz == "kripto" or z.weekday() < 5 and a <= z.hour * 60 + z.minute <= b


def haber_bul(pz, sem, ad, bas, simdi, getir, esik=1, kod=None, akis=()):
    """(alım sebebi sayılan haber ya da None, eleme sebebi, elenen haber). Başlığa bakar, fiyata bakmaz.

    Son 5 günün haberleri de alınır: aynı olay önceki seansta duyulduysa bugünkü kopyası yeni haber sayılmaz."""
    if pz == "abd":
        L = gunhaber.sec_oku(getir(haber.SEC % kod[sem], haber.SEC_UA), bas) if sem in kod else []
    else:
        g = dt.datetime.fromtimestamp(simdi, dt.timezone.utc).date()
        L = gunhaber.google_oku(getir(gunhaber.google_url(sem, ad, pz, g - dt.timedelta(5), g + dt.timedelta(1))), sem, ad, pz)
    var = {h["b"].lower() for h in L}
    L += [h for h in akis if h["m"] == pz and h["s"] == sem and (pz == "abd" or h["b"].lower() not in var)]
    if len({h["y"] for h in L if bas <= h["t"] <= simdi and kaynak.guvenilir(h)}) < esik:
        return None, "", None
    return haber_suzgec.sec(L, sem, ad, pz, bas, simdi)


def haber_akisi(listeler, adlar, yol, simdi, getir, bellek):
    """Son 24 saatin haberleri, bütün varlıklar için. Her turda sıradaki birkaç grup sorulur; hepsi yaklaşık 10-20 dakikada bir döner.

    Yalnızca büyük kaynaklar (config/kaynaklar.json) ve resmî bildirimler kalır; aynı olayı ilk duyuran bir kez yazılır.
    BIST ve kripto: Google Haberler, 8 adlık toplu sorgu; bir tur genel, bir tur yalnızca büyük kaynaklar içinde. ABD: SEC 8-K, şirket şirket."""
    if "haber" not in bellek:
        try:
            with open(yol, encoding="utf-8") as f:
                bellek["haber"] = json.load(f)["L"]
        except (OSError, ValueError, KeyError):
            bellek["haber"] = []
        bellek["haber"] = [h for h in bellek["haber"] if kaynak.guvenilir(h)]
    sira, isler, sorun = bellek.setdefault("sira", {}), [], []
    bicim = {pz: sira.get(pz + "_site", False) for pz in ("bist", "kripto")}
    for pz, boy, adet in (("bist", 8, 7), ("kripto", 8, 3), ("abd", 1, 30)):
        L = [s for s, _ in listeler[pz]]
        ny = dt.datetime.fromtimestamp(simdi, p.NY)
        if pz == "abd" and not (ny.weekday() < 5 and 6 <= ny.hour < 20) or bellek.get("dur", {}).get(pz, 0) > simdi:
            continue
        g = [L[i:i + boy] for i in range(0, len(L), boy)]
        b = sira.get(pz, 0)
        isler += [(pz, g[(b + i) % len(g)]) for i in range(min(adet, len(g)))]
        sira[pz] = (b + adet) % len(g)
        if b + adet >= len(g):   # liste bir kez döndü: sonraki turda sorgunun öteki biçimi
            sira[pz + "_site"] = not sira.get(pz + "_site", False)

    def bir(a):
        pz, L = a
        try:
            if pz == "abd":
                kod = bellek.get("kod") or haber.sirket_kodlari(getir)
                bellek["kod"] = kod
                return [dict(h, m=pz, s=L[0]) for h in gunhaber.sec_oku(getir(haber.SEC % kod[L[0]], haber.SEC_UA), simdi - 86400)] if L[0] in kod else []
            v = getir(gunhaber.google_toplu(L, adlar[pz], pz, bicim[pz]))
            return [dict(h, m=pz, s=s) for s in L for h in gunhaber.google_oku(v, s, adlar[pz].get(s, s), pz)]
        except p.Hata as x:
            sorun.append("haber akışı %s: %s" % (pz, x))
            if "429" in str(x) or "403" in str(x):
                bellek.setdefault("dur", {})[pz] = simdi + 900
            return []

    with cf.ThreadPoolExecutor(3) as h:
        yeni = [x for L in h.map(bir, isler) for x in L]
    var = {(h["m"], h["s"], h["b"].lower()) for h in bellek["haber"]}
    for h in yeni:
        k = (h["m"], h["s"], h["b"].lower())
        if k not in var and simdi - 86400 < h["t"] <= simdi and kaynak.guvenilir(h) and (h["m"] != "bist" or not haber_suzgec.baska_kurum(h["b"], h["s"], adlar["bist"].get(h["s"], h["s"]))):
            var.add(k)
            bellek["haber"].append({**{a: h[a] for a in ("m", "s", "t", "tur", "b", "y", "l", "k") if a in h}, "g": int(simdi)})
    bellek["haber"] = sorted((h for h in bellek["haber"] if h["t"] > simdi - 86400), key=lambda h: -h["t"])[:300]
    bellek["haber"] = haber_suzgec.tekille(bellek["haber"], adlar)
    yaz_kayit(yol, {"an": int(simdi), "L": bellek["haber"]})
    return sorun


def haber_adayi(mumlar, pz, simdi):
    """(tepki/ATR, atr, önceki seansın bitişi): son fiyat bugünün ve tepki eşiği aşıyorsa."""
    G, sira = gunler(mumlar, pz)
    k = sira[-1] if sira else 0
    g = gostergeler(G, k - 1) if k else None
    if not g or g["atr"] <= 0.005 or G[k][0] != dt.datetime.fromtimestamp(simdi, BOLGE[pz]).date():
        return None
    r = (mumlar[-1]["c"] / G[k - 1][3] - 1) / g["atr"]
    if r <= HABER_ATR:
        return None
    ne = {"f": mumlar[-1]["c"], "tepe": g["tepe"], "onc": G[k - 1][3], "d20": round((mumlar[-1]["c"] / G[max(0, k - 20)][3] - 1) * 100, 1)}
    return r, g["atr"], int(mumlar[sira.index(k) - 1]["t"] + SAAT), ne


def onceki_kapanis(mumlar, t, pz):
    """t anından önceki son seansın kapanışı ya da None."""
    g = dt.datetime.fromtimestamp(t, BOLGE[pz]).date()
    return next((m["c"] for m in reversed(mumlar) if m["t"] < t and dt.datetime.fromtimestamp(m["t"], BOLGE[pz]).date() < g), None)


def ilerlet(x, mumlar, kur, simdi):
    """Sinyalin alış ve satışını, var olan mumlarla tamamlar. Bir kez yazılan alış/satış değişmez.

    Son mum bitmemiş olabilir: açılışı ve o ana kadarki en düşüğü kesindir."""
    if x.get("c") or x.get("iptal") or not mumlar:
        return
    pz, gun_en = x["m"], x.get("gun", GUN)
    if "n" in x and "g" not in x:
        # ABD ve kripto: tarama anındaki fiyat. BIST verisi 15 dk geriden gelir; sinyalin zamanı da veri zamanıdır (x["t"] = şimdi - 15 dk),
        # alış o andan sonraki ilk dakikanın fiyatıdır: canlı verisi olan birinin o anda göreceği fiyat.
        a = mumlar[-1]
        if simdi > x["t"] + 6 * 3600 or "dakika" not in x and (pz == "bist" and simdi < x["t"] + 2400 or a["t"] + SAAT + 960 < simdi):
            return
        g, gt = x.pop("dakika", None) or (a["c"], int(simdi - (900 if pz == "bist" else 0)))
        x.update(g=g, gt=gt, st=g * (1 - ATR_KAT * x["atr"]), kg=kur(gt))
    son = [m for m in mumlar if m["t"] >= x["t"] - SAAT + 1]
    if not son:
        return
    if "g" not in x:
        onc = onceki_kapanis(mumlar, son[0]["t"], pz) if pz == "bist" else None
        if onc and TAVAN <= son[0]["o"] / onc - 1 < 0.11:   # tavanda satıcı olmaz; alınmış sayılmaz
            x["iptal"] = "tavan"
            return
        x.update(g=son[0]["o"], gt=int(son[0]["t"]), st=son[0]["o"] * (1 - ATR_KAT * x["atr"]), kg=kur(son[0]["t"]))
    yol = [m for m in mumlar if m["t"] >= x["gt"]]
    if not yol:
        a = mumlar[-1]
        if a["t"] + SAAT > x["gt"]:
            x["son"], x["sont"] = a["c"], int(min(a["t"] + SAAT, simdi))
            if a["c"] <= x["st"]:
                x["c"] = {"t": int(simdi), "f": a["c"], "n": "zarar noktası", "k": kur(simdi)}
        return
    # bölünme gibi düzeltmelerde geçmiş fiyat değişir; aynı mumun açılışıyla ölçeklenir
    olcek = yol[0]["o"] / x["g"] if yol[0]["t"] == x["gt"] and abs(yol[0]["o"] / x["g"] - 1) > 0.05 else 1
    stop, G = x["st"] * olcek, []
    for i, m in enumerate(yol):
        g = dt.datetime.fromtimestamp(m["t"], BOLGE[pz]).date()
        if g not in G:
            if len(G) == gun_en:   # son günün son mumu geride kaldı
                a = yol[i - 1]
                x["c"] = {"t": int(a["t"] + SAAT), "f": a["c"] / olcek, "n": "süre", "k": kur(a["t"])}
                return
            G.append(g)
        if m["l"] <= stop and pz == "bist":
            onc = onceki_kapanis(mumlar, m["t"], pz)
            if onc and -0.11 < m["h"] / onc - 1 <= -TAVAN:   # bütün saat tabanda: alıcı yok, satış sonraki muma kalır
                continue
        if m["l"] <= stop:
            x["c"] = {"t": int(min(m["t"] + SAAT, simdi)), "f": (m["o"] if m["o"] <= stop and i else stop) / olcek, "n": "zarar noktası", "k": kur(m["t"])}
            return
    x["son"], x["sont"] = yol[-1]["c"] / olcek, int(min(yol[-1]["t"] + SAAT, simdi))


def gun_satis(pz, t):
    """t'nin İstanbul gününde satış anı."""
    return int(dt.datetime.fromtimestamp(t, p.TR).replace(hour=GUN_SAT[pz][0], minute=GUN_SAT[pz][1], second=0, microsecond=0).timestamp())


def gunici_uygun(pz, gi, aday=0):
    """Önceki kapanışa göre değişim alış sınırına uyuyor mu?"""
    return gi < YUKSELMIS if pz == "bist" else gi > 0 or not aday


def gun_sec(yeni, pz, G, simdi):
    """Bu turda görülen işaretlerin en güçlüsü; bugün bu piyasada alım yapıldıysa ya da satışa 2 saatten az kaldıysa None.

    Zamanı sistemin işareti gördüğü andır: BIST verisi geç geldiği için saat kapanışındaki fiyat alınmış sayılmaz."""
    sat = gun_satis(pz, simdi)
    gun = dt.datetime.fromtimestamp(simdi, p.TR).date()
    if simdi > sat - GUN_KALAN or any(x["m"] == pz and not x.get("iptal") and not x.get("aday") and dt.datetime.fromtimestamp(x["t"], p.TR).date() == gun for x in G):
        return None
    a = [x for x in yeni if simdi - x["t"] < SAAT and gunici_uygun(pz, x["gi"]) and not any(y["s"] == x["s"] and y["t"] > simdi - 43200 for y in G)]
    if not a:
        return None
    x = max(a, key=lambda x: x["guc"])
    return {"m": pz, "s": x["s"], "t": int(simdi), "f": x["f"], "atr": x["atr"], "guc": x["guc"], "gun": 1, "sat": sat, "id": "%s-%s-%d-g" % (pz, x["s"], simdi)}


def gun_aday(durum, G, simdi):
    """O piyasada bugün işlem yoksa en güçlüsü: önce yükselişte olanlar, yoksa hepsi. durum: {piyasa: [tara() durumu]}

    Her piyasa yalnızca kendi gününe bakar (kullanıcı kriptoda da BIST'teki düzeni istedi, 31.12.2026)."""
    z = dt.datetime.fromtimestamp(simdi, p.TR)
    bugun = [x for x in G if dt.datetime.fromtimestamp(x["t"], p.TR).date() == z.date()]
    for pz, bas, son in ADAY:
        if not bas <= z.hour * 60 + z.minute <= son or not acik_mi(pz, simdi) or any(x["m"] == pz and not x.get("iptal") for x in bugun):
            continue
        a = [x for x in durum.get(pz, []) if simdi - x["t"] < 1.5 * SAAT and x["atr"] > 0.5 and gunici_uygun(pz, x["gi"], 1) and not any(y["s"] == x["s"] for y in bugun)]
        if a:
            x = max(a, key=lambda x: (x["yon"], x["guc"]))
            return {"m": pz, "s": x["s"], "t": int(simdi), "f": x["f"], "atr": round(x["atr"] / 100, 5), "guc": x["guc"], "gun": 1, "aday": 1,
                    "sat": gun_satis(pz, simdi), "id": "%s-%s-%d-g" % (pz, x["s"], simdi)}
    return None


def ilerlet_gun(x, mumlar, kur, simdi):
    """Günlük işlemin alışı, stopu ve aynı gün satışı."""
    if x.get("c") or x.get("iptal") or not mumlar:
        return
    pz, a, sat = x["m"], mumlar[-1], x["sat"]
    if "g" not in x:
        d = x.pop("dakika", None)
        if not d and pz != "bist" and a["t"] + SAAT + 960 > simdi:
            d = (a["c"], int(simdi))
        if not d or d[1] >= sat - SAAT:
            if simdi > x["t"] + 2 * SAAT:
                x["iptal"] = "fiyat yok"
            return
        onc = onceki_kapanis(mumlar, d[1], pz) if pz == "bist" else None
        if onc and TAVAN <= d[0] / onc - 1 < 0.11:
            x["iptal"] = "tavan"
            return
        if onc and not gunici_uygun(pz, d[0] / onc - 1):   # veri gecikirken yükseldi
            x["iptal"] = "yükselmiş"
            return
        x.update(g=d[0], gt=int(d[1]), kg=kur(d[1]))
        L = [(m["t"], m["h"], m["l"]) for m in mumlar if m["t"] + SAAT <= x["gt"]]   # yalnızca alıştan önce kapanan mumlar
        x.update(seviye.seviye(L, x["g"], x["atr"], onc * (1 + TAVAN - 0.002) if onc else None))
    st, tp = x["st"], x.get("tp")   # 31.12.2026 öncesi işlemlerde tp yoktur
    for m in mumlar:
        if m["t"] < x["gt"] or m["t"] >= sat:
            continue
        if m["l"] <= st:
            onc = onceki_kapanis(mumlar, m["t"], pz) if pz == "bist" else None
            if onc and -0.11 < m["h"] / onc - 1 <= -TAVAN:   # tabanda alıcı yok
                continue
            x["c"] = {"t": int(min(m["t"] + SAAT, simdi, sat)), "f": min(st, m["o"]), "n": "zarar noktası", "k": kur(m["t"])}
            return
        if tp and m["h"] >= tp:   # aynı mumda ikisi de görüldüyse yukarıda stop sayıldı
            x["c"] = {"t": int(min(m["t"] + SAAT, simdi, sat)), "f": max(tp, m["o"]), "n": "kâr noktası", "k": kur(m["t"])}
            return
    x["son"], x["sont"] = a["c"], int(min(a["t"] + SAAT, simdi))
    if simdi < sat:
        if a["t"] <= x["gt"] and simdi > x["gt"] and a["t"] + SAAT > simdi:   # alışın saati henüz bitmedi: son fiyata bakılır
            if a["c"] <= st:
                x["c"] = {"t": int(simdi), "f": a["c"], "n": "zarar noktası", "k": kur(simdi)}
            elif tp and a["c"] >= tp:
                x["c"] = {"t": int(simdi), "f": tp, "n": "kâr noktası", "k": kur(simdi)}
        return
    x_c = gun_cikis(x, mumlar, simdi)
    if x_c:
        x["c"] = dict(x_c, k=kur(x_c["t"]))


def gun_cikis(x, mumlar, simdi):
    """Gün sonu satışı: satış saatindeki ilk fiyat; seans erken bittiyse günün son fiyatı. Fiyat gelmediyse None."""
    s = next((m for m in mumlar if x["sat"] <= m["t"] < x["sat"] + SAAT), None)
    if s:
        return {"t": x["sat"], "f": s["o"], "n": "gün sonu"}
    once = [m for m in mumlar if x["gt"] - SAAT < m["t"] < x["sat"]]
    if once and simdi > x["sat"] + 2400:
        return {"t": int(min(once[-1]["t"] + SAAT, x["sat"])), "f": once[-1]["c"], "n": "gün sonu"}
    return None


def neden(x, mumlar, uygun):
    """Karar anındaki rakamlar: fiyat, aşılan tepe ya da önceki kapanış, 20 günlük değişim, endeksin ortalamadan farkı."""
    m = [y for y in mumlar if y["t"] + SAAT <= x["t"]]
    if not m:
        return None
    G, sira = gunler(m, x["m"])
    k = sira[-1]
    g = gostergeler(G, k - 1) if k else None
    u = next((y for y in reversed(uygun) if y[0] + SAAT <= x["t"]), None)
    if not g:
        return None
    return {"f": m[-1]["c"], "tepe": g["tepe"], "onc": G[k - 1][3], "d20": round((m[-1]["c"] / G[max(0, k - 20)][3] - 1) * 100, 1),
            "e": round((u[2] / u[3] - 1) * 100, 1) if u and u[3] else None}


def sure_sonu(x, mumlar):
    """Süre dolunca satılacak mum (son günün son mumu) ya da None; zarar noktasına bakmaz."""
    G, once = [], None
    for m in mumlar:
        if m["t"] < x["gt"]:
            continue
        g = dt.datetime.fromtimestamp(m["t"], BOLGE[x["m"]]).date()
        if g not in G:
            if len(G) == x.get("gun", GUN):
                return once
            G.append(g)
        once = m
    return None


def izi(x, mumlar):
    """Alıştan süre sonuna kadar her saatin [zaman, en yüksek, kapanış, en düşük, açılış] değeri.

    Sayfada kişinin kendi TP ve SL'i ile kasanın seyri bundan hesaplanır; SL'i kuralınkinden aşağıda olabilir, o yüzden zarar noktasında kesilmez."""
    s = sure_sonu(x, mumlar)
    yol = [m for m in mumlar if m["t"] >= x["gt"] and (not s or m["t"] <= s["t"])]
    o = yol[0]["o"] / x["g"] if yol and yol[0]["t"] == x["gt"] and abs(yol[0]["o"] / x["g"] - 1) > 0.05 else 1
    return [[int(m["t"]), float("%.6g" % (m["h"] / o)), float("%.6g" % (m["c"] / o)), float("%.6g" % (m["l"] / o)), float("%.6g" % (m["o"] / o))] for m in yol]


def yaz_kayit(yol, d):
    with open(yol + ".yeni", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(yol + ".yeni", yol)


def calistir(listeler, klasor, cikti, simdi, getir=indir, bellek=None, adlar=None, esikler=None):
    """listeler: {piyasa: [(sembol, yahoo adı)]}. Yeni kapanan saatleri işler, kaydı ve sayfa dosyasını yazar.

    `bellek`: art arda taramalarda mumları tutan sözlük; kapalı piyasa yeniden indirilmez.
    `adlar` verilirse haber fırsatları da aranır."""
    yol = os.path.join(klasor, "sinyal.json")
    try:
        with open(yol, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        d = {"kurulus": int(simdi), "islenen": {}, "L": []}
    aralik = "1y" if not d["L"] else "6mo"
    istek = [(pz, s, y) for pz, L in listeler.items() for s, y in L] + [(pz, None, y) for pz, (y, _) in OLCUT.items()] + [("bist", "KUR", "TRY=X")]

    bellek = {} if bellek is None else bellek
    B = bellek.setdefault("mum", {})

    def bir(a):
        eski = B.get(a[:2])
        if eski and a[1] != "KUR" and not acik_mi(a[0], simdi):
            return a, eski
        for deneme in (0, 1):
            try:
                yeni = [m for m in ayristir(getir(URL % (a[2], "5d" if eski else aralik)), a[2]) if m["t"] % 1800 == 0 and m["t"] <= simdi]
                if eski and yeni:
                    yeni = [m for m in eski if m["t"] < yeni[0]["t"]] + yeni
                return a, yeni or eski or []
            except p.Hata as x:
                hata = x
        return a, hata

    with cf.ThreadPoolExecutor(8) as h:
        V = {a[:2]: m for a, m in h.map(bir, istek)}
    sorun = ["%s: %s" % (k[1] or k[0], v) for k, v in V.items() if not isinstance(v, list)]
    V = {k: v for k, v in V.items() if isinstance(v, list) and v}
    B.update(V)

    def kapanan(k):
        gec = 1200 if k[0] == "bist" else 60
        v = V.get(k) or []
        while v and v[-1]["t"] + SAAT + gec > simdi:
            v = v[:-1]
        return v
    kurlar = V.get(("bist", "KUR"))
    if not kurlar:
        raise p.Hata("Dolar kuru alınamadı; ALL TRADE bu turda çalıştırılmadı.")

    def kur_at(t):
        return round(next((m["c"] for m in reversed(kurlar) if m["t"] <= t), kurlar[0]["c"]), 4)

    piyasalar, durumlar, UY, hepsi = {}, [], {}, {}
    for pz, L in listeler.items():
        if not kapanan((pz, None)):
            continue
        u = UY[pz] = piyasa_uygun(kapanan((pz, None)), pz)
        piyasalar[pz] = {"uygun": u[-1][1], "ad": OLCUT[pz][1], "fark": round((u[-1][2] / u[-1][3] - 1) * 100, 1) if u[-1][3] else None, "t": int(u[-1][0] + SAAT)}
        # her varlığın kendi işlenen saati var: fiyatı geç gelen varlık o saati kaçırmaz
        ortak = d["islenen"].get(pz, simdi - SAKLA * 86400)
        isl = d.setdefault("islenen_v", {}).setdefault(pz, {})
        yeni, haberli = [], []
        for s, _ in L:
            m = kapanan((pz, s))
            if not m:
                continue
            c, dur = tara(s, m, pz, u, isl.get(s, ortak))
            yeni += c
            isl[s] = max(isl.get(s, ortak), m[-1]["t"] + 1)
            if adlar and u[-1][1] and acik_mi(pz, simdi):
                a = haber_adayi(V[(pz, s)], pz, simdi)
                if a and not any("n" in x and x["s"] == s and x["m"] == pz and x["t"] >= a[2] for x in d["L"]):
                    haberli.append((a, s))
            if dur:
                hepsi.setdefault(pz, []).append(dur)
            if dur and dur["yon"] and dur["t"] > simdi - 5 * 86400:
                durumlar.append(dur)
        if pz in GUN_SAT and u[-1][1]:
            x = gun_sec(yeni, pz, d.setdefault("G", []), simdi)
            if x:
                d["G"].append(x)
        saat = {}
        for x in yeni:
            saat.setdefault(x["t"], []).append(x)
        for t, v in saat.items():
            var = sum(1 for x in d["L"] if x["t"] == t and x["m"] == pz and "n" not in x)
            for x in sorted(v, key=lambda x: -x["guc"])[:max(0, ILK - var)]:
                d["L"].append(dict(x, id="%s-%s-%d" % (pz, x["s"], t), **({"geri": 1} if t < d["kurulus"] - SAAT * 3 else {})))
        bak = bellek.setdefault("bakis", {})
        haberli = [h for h in sorted(haberli, key=lambda h: -h[0][0]) if simdi - bak.get((pz, h[1]), 0) > 300][:HABER_EN]
        try:
            kod = (bellek.get("kod") or haber.sirket_kodlari(getir)) if pz == "abd" and haberli else None
            bellek["kod"] = kod or bellek.get("kod")
            for (r, atr, bas, ne), s in haberli:
                bak[(pz, s)] = simdi
                an = simdi - (900 if pz == "bist" else 0)   # fiyatın ait olduğu an; o andan sonraki haber sayılmaz
                h, sebep, el = haber_bul(pz, s, adlar[pz].get(s, s), bas, an, getir, (esikler or {}).get(pz, {}).get(s, 1), kod, bellek.get("haber", []))
                if el and not any(x["s"] == s and x["m"] == pz and x["b"] == el["b"] for x in d.get("elenen", [])):
                    d.setdefault("elenen", []).append({"m": pz, "s": s, "t": int(an), "b": el["b"], "y": el["y"], "l": el["l"], "neden": sebep, **({} if kaynak.guvenilir(el) else {"kk": 1})})
                if h:
                    d["L"].append({"m": pz, "s": s, "t": int(an), "atr": round(atr, 5), "guc": round(r, 3), "gun": HABER_GUN, "ne": dict(ne, e=round((u[-1][2] / u[-1][3] - 1) * 100, 1)),
                                   "n": {k: h[k] for k in ("t", "tur", "b", "y", "l", "k") if k in h}, "id": "%s-%s-%d-h" % (pz, s, simdi)})
        except p.Hata as x:
            sorun.append("haber %s: %s" % (pz, x))
    kur = lambda pz: (lambda t: kur_at(t) if pz == "bist" else 1)
    for x in d["L"]:
        m = V.get((x["m"], x["s"]))
        if m:
            if x["m"] == "bist" and "n" in x and "g" not in x and simdi >= x["t"] + 960:
                try:
                    d1 = ayristir(getir(URL.replace("1h", "1m") % (x["s"] + ".IS", "1d")), x["s"] + ".IS")
                    y = next((y for y in d1 if y["t"] >= x["t"]), None)
                    if y:
                        x["dakika"] = (y["o"], int(y["t"]))
                except p.Hata as h:
                    sorun.append("%s: %s" % (x["s"], h))
            ilerlet(x, m, kur(x["m"]), simdi)
            if not x.get("geri") and "ne" not in x and x["m"] in UY:   # bir kez yazılır, sonradan değişmez
                ne = neden(x, m, UY[x["m"]])
                if ne:
                    x["ne"] = ne
    x = gun_aday(hepsi, d.setdefault("G", []), simdi)
    if x:
        d["G"].append(x)
    for x in d["G"]:
        m = V.get((x["m"], x["s"]))
        if not m:
            continue
        if x["m"] == "bist" and "g" not in x and not x.get("iptal") and simdi >= x["t"] + 960:
            try:
                d1 = ayristir(getir(URL.replace("1h", "1m") % (x["s"] + ".IS", "1d")), x["s"] + ".IS")
                y = next((y for y in d1 if y["t"] >= x["t"]), None)
                if y:
                    x["dakika"] = (y["o"], int(y["t"]))
            except p.Hata as h:
                sorun.append("%s: %s" % (x["s"], h))
        ilerlet_gun(x, m, kur(x["m"]), simdi)
        if "ne" not in x and x["m"] in UY:
            x["ne"] = neden(x, m, UY[x["m"]])
    d["G"] = [x for x in d["G"] if x["t"] > simdi - 400 * 86400]
    for x in d["L"]:   # küçük kaynağın haberiyle verilmiş eski sinyaller silinmez, sayfa onları listelemez
        if "n" in x and not kaynak.guvenilir(x["n"]):
            x["kk"] = 1
    d["elenen"] = [x for x in d.get("elenen", []) if x["t"] > simdi - 3 * 86400][-40:]
    d["L"] = sorted((x for x in d["L"] if x["t"] > simdi - 400 * 86400), key=lambda x: (x["t"], -x["guc"]))
    os.makedirs(klasor, exist_ok=True)
    yaz_kayit(yol, d)
    durumlar.sort(key=lambda x: (-piyasalar[x["m"]]["uygun"], -x["guc"]))
    say = {pz: sum(1 for x in durumlar if x["m"] == pz) for pz in listeler}
    fiyat = {}
    for x in d["L"] + d["G"]:
        if not x.get("c") and "son" in x:
            fiyat[x["m"] + ":" + x["s"]] = [x["son"], x["sont"]]
    yaz = {"an": int(simdi), "kurulus": d["kurulus"], "kur": kur_at(simdi), "piyasa": piyasalar, "say": say, "iyi": durumlar[:60], "fiyat": fiyat, "gecmis": GECMIS, "sorun": sorun, "elenen": d["elenen"],
           "masraf": {"abd": [0.0003, 0.35], "bist": [0.0015, 0], "kripto": [0.0020, 0]},
           "L": [{k: (float("%.7g" % v) if isinstance(v, float) else v) for k, v in x.items() if k not in ("son", "sont", "f")} for x in d["L"]]}
    yaz["gecmisG"] = GECMIS_G
    yaz["G"] = [{k: (float("%.7g" % v) if isinstance(v, float) else v) for k, v in x.items() if k not in ("son", "sont", "f", "dakika")} for x in d["G"]]
    for x, y in zip(d["G"], yaz["G"]):
        m = V.get((x["m"], x["s"]))
        if "g" in x and m and x["t"] > simdi - 35 * 86400:
            y["h"] = [[int(b["t"])] + [float("%.6g" % b[a]) for a in "hclo"] for b in m if x["gt"] <= b["t"] < x["sat"]]
            if x.get("c", {}).get("n") in ("zarar noktası", "kâr noktası"):   # kişi TP ya da SL'yi elle değiştirdiyse gün sonu fiyatı gerekir
                z = gun_cikis(x, m, simdi) if simdi >= x["sat"] else None
                if z:
                    y["z"] = dict(z, k=kur(x["m"])(z["t"]))
                else:
                    fiyat.setdefault(x["m"] + ":" + x["s"], [m[-1]["c"], int(min(m[-1]["t"] + SAAT, simdi))])
    for x, y in zip(d["L"], yaz["L"]):
        if not x.get("geri") and "g" in x and (x["m"], x["s"]) in V and (not x.get("c") or x["c"]["t"] > simdi - 35 * 86400):
            m = V[(x["m"], x["s"])]
            y["h"] = izi(x, m)
            if y["h"] and x.get("c") and x["c"]["n"] == "zarar noktası":
                s = sure_sonu(x, m)
                if s:
                    y["z"] = {"t": int(s["t"] + SAAT), "f": y["h"][-1][2], "n": "süre", "k": kur(x["m"])(s["t"])}
                else:
                    fiyat.setdefault(x["m"] + ":" + x["s"], [y["h"][-1][2], int(min(m[-1]["t"] + SAAT, simdi))])
    if cikti:
        gerek = dict.fromkeys([(x["m"], x["s"]) for x in d["G"] if x["t"] > simdi - 7 * 86400] + [(x["m"], x["s"]) for x in d["L"] if not x.get("geri") or not x.get("c")] + [(x["m"], x["s"]) for x in yaz["iyi"]])
        with open(cikti.replace(".json", "-mum.json"), "w", encoding="utf-8") as f:
            json.dump({"%s:%s" % k: [[int(m["t"])] + [float("%.5g" % m[a]) for a in "ohlc"] for m in V[k][-60:]] for k in gerek if k in V}, f, separators=(",", ":"))
        # sayfada geriye kaydırınca görünen kapanmış saatlik mumlar; varlık başına bir dosya, yalnızca açılan grafik indirir
        uz = os.path.join(os.path.dirname(cikti) or ".", "uzun")
        os.makedirs(uz, exist_ok=True)
        for k in gerek:
            if k in V:
                y = json.dumps([[int(m["t"])] + [float("%.5g" % m[a]) for a in "ohlc"] for m in V[k][-400:] if m["t"] + SAAT <= simdi], separators=(",", ":"))
                with open(os.path.join(uz, "%s-%s.json" % k), "w", encoding="utf-8") as f:
                    f.write(y)
        gec = cikti + ".yeni"
        with open(gec, "w", encoding="utf-8") as f:
            json.dump(yaz, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(gec, cikti)
    return yaz
