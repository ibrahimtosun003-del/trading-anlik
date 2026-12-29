"""Piyasa seansları (ABD, BIST, kripto): saat, tatil ve tamamlanmış mumlar."""
import datetime as dt
import math
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
TR = ZoneInfo("Europe/Istanbul")
MUM = 300
SEANS = {   # piyasa: (saat dilimi, açılış, kapanış)
    "ABD": (NY, dt.time(9, 30), dt.time(16, 0)),
    "BIST": (TR, dt.time(10, 0), dt.time(18, 0)),   # yalnızca sürekli işlem
    # Kripto 7/24 açıktır; bu gün penceresi bizim varsayımımızdır.
    "KRIPTO": (TR, dt.time(10, 0), dt.time(23, 0)),
    "KRIPTO_GECE": (TR, dt.time(0, 0), dt.time(6, 0)),   # yalnızca gece testi
}
TATIL = {"ABD": {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}, "BIST": {   # 2026 listesi yalnızca eldeki verinin başladığı ekimden sonrasını kapsar
    "2026-10-29",
    "2027-01-01", "2027-03-09", "2027-03-10", "2027-03-11", "2027-04-23", "2027-05-17", "2027-05-18",
    "2027-05-19", "2027-07-15", "2027-08-30", "2027-10-29",
}}
YARIM = {   # piyasa: (kapanış, günler)
    "ABD": (dt.time(13, 0), {"2026-11-27", "2026-12-24", "2027-11-26"}),
    "BIST": (dt.time(12, 30), {"2026-10-28", "2027-03-08", "2027-10-28"}),
}
TAKVIM_YILLARI = (2026, 2027)


class Hata(Exception):
    """Kullanıcıya olduğu gibi gösterilecek, işlemi durduran hata."""


def saat(metin):
    return dt.time.fromisoformat(metin)


def an(gun, t, cfg):
    """Piyasanın yerel gün + saati -> epoch saniye."""
    return dt.datetime.combine(gun, t, SEANS[cfg["piyasa"]][0]).timestamp()


def gun_of(ts, cfg):
    return dt.datetime.fromtimestamp(ts, SEANS[cfg["piyasa"]][0]).date()


def seans(gun, cfg):
    """(açılış, kapanış) epoch; işlem günü değilse None."""
    _, acilis, kapanis = SEANS[cfg["piyasa"]]
    if cfg["piyasa"] not in TATIL:
        return an(gun, acilis, cfg), an(gun, kapanis, cfg)
    if gun.year not in TAKVIM_YILLARI:
        raise Hata("Tatil takvimi %d yılını kapsamıyor; takvim güncellenmeden işlem yok." % gun.year)
    g = gun.isoformat()
    yarim, yarimlar = YARIM[cfg["piyasa"]]
    if gun.weekday() >= 5 or g in TATIL[cfg["piyasa"]]:
        return None
    return an(gun, acilis, cfg), an(gun, yarim if g in yarimlar else kapanis, cfg)


def seanslar(gun, cfg, kac=10):
    """`gun` ile sonraki günlerin [açılış, kapanış] listesi; sayfa açık/kapalı durumunu saate göre buradan bilir."""
    gunler = [gun + dt.timedelta(i) for i in range(kac)]
    return [[int(x) for x in s] for g in gunler if g.year in TAKVIM_YILLARI for s in [seans(g, cfg)] if s]


def pencere(gun, cfg):
    """Giriş başı, giriş sonu, en geç çıkış. Yarım günde kapanışa göre öne çekilir."""
    s = seans(gun, cfg)
    if s is None:
        return None
    fark = an(gun, SEANS[cfg["piyasa"]][2], cfg) - s[1]
    return (an(gun, saat(cfg["giris_bas"]), cfg), an(gun, saat(cfg["giris_son"]), cfg) - fark,
            an(gun, saat(cfg["cikis_son"]), cfg) - fark)


def tr(ts, tarih=False):
    d = dt.datetime.fromtimestamp(ts, TR)
    return d.strftime("%d.%m.%Y %H:%M" if tarih else "%H:%M")


def tamamlanan(mumlar, simdi):
    return [m for m in mumlar if m["t"] + MUM <= simdi]


def gunluk(mumlar, cfg):
    """Mumları piyasa gününe göre böl; yalnızca normal seans, 5 dakikalık ızgara."""
    g = {}
    for m in mumlar:
        gun = gun_of(m["t"], cfg)
        if cfg["piyasa"] in TATIL and gun.year not in TAKVIM_YILLARI:
            continue
        s = seans(gun, cfg)
        if s and s[0] <= m["t"] < s[1] and (m["t"] - s[0]) % MUM == 0:
            g.setdefault(gun, {})[int(m["t"])] = m
    return {k: [v[t] for t in sorted(v)] for k, v in sorted(g.items())}


def tam_seanslar(gunler, once, cfg):
    """`once` gününden önceki eksiksiz seanslar (ABD 78, BIST 96, kripto 156 mum).

    Az işlem gören BIST hissesinde işlemsiz 5 dakikanın mumu gelmez; açılış aralığı tamsa
    en çok `eksik_mum_en_fazla` boşluk, fiyat değişmemiş sayılarak doldurulur.
    """
    _, a, k = SEANS[cfg["piyasa"]]
    n = ((k.hour - a.hour) * 60 + k.minute - a.minute) * 60 // MUM
    ilk, izin, c = cfg["acilis_araligi_dk"] * 60 // MUM, cfg.get("eksik_mum_en_fazla", 0), []
    for g, v in gunler.items():
        s = seans(g, cfg)
        if g >= once or len(v) < n - izin or s[1] - s[0] != n * MUM:
            continue
        if len(v) < n:
            var, dolu = {int(m["t"]): m for m in v}, []
            for t in range(int(s[0]), int(s[1]), MUM):
                if t not in var and len(dolu) < ilk:
                    break
                son = dolu[-1]["c"] if dolu else None
                dolu.append(var.get(t) or {"t": t, "o": son, "h": son, "l": son, "c": son, "v": 0})
            if len(dolu) < n:
                continue
            v = dolu
        c.append(v)
    return c


def yuvarla(x, cfg, asagi=False):
    """Fiyat adımı: ABD hissesinde 0,01; BIST'te fiyata göre; coinde 5 anlamlı basamak."""
    for alt, adim in reversed(cfg.get("fiyat_adimlari", [])):
        if x >= alt:
            kat = x / adim
            return round((math.floor(kat + 1e-6) if asagi else round(kat)) * adim, 2)
    n = 2 if not cfg.get("fiyat_anlamli_basamak") else max(2, 4 - math.floor(math.log10(x)))
    return math.floor(x * 10 ** n + 1e-6) / 10 ** n if asagi else round(x, n)


def yaz(x):
    """Fiyatı okunur yaz: 364.18, 0.04702, 0.00000372."""
    if not x:
        return "0"
    tam, kesir = ("%.*f" % (max(2, 4 - math.floor(math.log10(abs(x)))), x)).split(".")
    return tam + "." + kesir.rstrip("0").ljust(2, "0")
