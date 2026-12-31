"""Haber başlıklarını Türkçeye çevirir (yalnızca göstermek için). Açık kaynak dil modeli GitHub'ın makinesinde çalışır; hesap ve anahtar gerekmez.
Taramadan ayrı bir görevdir: asıl başlığa ve haber süzgecine dokunmaz, durursa tarama etkilenmez.
Sayılar, yüzdeler, hisse kodları ve yön korunmamışsa çeviri yazılmaz; sayfa o haberde İngilizce başlığı gösterir.
python3 ceviri.py <depo> <ceviri dalının klasörü> <kaç dakika>"""
import collections, json, pathlib, re, subprocess, sys, time, urllib.request
SUNUCU, ARALIK, SAKLA = "http://127.0.0.1:8080", 60, 14 * 86400
SURUM = 2   # istem ya da model değişince artır: eski çeviriler sırayla yenilenir, o arada görünmeye devam eder

ISTEM = """Finans haberi çevirmenisin. Verilen İngilizce haber başlığını doğal, kolay anlaşılır Türkçeye çevir. Okuyan İngilizce bilmiyor ve bu başlığa bakarak yatırım kararı verebilir.
Kurallar:
- Yalnızca Türkçe başlığı yaz. Açıklama, not, tırnak ekleme. Başlıkta olmayan bilgi ekleme, olanı atlama.
- Anlam ve yön birebir korunsun: kim kime ne yapıyor, yükseliş mi düşüş mü, kesin mi ihtimal mi, soru mu.
- Şirket, coin, kurum, ürün ve kişi adları ile hisse kodları olduğu gibi kalsın. Türkçe ekler kesme işaretiyle gelsin: Bitcoin'in, Nvidia'nın.
- 21Shares, 1inch gibi rakamla başlayan adları çevirme. Bütün sayılar rakamla kalsın, Türkçe yazılsın: 3 stocks = 3 hisse; 2.5x = 2,5 kat; $7.4 Billion = 7,4 milyar dolar; $400,000 = 400.000 dolar; $80K = 80.000 dolar; 25% = %25; $1.05 = 1,05 dolar.
- Her kelimenin ilk harfini büyütme; normal cümle gibi yaz.
Terimler: stock, shares = hisse; earnings = bilanço; revenue = gelir; dividend = temettü; buyback = geri alım; price target = hedef fiyat; upgrade/downgrade (analist) = not artırımı/not indirimi; undervalued/overvalued = ucuz/pahalı; rally = yükseliş; surge, jump = sert yükselmek; drop, slide, fall = düşmek; plunge, tumble = sert düşmek; bounce = toparlanmak; outflow/inflow = para çıkışı/para girişi; holdings = elde tutulan miktar; bullish/bearish = yükseliş beklentili/düşüş beklentili; token burn = token yakımı; token unlock = kilit açılışı; hack, exploit = siber saldırı; mainnet = ana ağ; upgrade (ağ) = güncelleme; staking = staking; stablecoin = stablecoin; futures = vadeli işlem; spot ETF = spot ETF; treasury firm = hazinesinde coin tutan şirket; Bitcoin treasury = Bitcoin hazinesi; lawsuit = dava; settlement = uzlaşma; Fed rate cut = Fed faiz indirimi; Wall Street = Wall Street; layoffs = işten çıkarma; co-founder = kurucu ortak; retail = bireysel yatırımcı; X to do Y = X, Y yapacak (henüz olmadı); with one catch = ama bir ayrıntı var.
Başlıktaki geçmiş zaman geçmiş kalsın: left, fell, hit = çıktı, düştü, ulaştı. Bugünün tarihi: """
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
YAZI = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|first|second|third|fourth|fifth|half|double[sd]?|triple[sd]?|quadruple[sd]?|twice|twin|single|hundred|thousand|million|billion|trillion|quarter|back-to-back|both|decade|century|jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)\b", re.I)


def sayilar(b, tr):
    c = collections.Counter()
    for m in re.finditer(r"(\d+(?:[.,]\d+)*)(?:[ -]?(k|thousand|bin|mn|million|milyon|m|bn|billion|milyar|b|trillion|trilyon|t)%s\b)?" % ("(?:[aeıiuü]|[ıiuü]n|l[ıiuü]k|[dt][ae]n?|y[ae]|[ıiuü]n[aı]|l[ae]r\\w*)?" if tr else ""), b, re.I):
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
    for k, w in enumerate("bir|birinci|ilk iki|ikinci üç|üçüncü dört|dördüncü beş altı yedi sekiz dokuz on".split(), 1):   # "3 hisse" yerine "üç hisse" de doğrudur
        if a[float(k)] > c[float(k)] and re.search(r"\b(" + w + r")\b", t, re.I):
            c[float(k)] = a[float(k)]
    if a - c:
        return "sayı eksik ya da farklı: " + ", ".join("%g" % x if isinstance(x, float) else x for x in (a - c))
    if c - a and not YAZI.search(b):
        return "başlıkta olmayan sayı"
    if re.search(r"\d ?%|percent", b, re.I) and not re.search("%|yüzde", t, re.I):
        return "yüzde kayıp"
    if "%" in t and not re.search("%|percent|half|quarter|bps|basis", b, re.I):
        return "başlıkta olmayan yüzde"
    for k in re.findall(r"\b\d+[A-Za-z]{3,}\b", b):   # 21Shares gibi adlar
        if k.lower() not in t.lower() and k.lower().lstrip("0123456789") not in CARP:
            return "ad kayıp: " + k
    if re.search(r"\$ ?\d", b) and not re.search(r"dolar|\$|USD", t, re.I):
        return "dolar kayıp"
    for k in re.findall(r"\(([A-Z][A-Z.]{1,5})\)", b):
        if k not in t:
            return "kod kayıp: " + k
    u, d, y, s = (re.search(x, z, re.I) for x, z in ((UP, b), (DN, b), (YK, t), (DS, t)))
    if u and not d and s and not y or d and not u and y and not s:
        return "yön ters olabilir"
    if b.endswith("?") and "?" not in t or "?" in t and "?" not in b and not re.search(r"\b(why|how|what|where|when|who|which)\b", b, re.I):
        return "soru işareti"
    return None


# ---- model
def sor(b, uyari=None):
    m = [{"role": "system", "content": ISTEM + time.strftime("%d.%m.%Y") + "."}]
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


# SEC'in resmî bildirim başlığı kalıptır, modele sorulmaz
SEC = {"1.01": "önemli sözleşme", "1.02": "sözleşmenin sona ermesi", "1.03": "iflas", "1.05": "siber güvenlik olayı", "2.01": "satın alma ya da varlık satışı", "2.02": "bilanço", "2.03": "yeni borç", "2.04": "borcun erken muaccel olması",
       "2.05": "yeniden yapılanma gideri", "2.06": "değer düşüklüğü", "3.01": "borsa kotasyonu uyarısı", "3.02": "borsa dışı hisse satışı", "3.03": "hissedar haklarında değişiklik", "4.01": "denetçi değişikliği", "4.02": "eski mali tablolara güvenilmemesi",
       "5.01": "kontrol değişikliği", "5.02": "yönetim değişikliği", "5.03": "ana sözleşme değişikliği", "5.07": "genel kurul oylaması", "7.01": "yatırımcı bilgilendirmesi", "8.01": "diğer önemli olay", "9.01": "ekler"}


def sec(b):
    if not re.match(r"8-K(/A)?\b", b):
        return None
    L = list(dict.fromkeys(SEC[k] for k in re.findall(r"\b\d\.\d\d\b", b) if k in SEC and k != "9.01"))
    return "8-K bildirimi" + (" (düzeltme)" if b.startswith("8-K/A") else "") + (": " + ", ".join(L) if L else "")


# ---- sürekli görev
def git(yer, *a):
    return subprocess.run(["git", "-C", str(yer), *a], capture_output=True, text=True)


def kaynaklar(depo):
    """(güncel başlıklar, geçmiş haber günlerinin başlıkları), yeniden eskiye."""
    def al(dal, f):
        r = git(depo, "show", "refs/remotes/origin/%s:%s" % (dal, f))
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout else {}
    yeni, eski = [], []
    for h in al("tara", "haberler.json").get("L", []):
        yeni.append((h["t"], h["b"], h["m"]))
    for f, m in (("data", "abd"), ("bist", "bist"), ("kripto", "kripto")):
        yeni += [(h["t"], h["baslik"], m) for h in al("main", f + ".json").get("haberler", [])]
        for x in al("main", "senaryo-%s.json" % m).get("L", []):
            s = (x.get("haber") or {}).get("son")
            if s:
                yeni.append((s["t"], s["b"], m))
    a = al("tara", "alltrade.json")
    yeni += [(x["n"]["t"], x["n"]["b"], x["m"]) for x in a.get("L", []) + a.get("G", []) if x.get("n")]
    yeni += [(x["t"], x["b"], x["m"]) for x in a.get("elenen", [])]
    for m in ("kripto", "bist"):
        eski += [(g[0], g[4], m) for v in al("main", "haber-%s.json" % m).get("L", {}).values() for g in v["gun"]]
    sec_ = lambda L: list(dict.fromkeys(b for t, b, m in sorted(L, key=lambda x: x[0], reverse=True) if ingilizce(b, m) and not re.search(r"\(8-K\)$", b)))
    return sec_(yeni), sec_(eski)


def oku(p, bos):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return bos


def yaz(yer, ad, d):
    g = yer / (ad + ".gecici"); g.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"))); g.replace(yer / ad)


def main():
    depo, yer, bitis = sys.argv[1], pathlib.Path(sys.argv[2]), time.time() + 60 * float(sys.argv[3])
    D = oku(yer / "durum.json", {})
    if D.get("surum") != SURUM:
        D = {"surum": SURUM, "yok": {}, "gor": D.get("gor", {}), "yenile": sorted(D.get("gor", {}))}
    D["yok"] = {}   # çevrilemeyenler her başlangıçta (5-6 saatte bir) yeniden denenir
    # başlık -> çeviri; güncel ve geçmiş ayrı dosyada, sayfa geçmişi yalnızca gerekince indirir
    T = {**oku(yer / "ceviri-gecmis.json", {}).get("T", {}), **oku(yer / "ceviri.json", {}).get("T", {})}
    aksama, Y = 0, set(D.get("yenile", [])) & set(T)   # Y: önceki sürümün çevirileri
    while True:
        bas = time.time(); n = 0
        git(depo, "fetch", "-q", "--depth", "1", "origin", "+refs/heads/main:refs/remotes/origin/main", "+refs/heads/tara:refs/remotes/origin/tara")
        yeni, eski = kaynaklar(depo)
        for b in yeni + eski:
            D["gor"][b] = int(bas)
        sira = [b for L in (yeni, eski) for b in [x for x in L if x not in T] + [x for x in L if x in Y] if b not in D["yok"]]
        for b in sira:   # bir turda en çok bir dakika; sonra yeni haber var mı diye bakılır
            if time.time() - bas > ARALIK:
                break
            try:
                t, h = (sec(b), None) if sec(b) else cevir(b)
                aksama = 0
            except Exception as x:
                aksama += 1; print("Model yanıt vermedi:", type(x).__name__, x, flush=True)
                if aksama > 5:
                    sys.exit("Model çalışmıyor")
                time.sleep(5); continue
            n += 1; Y.discard(b)
            if t:
                T[b] = t
            else:
                D["yok"][b] = h; T.pop(b, None); print("ÇEVRİLMEDİ (%s): %s" % (h, b), flush=True)
        for b in [b for b, z in D["gor"].items() if z < bas - SAKLA]:
            D["gor"].pop(b); T.pop(b, None); D["yok"].pop(b, None); Y.discard(b)
        D["yenile"] = sorted(Y)
        y = set(yeni)
        if n and yeni:
            # güncel dosyada son günlerin başlıkları da kalır: sayfa birkaç saatlik eski kaydı gösterebilir
            g = {b: t for b, t in T.items() if b in y or b not in set(eski)}
            yaz(yer, "ceviri.json", {"an": int(time.time()), "T": g})
            yaz(yer, "ceviri-gecmis.json", {"an": int(time.time()), "T": {b: t for b, t in T.items() if b not in g}})
            yaz(yer, "durum.json", D)
            git(yer, "add", "-A"); git(yer, "commit", "-q", "--amend", "-m", "Başlık çevirileri")
            r = git(yer, "push", "-q", "-f", "origin", "HEAD:ceviri")
            print(time.strftime("%H:%M:%S"), "çevrilen", n, "toplam", len(T), "bekleyen", max(0, len(sira) - n), "çevrilemeyen", len(D["yok"]), "YÜKLENEMEDİ " + r.stderr[-200:] if r.returncode else "", flush=True)
        if time.time() >= bitis:
            return
        time.sleep(max(5, ARALIK - (time.time() - bas)))


if __name__ == "__main__":
    main()
