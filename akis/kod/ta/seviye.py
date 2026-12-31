"""ALL TRADE: kâr (TP) ve zarar (SL) noktasını saatlik mumlardan bulur. Yalnızca alıştan önce kapanmış mumlara bakar.

Dip: iki yanındaki YAN mumdan daha aşağı inen mum. Tepe: iki yanındakilerden yukarı çıkan mum.
SL: alışın altındaki en yakın dibin biraz altı (belirgin dip yoksa küçük dip, o da yoksa son mumların en düşüğü). TP: alışın üstündeki en yakın eski tepenin biraz altı.
Üstte tepe yoksa (fiyat zaten en yüksek yerindeyse) son dalganın boyu alışa eklenir."""
# BAK_TP: sayfadaki grafikte geriye kaydırınca görülen mum sayısı; daha eski tepe kullanılmaz. BAK_SL: son günlerin dipleri.
YAN, BAK_TP, BAK_SL, SL_EN, SL_COK, TP_EN, TP_COK, PAY = 4, 400, 120, 0.5, 1.0, 0.5, 1.5, 0.05   # uzaklıklar günlük hareket (ATR) cinsinden


def donusler(L, yan=YAN):
    """([(zaman, dip)], [(zaman, tepe)]); L: [(t, yüksek, düşük)]"""
    D, T = [], []
    for i in range(yan, len(L) - yan):
        w = [L[j] for j in range(i - yan, i + yan + 1) if j != i]
        if L[i][2] <= min(x[2] for x in w):
            D.append((L[i][0], L[i][2]))
        if L[i][1] >= max(x[1] for x in w):
            T.append((L[i][0], L[i][1]))
    return D, T


def seviye(L, g, atr, tavan=None, yan=YAN, sl_en=SL_EN, sl_cok=SL_COK, tp_en=TP_EN, tp_cok=TP_COK, pay=PAY):
    """{"st", "stn", "tp", "tpn"}; stn/tpn = [tür, mumun zamanı, mumdaki fiyat]. g: alış, atr: oran."""
    a, L = g * atr, L[-BAK_TP:]
    (D, T), Y = donusler(L, yan), L[-BAK_SL:]
    ara = lambda K: [x for x in K if sl_en * a <= g - x[1] + pay * a <= sl_cok * a]
    # belirgin dip yoksa küçük dipler, o da yoksa aradaki mumların en düşükleri
    alt = ara(donusler(Y, yan)[0]) or ara(donusler(Y, 2)[0]) or ara([(x[0], x[2]) for x in L[-24:]])
    if alt:
        t, f = max(alt, key=lambda x: (x[1], x[0]))
        st, stn = f - pay * a, ["dip", int(t), f]
    else:
        st, stn = g - sl_cok * a, ["uzak", 0, 0]
    ust = [x for x in T if tp_en * a <= x[1] - pay * a - g]
    yakin = min(ust, key=lambda x: (x[1], -x[0])) if ust else None
    if yakin and yakin[1] - pay * a - g <= tp_cok * a:
        tp, tpn = yakin[1] - pay * a, ["tepe", int(yakin[0]), yakin[1]]
    else:
        # son dalga: son dipten sonra görülen en yükseğe kadar
        son = [x for x in D if x[1] < g]
        d = son[-1] if son else None
        boy = max(x[1] for x in L if x[0] >= d[0]) - d[1] if d else a
        tp, tpn = g + min(max(boy, tp_en * a), tp_cok * a), ["dalga", int(d[0]) if d else 0, boy]
    if tavan and tp > tavan:
        tp, tpn = tavan, ["tavan", 0, tavan]
    y = lambda v: round(v, 2) if v >= 1 else float("%.4g" % v)
    return {"st": y(st), "stn": stn[:2] + [y(stn[2]) if stn[2] else 0], "tp": y(tp), "tpn": tpn[:2] + [y(tpn[2]) if tpn[2] else 0]}
