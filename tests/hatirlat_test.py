#!/usr/bin/env python3
"""khipu_hatirlat.py birim ve akış testleri (ağa çıkmadan çalışır)."""
import datetime
import os
import shutil
import sys
import tempfile

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
import khipu_hatirlat as H


def ornek_durum():
    return {
        "tahtalar": {
            "hedef": {
                "ad": "Ortak hedefler",
                "kartli": True,
                "sutunlar": [{"id": "s1", "ad": "Hedefler"}, {"id": "s2", "ad": "Aklımızda"}],
                "kartlar": [
                    {"id": "k_gec", "sutun": "s1", "metin": "Geciken teslim", "tarih": "12 Aralık", "tson": "2026-12-12", "cizili": False},
                    {"id": "k_bugun", "sutun": "s1", "metin": "Bugünkü sunum", "tarih": "15 Aralık", "tson": "2026-12-15", "cizili": False},
                    {"id": "k_yarin", "sutun": "s1", "metin": "Yarınki rapor", "tarih": "16 Aralık", "tson": "2026-12-16", "cizili": False},
                    {"id": "k_3gun", "sutun": "s2", "metin": "Üç gün sonraki iş", "tarih": "18 Aralık", "tson": "2026-12-18", "cizili": False},
                    {"id": "k_uzak", "sutun": "s1", "metin": "Uzak hedef", "tarih": "25 Aralık", "tson": "2026-12-25", "cizili": False},
                    {"id": "k_cizili", "sutun": "s1", "metin": "Tamamlanmış iş", "tarih": "14 Aralık", "tson": "2026-12-14", "cizili": True},
                    {"id": "k_bitti", "sutun": "bitti", "metin": "Biten iş", "tarih": "14 Aralık", "tson": "2026-12-14", "cizili": False},
                    {"id": "k_vaz", "sutun": "vazgectik", "metin": "Vazgeçilen", "tarih": "14 Aralık", "tson": "2026-12-14", "cizili": False},
                    {"id": "k_tarihsiz", "sutun": "s1", "metin": "Tarihsiz", "cizili": False},
                ],
            },
            "gorev": {
                "ad": "Kim ne yapıyor",
                "kartli": True,
                "sutunlar": [{"id": "g1", "ad": "Kişi 1"}],
                "kartlar": [
                    {"id": "k_gor", "sutun": "g1", "metin": "Fatura kontrolü <acil>", "tarih": "17 Aralık", "tson": "2026-12-17", "cizili": False},
                ],
            },
        }
    }


def main():
    bugun = datetime.date(2026, 12, 15)
    durum = ornek_durum()

    # 1) Süzme ve sıralama
    ks = H.yaklasan_kartlar(durum, bugun=bugun, esik_gun=3)
    idler = [k["id"] for k in ks]
    assert idler == ["k_gec", "k_bugun", "k_yarin", "k_gor", "k_3gun"], f"Yanlış sıra/süzme: {idler}"

    # 2) HTML kaçış ve biçimleme
    msg = H.mesaj_bicimle(ks, bugun=bugun, khipu_adres="http://khipu:3003")
    assert "Geciken teslim" in msg and "3 gün geçti" in msg, msg
    assert "Bugünkü sunum" in msg and "BUGÜN" in msg, msg
    assert "Yarınki rapor" in msg and "yarın" in msg, msg
    assert "&lt;acil&gt;" in msg, "HTML kaçışı eksik"
    assert "Uzak hedef" not in msg and "Tamamlanmış iş" not in msg and "Biten iş" not in msg, msg

    # 3) Şerit özeti
    sn, sev = H.serit_ozet(ks)
    assert sev == "uyari" and "Geciken teslim" in sn and "Bugünkü sunum" in sn and len(sn) <= 200, (sn, sev)

    # 4) Acil iş yoksa tamamen sessiz
    bos_durum = {"tahtalar": {"hedef": {"ad": "Hedef", "kartli": True, "sutunlar": [{"id": "s1", "ad": "H"}], "kartlar": [
        {"id": "k_uzak", "sutun": "s1", "metin": "Uzak", "tson": "2026-12-30", "cizili": False}
    ]}}}
    giden_tg = []
    giden_serit = []

    def sahte_http(url, govde=None):
        if url.endswith("/api/durum"):
            return bos_durum
        giden_serit.append(govde)
        return {"ok": True}

    r_bos = H.calistir(
        khipu_url="http://khipu:3003", khipu_adres="http://khipu:3003",
        token="tok", chat_id="-100", bugun=bugun, esik_gun=3,
        http_fn=sahte_http, tg_fn=lambda g: giden_tg.append(g),
    )
    assert r_bos["durum"] == "sessiz" and not giden_tg and not giden_serit, r_bos

    # 5) Tekrar önleme (aynı gün 2. çalışmada sessiz, ertesi gün tekrar gönderir)
    gecici = tempfile.mkdtemp(prefix="khipu-hatirlat-test-")
    try:
        durum_dosya = os.path.join(gecici, "durum.json")

        def sahte_http_dolu(url, govde=None):
            if url.endswith("/api/durum"):
                return durum
            giden_serit.append(govde)
            return {"ok": True}

        r1 = H.calistir(
            khipu_url="http://khipu:3003", khipu_adres="http://khipu:3003",
            token="tok", chat_id="-100", topic_id=46, bugun=bugun, esik_gun=3,
            durum_dosya=durum_dosya, http_fn=sahte_http_dolu, tg_fn=lambda g: giden_tg.append(g),
        )
        assert r1["durum"] == "gonderildi" and r1["gonderilen"] == 5 and len(giden_tg) == 1, r1
        assert giden_tg[0]["message_thread_id"] == 46 and len(giden_serit) == 1, (giden_tg, giden_serit)

        # Aynı gün 2. kez -> sessiz
        r2 = H.calistir(
            khipu_url="http://khipu:3003", khipu_adres="http://khipu:3003",
            token="tok", chat_id="-100", topic_id=46, bugun=bugun, esik_gun=3,
            durum_dosya=durum_dosya, http_fn=sahte_http_dolu, tg_fn=lambda g: giden_tg.append(g),
        )
        assert r2["durum"] == "sessiz" and len(giden_tg) == 1, r2

        # Ertesi gün -> tekrar hatırlatır
        r3 = H.calistir(
            khipu_url="http://khipu:3003", khipu_adres="http://khipu:3003",
            token="tok", chat_id="-100", topic_id=46, bugun=bugun + datetime.timedelta(days=1), esik_gun=3,
            durum_dosya=durum_dosya, http_fn=sahte_http_dolu, tg_fn=lambda g: giden_tg.append(g),
        )
        assert r3["durum"] == "gonderildi" and len(giden_tg) == 2, r3

        # --dry-run hiç gönderim yapmaz
        r_dry = H.calistir(
            khipu_url="http://khipu:3003", khipu_adres="http://khipu:3003",
            token="", chat_id="", bugun=bugun, esik_gun=3, dry_run=True, zorla=True,
            http_fn=sahte_http_dolu, tg_fn=lambda g: giden_tg.append(g),
        )
        assert r_dry["durum"] == "dry_run" and len(giden_tg) == 2, r_dry
    finally:
        shutil.rmtree(gecici, ignore_errors=True)

    print("Hatırlatıcı testleri: hepsi geçti.")


if __name__ == "__main__":
    main()
