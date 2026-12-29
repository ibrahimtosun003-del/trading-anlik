"""ALL TRADE taraması: üç piyasayı birkaç dakikada bir tarar, sonucu `tara` dalına yazar.
Gerçek emir göndermez, anahtar istemez. python3 tara.py <tara dalının klasörü> <kaç dakika>"""
import json, pathlib, subprocess, sys, time
K = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(K / "kod"))
from ta import alltrade
ARALIK = 180


def oku(f):
    return json.loads((K / "kod" / "config" / f).read_text())


def git(yer, *a):
    return subprocess.run(["git", "-C", str(yer), *a]).returncode


def main():
    yer, bitis, L, B = pathlib.Path(sys.argv[1]), time.time() + 60 * float(sys.argv[2]), {}, {}
    if not (yer / "sinyal.json").exists():
        sys.exit("Kayıt bulunamadı; geçmiş silinmesin diye sıfırdan başlanmıyor.")
    for pz, f, ek in (("abd", "us_sectors.json", ""), ("bist", "bist_kategoriler.json", ".IS"), ("kripto", "kripto_kategoriler.json", "-USD")):
        j = oku(f); kod = j.get("yahoo", {}) if pz == "kripto" else {}
        L[pz] = [(x, kod.get(x, x) + ek) for v in j["kategoriler"].values() for x in v]
    while True:
        bas = time.time()
        try:
            hs = alltrade.haber_akisi(L, oku("adlar.json"), str(yer / "haberler.json"), bas, alltrade.indir, B)
            d = alltrade.calistir(L, str(yer), str(yer / "alltrade.json"), bas, bellek=B, adlar=oku("adlar.json"), esikler=oku("haber_esik.json"))
            print(time.strftime("%H:%M:%S"), "%.0f sn" % (time.time() - bas), "kayıt", len(d["L"]), "haber", sum("n" in x for x in d["L"]), "akış", len(B["haber"]), "sorun", len(d["sorun"] + hs), (d["sorun"] + hs)[:2], flush=True)
            # geçmiş büyümesin diye dalda tek kayıt tutulur; bu dala başka kimse yazmaz
            git(yer, "add", "-A"); git(yer, "commit", "-q", "--amend", "-m", "ALL TRADE taraması")
            if git(yer, "push", "-q", "-f", "origin", "HEAD:tara"):
                print("Yüklenemedi, sonraki turda yeniden denenecek", flush=True)
        except Exception as h:   # tek tur aksarsa sonraki tur sürer
            print("Bu tur aksadı:", type(h).__name__, h, flush=True)
        if time.time() >= bitis:
            return
        time.sleep(max(10, ARALIK - (time.time() - bas)))


if __name__ == "__main__":
    main()
