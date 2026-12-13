#!/usr/bin/env python3
"""Telegram köprüsü birim testi: /khipu ile bağlantı, /khipu_ben, sunucu yardımcıları.

Ağa çıkmaz: gonder / api / yinele taklit edilir, durum geçici dizinde tutulur.

    PYTHONUTF8=1 python tests/telegram_baglanti.py
"""
import os
import shutil
import sys
import tempfile
import time

VERI = tempfile.mkdtemp(prefix="khipu-tg-")
os.environ.update(PANO_VERI=VERI, KHIPU_KISILER="Ali,Ayşe,Can", TELEGRAM_CHAT_ID="")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as A          # noqa: E402
import khipu_tg as T     # noqa: E402

CHAT = "-1001"
giden = []
basarisiz = []
DRIVE = "https://drive.google.com/drive/mobile/folders/1AbCdEfGhIjKlMnOpQrStUv"


def sahte_gonder(metin, konu=None, yanit=None):
    giden.append(metin)
    return True


def sahte_api(metod, veri=None, sure=30):
    if metod == "getFile":
        return {"file_path": "documents/x.txt"}
    raise AssertionError(f"beklenmeyen Telegram çağrısı: {metod}")


T.A, T.CHAT, T.BOT_ADI = A, CHAT, "deneme_bot"
T.AYAR_YOLU = os.path.join(VERI, "telegram.json")
T.gonder, T.api, T.yinele = sahte_gonder, sahte_api, lambda is_, kez=3: b"merhaba\n"


def kontrol(kosul, mesaj):
    if not kosul:
        basarisiz.append(mesaj)
    return kosul


def u16(s):
    return len(s.encode("utf-16-le")) // 2


def mesaj(metin, kimden, varliklar=None, yanit=None, **ek):
    m = {"message_id": len(giden) + 1, "date": int(time.time()), "chat": {"id": int(CHAT)}, "from": kimden,
         "text": metin, **ek}
    if varliklar is not None:
        m["entities"] = varliklar
    if yanit:
        m["reply_to_message"] = yanit
    return m


def url_varligi(metin, url):
    i = metin.index(url)
    return {"type": "url", "offset": u16(metin[:i]), "length": u16(url)}


def dosyalar():
    return A.D["tahtalar"]["dosya"]["dosyalar"]


def sutun(ad):
    return next(s["id"] for s in A.D["tahtalar"]["dosya"]["sutunlar"] if s["ad"] == ad)


def son_yanit():
    return giden[-1] if giden else ""


ALI = {"id": 11, "first_name": "Ali"}
AYSE = {"id": 12, "first_name": "Ayşe"}
YABANCI = {"id": 13, "first_name": "Zeki"}

try:
    # 1) sorundaki mesaj: komut + Drive klasörü + "bunu yükle"
    metin = f"/khipu {DRIVE} bunu yükle"
    T.isle(mesaj(metin, ALI, [{"type": "bot_command", "offset": 0, "length": 6}, url_varligi(metin, DRIVE)]))
    d = dosyalar()[0] if dosyalar() else {}
    kontrol(d.get("tur") == "baglanti" and d.get("url") == DRIVE, f"Drive bağlantısı kaydedilmedi: {d}")
    kontrol(d.get("ad") == "Drive klasörü", f"başlık yanlış: {d.get('ad')}")
    kontrol(d.get("sutun") == sutun("Ali"), "bağlantı gönderenin sütununa gitmedi")
    kontrol(d.get("aciklama") == "", f"'bunu yükle' açıklama sayıldı: {d.get('aciklama')!r}")
    kontrol(d.get("kaynak") == "telegram" and d.get("boyut") == 0, "kaynak/boyut yanlış")
    beklenen = ("✅ Khipu'ya kaydedildi → <b>Ali</b>\n"
                f"🔗 <a href=\"{DRIVE}\">Drive klasörü</a>\n"
                "<i>Açıklama yok: Khipu'da açıklamaya çift tıklayıp yaz.</i>")
    kontrol(son_yanit() == beklenen, f"yanıt farklı:\n{son_yanit()}")
    kontrol("Dosyayı gönderirken" not in son_yanit(), "eski yardım yazısı döndü")
    ornek_yanit = son_yanit()

    # 2) emojili mesaja yanıt: text_link (UTF-16 konumu) + açıklama komutta
    yanit_metni = "📎 rapor burada, bakarsın"
    yanit = {"message_id": 90, "date": int(time.time()), "chat": {"id": int(CHAT)}, "from": ALI, "text": yanit_metni,
             "entities": [{"type": "text_link", "offset": u16("📎 "), "length": u16("rapor"),
                           "url": "https://docs.google.com/spreadsheets/d/abc123/edit"}]}
    T.isle(mesaj("/khipu Q3 raporu", AYSE, [], yanit))
    d = dosyalar()[0]
    kontrol(d["ad"] == "Google tablo" and d["sutun"] == sutun("Ayşe") and d["aciklama"] == "Q3 raporu",
            f"yanıttaki text_link yanlış kaydedildi: {d}")
    kontrol("→ <b>Ayşe</b>\nQ3 raporu\n🔗" in son_yanit() and "Açıklama yok" not in son_yanit(), f"yanıt: {son_yanit()}")

    # 3) varlık yok: düz arama, sondaki nokta adrese girmez, dolgu ve noktalama atılır
    T.isle(mesaj("/khipu kaydet: Sözleşme taslağı https://example.com/a/b?x=1.", AYSE))
    d = dosyalar()[0]
    kontrol(d["url"] == "https://example.com/a/b?x=1", f"düz aramada adres yanlış: {d['url']}")
    kontrol(d["aciklama"] == "Sözleşme taslağı", f"açıklama temizlenmedi: {d['aciklama']!r}")
    kontrol(d["ad"] == "example.com/a/b", f"başlık: {d['ad']}")

    # 4) birden çok bağlantı, aynısı iki kez yazılsa da bir kez; şemasız url varlığı
    metin = "/khipu https://example.com/x example.com/y https://example.com/x şunu ekle"
    T.isle(mesaj(metin, ALI, [url_varligi(metin, "https://example.com/x"), url_varligi(metin, "example.com/y")]))
    ilk_iki = dosyalar()[:2]
    kontrol(sorted(x["url"] for x in ilk_iki) == ["https://example.com/x", "https://example.com/y"]
            and dosyalar()[2]["url"] != "https://example.com/x", f"çoklu bağlantı yanlış: {[x['url'] for x in dosyalar()[:3]]}")
    kontrol(son_yanit().count("🔗") == 2, f"iki başlık listelenmedi: {son_yanit()}")

    # 5) tehlikeli adres reddedilir, hiçbir şey kaydedilmez
    n = len(dosyalar())
    T.isle(mesaj("/khipu javascript:alert(1)", ALI))
    kontrol(len(dosyalar()) == n and "Dosyayı gönderirken" in son_yanit(), "javascript: metni bağlantı sayıldı")
    T.isle(mesaj("/khipu rapor", ALI, [{"type": "text_link", "offset": 7, "length": 5, "url": "javascript:alert(1)"}]))
    kontrol(len(dosyalar()) == n and "Kaydedilemedi" in son_yanit() and "http" in son_yanit(),
            f"javascript: text_link reddedilmedi: {son_yanit()}")

    # 6) ne dosya ne bağlantı: eski yardım + bağlantı ipucu
    T.isle(mesaj("/khipu bunu yükle", ALI))
    kontrol(son_yanit().startswith("Dosyayı gönderirken") and "/khipu https://" in son_yanit(), f"yardım: {son_yanit()}")

    # 7) dosya önceliklidir; "bunu yükle" dosyada da açıklama sayılmaz
    T.isle({**mesaj("", ALI), "text": None, "caption": f"/khipu bunu yükle {DRIVE}",
            "document": {"file_id": "f1", "file_name": "not.txt", "file_size": 8}})
    d = dosyalar()[0]
    kontrol(d.get("tur") != "baglanti" and d["ad"] == "not.txt", f"ekli dosya varken bağlantı kaydedildi: {d}")
    kontrol(os.path.exists(A.dosya_yolu(d["id"])), "dosya diske yazılmadı")

    # 8) /khipu_ben: argümansız şimdiki sütun, sonra bağla
    T.isle(mesaj("/khipu_ben", YABANCI))
    kontrol("<b>Ortak</b>" in son_yanit() and "seçenekler: Ali, Ayşe, Can" in son_yanit(), f"/khipu_ben: {son_yanit()}")
    T.isle(mesaj("/khipu_ben can", YABANCI))
    kontrol("<b>Can</b>" in son_yanit(), f"/khipu_ben can: {son_yanit()}")
    T.isle(mesaj("/khipu_ben", YABANCI))
    kontrol("Şu an" in son_yanit() and "<b>Can</b>" in son_yanit(), f"bağlandıktan sonra: {son_yanit()}")
    T.isle(mesaj("/khipu https://example.com/z", YABANCI))
    kontrol(dosyalar()[0]["sutun"] == sutun("Can"), "bağlı kişinin bağlantısı sütununa gitmedi")
    T.isle(mesaj("/khipu_ben Yok", YABANCI))
    kontrol(son_yanit().startswith("Kullanım"), f"yanlış ad: {son_yanit()}")
    T.isle(mesaj("/khipu_yardim", ALI))
    kontrol("bağlantı" in son_yanit(), "yardımda bağlantı anlatılmıyor")

    # 9) açıklama temizliği
    for girdi, beklenen in (("bunu yükle", ""), ("şunu ekle", ""), ("kaydet", ""), ("bu linki kaydet", ""),
                            ("Proje klasörü", "Proje klasörü"), ("Sözleşme, bunu kaydet", "Sözleşme"),
                            ("Bu hafta raporu", "Bu hafta raporu"), ("lütfen Khipu'ya ekle: Teklif v2", "Teklif v2")):
        kontrol(T.aciklama_temizle(girdi) == beklenen, f"aciklama_temizle({girdi!r}) = {T.aciklama_temizle(girdi)!r}")

    # 10) sunucu: başlıklar ve denetim
    for url, ad in ((DRIVE, "Drive klasörü"), ("https://drive.google.com/drive/u/0/folders/x", "Drive klasörü"),
                    ("https://drive.google.com/file/d/x/view", "Drive dosyası"),
                    ("https://drive.google.com/open?id=x", "Drive dosyası"),
                    ("https://docs.google.com/document/d/x/edit", "Google doküman"),
                    ("https://docs.google.com/presentation/d/x", "Google sunu"),
                    ("https://www.example.com/", "example.com"), ("http://example.com/%C3%BC/a/b/c", "example.com/ü/a")):
        kontrol(A.baglanti_basligi(url) == ad, f"başlık {url} -> {A.baglanti_basligi(url)}")
    for kotu in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "ftp://example.com", "data:text/html,x", "https://",
                 "https://example.com/\nx", "https://exa​mple.com", "https://example.com/a b",
                 "https://example.com/" + "a" * 2000, "//example.com", "https://example.com:99999/"):
        try:
            A.url_denetle(kotu)
            basarisiz.append(f"kötü adres kabul edildi: {kotu[:40]!r}")
        except A.Hata:
            pass
    kontrol(A.url_denetle(" https://example.com/ü ") == "https://example.com/ü", "Türkçe harfli adres reddedildi")

    # 11) bağlantı çöpe, çöp kutusu süresi, geri al, cope taşması: diskte dosya aranmaz
    with A.kilit:
        d = A.baglanti_kaydet("https://example.com/cop", "Ali", "Çöp denemesi")
        A.islem({"tip": "dosya_sil", "id": d["id"]})
        A.islem({"tip": "geri_al"})
        kontrol(any(x["id"] == d["id"] for x in dosyalar()), "silinen bağlantı geri alınamadı")
        A.islem({"tip": "dosya_tasi", "id": d["id"], "sutun": "cop"})
        d["kutu_zaman"] = A.simdi() - (A.COP_GUN + 1) * 86400
        kontrol(A.cop_kutusu_temizle() and not any(x["id"] == d["id"] for x in dosyalar()), "süresi dolan bağlantı kalkmadı")
        e = A.baglanti_kaydet("https://example.com/tasma", "Ali", "")
        A.islem({"tip": "dosya_sil", "id": e["id"]})
        for _ in range(A.COP_MAX + 1):
            A.cope({"tur": "cizim", "tahta": "gorev", "cizimler": []})
        metin = A.metin_ozet()
        kontrol(DRIVE in metin and "bağlantı" in metin, "/api/metin bağlantıyı adresiyle yazmıyor")
except Exception:
    import traceback
    basarisiz.append("test yarıda kaldı:\n" + traceback.format_exc())
finally:
    shutil.rmtree(VERI, ignore_errors=True)

print("Sorundaki mesajın yanıtı:\n" + ornek_yanit if "ornek_yanit" in dir() else "")
if basarisiz:
    print(f"\n{len(basarisiz)} hata:")
    for b in basarisiz:
        print(" -", b)
    sys.exit(1)
print("\nTelegram bağlantı testi: hepsi geçti.")
