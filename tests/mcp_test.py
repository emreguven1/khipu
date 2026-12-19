#!/usr/bin/env python3
"""khipu_mcp.py ve değişiklik günlüğü ucundan uca testi."""
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)


def bos_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    port = bos_port()
    veri = tempfile.mkdtemp(prefix="khipu-mcp-test-")
    media_dir = tempfile.mkdtemp(prefix="khipu-media-test-")
    env = dict(os.environ, PANO_VERI=veri, PANO_PORT=str(port), PANO_ADRES="127.0.0.1",
               PYTHONUTF8="1", KHIPU_KISILER="Ali,Ayşe,Can", KHIPU_EKIP="TEST", TELEGRAM_CHAT_ID="",
               KHIPU_ODA_BEKLE="0", KHIPU_IP_AD="127.0.0.1=Ayşe")
    sv = subprocess.Popen([sys.executable, "-u", os.path.join(KOK, "app.py")], cwd=KOK, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mcp = None
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/saglik", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Khipu test sunucusu açılmadı")

        menv = dict(os.environ, KHIPU_URL=f"http://127.0.0.1:{port}", KHIPU_AJAN="Hermes",
                    KHIPU_MEDIA_DIR=media_dir, PYTHONUTF8="1")
        mcp = subprocess.Popen([sys.executable, "-u", os.path.join(KOK, "khipu_mcp.py")],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", env=menv)

        def rpc(mid, method, params=None):
            req = {"jsonrpc": "2.0", "id": mid, "method": method}
            if params is not None:
                req["params"] = params
            mcp.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            mcp.stdin.flush()
            return json.loads(mcp.stdout.readline())

        r = rpc(1, "initialize", {"protocolVersion": "2024-11-05"})
        assert r["result"]["serverInfo"]["name"] == "khipu-mcp", r

        r = rpc(2, "tools/list")
        adlar = {t["name"] for t in r["result"]["tools"]}
        beklenen = {
            "khipu_oku", "khipu_degisiklikler", "khipu_kart_ekle", "khipu_kart_tasi",
            "khipu_serit_yaz", "khipu_baglanti_ekle", "khipu_dosya_yukle",
            "khipu_dosya_indir", "khipu_ek_yukle", "khipu_karalama_gorsel",
            "khipu_oda_oku", "khipu_oda_yaz", "khipu_oda_ek_indir",
        }
        assert adlar == beklenen, adlar

        def durum_al():
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/durum", timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        def post_ham(yol, govde):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{yol}",
                data=json.dumps(govde, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode("utf-8"))

        # Sütunsuz kart ekle -> ayrı Ajanlar havuzu ("ajanlar") + şerit, sutunlar'a Ajanlar eklenmemeli
        r = rpc(3, "tools/call", {"name": "khipu_kart_ekle", "arguments": {"metin": "Toplantı özeti hazırla"}})
        assert not r["result"]["isError"], r
        txt = r["result"]["content"][0]["text"]
        assert "Ajanlar" in txt and "Ajan şeridine not düştü" in txt, txt
        dur = durum_al()
        gorev_sutun_adlari = [s["ad"] for s in dur["tahtalar"]["gorev"]["sutunlar"]]
        dosya_sutun_adlari = [s["ad"] for s in dur["tahtalar"]["dosya"]["sutunlar"]]
        assert "Ajanlar" not in gorev_sutun_adlari, gorev_sutun_adlari
        assert "Ajanlar" not in dosya_sutun_adlari, dosya_sutun_adlari
        ajan_kart = next(k for k in dur["tahtalar"]["gorev"]["kartlar"] if k["metin"] == "Toplantı özeti hazırla")
        assert ajan_kart["sutun"] == "ajanlar", ajan_kart
        assert not ajan_kart.get("sahip"), ajan_kart

        # Ajan kartı ekibin Askıda/Bitti/Vazgeçtik kutularına eklenemez ve taşınamaz
        r_alt_ekle = rpc(31, "tools/call", {"name": "khipu_kart_ekle", "arguments": {"metin": "Askıya eklenmemeli", "sutun": "Askıda"}})
        assert r_alt_ekle["result"]["isError"], r_alt_ekle
        for yasak_hedef in ("Askıda", "Vazgeçtik"):
            r_yasak = rpc(32, "tools/call", {"name": "khipu_kart_tasi", "arguments": {"id": ajan_kart["id"], "sutun": yasak_hedef}})
            assert r_yasak["result"]["isError"], f"{yasak_hedef} engellenmedi: {r_yasak}"
        for alt_id in ("askida", "bitti", "vazgectik"):
            kod_kt, _ = post_ham("/api/islem", {"tip": "kart_tasi", "tahta": "gorev", "id": ajan_kart["id"], "sutun": alt_id})
            assert kod_kt == 400, f"kart_tasi ajanlar -> {alt_id} 400 dönmeliydi: {kod_kt}"
        for t_ad in ("gorev", "dosya"):
            kod_se, _ = post_ham("/api/islem", {"tip": "sutun_ekle", "tahta": t_ad, "ad": "Ajanlar"})
            assert kod_se == 400, f"sutun_ekle({t_ad}, Ajanlar) 400 dönmeliydi: {kod_se}"

        # Ajanlar havuzundaki kart Bitti'ye taşınırsa üstü çizilir, Ajanlar havuzunda kalır
        r_bit = rpc(33, "tools/call", {"name": "khipu_kart_tasi", "arguments": {"id": ajan_kart["id"], "sutun": "Bitti"}})
        assert not r_bit["result"]["isError"], r_bit
        dur = durum_al()
        ajan_kart_son = next(k for k in dur["tahtalar"]["gorev"]["kartlar"] if k["id"] == ajan_kart["id"])
        assert ajan_kart_son["sutun"] == "ajanlar" and ajan_kart_son["cizili"] is True, ajan_kart_son
        assert not any(k["sutun"] == "bitti" for k in dur["tahtalar"]["gorev"]["kartlar"]), dur["tahtalar"]["gorev"]["kartlar"]

        # İnsan kartı: Ali -> Askıda -> Bitti taşımasında sahip == "Ali" korunmalı ve /api/metin'de (kimden: Ali) görünmeli
        ali_sutun = next(s for s in dur["tahtalar"]["gorev"]["sutunlar"] if s["ad"] == "Ali")
        kod_hk, hk_res = post_ham("/api/islem", {"tip": "kart_ekle", "tahta": "gorev", "sutun": ali_sutun["id"], "metin": "Bütçe tablosu"})
        assert kod_hk == 200, (kod_hk, hk_res)
        hk_id = hk_res["id"]
        kod_t1, _ = post_ham("/api/islem", {"tip": "kart_tasi", "tahta": "gorev", "id": hk_id, "sutun": "askida"})
        assert kod_t1 == 200, kod_t1
        dur = durum_al()
        hk_ask = next(k for k in dur["tahtalar"]["gorev"]["kartlar"] if k["id"] == hk_id)
        assert hk_ask["sutun"] == "askida" and hk_ask.get("sahip") == "Ali", hk_ask
        kod_t2, _ = post_ham("/api/islem", {"tip": "kart_tasi", "tahta": "gorev", "id": hk_id, "sutun": "bitti"})
        assert kod_t2 == 200, kod_t2
        dur = durum_al()
        hk_bit = next(k for k in dur["tahtalar"]["gorev"]["kartlar"] if k["id"] == hk_id)
        assert hk_bit["sutun"] == "bitti" and hk_bit.get("sahip") == "Ali", hk_bit

        # Kişi sütununa kart ekle (ajan aracılığıyla)
        r = rpc(4, "tools/call", {"name": "khipu_kart_ekle", "arguments": {"metin": "Teklifi incele 28 aralık", "sutun": "Ali"}})
        assert not r["result"]["isError"] and "→ Ali." in r["result"]["content"][0]["text"], r

        # Oku: hem kart hem şerit hem [id:...] hem (kimden: Ali) görünmeli
        r = rpc(5, "tools/call", {"name": "khipu_oku", "arguments": {}})
        metin = r["result"]["content"][0]["text"]
        assert "Toplantı özeti hazırla" in metin and "### Ajanlar" in metin and "[id:" in metin, metin
        assert "(kimden: Ali)" in metin, metin

        # Taşı: metinle ara -> Askıda (Ali'den geldiği için sahip korunur) -> sütunsuz Ajanlar + şerit
        r = rpc(6, "tools/call", {"name": "khipu_kart_tasi", "arguments": {"ara": "Teklifi incele", "sutun": "Askıda"}})
        assert not r["result"]["isError"] and "Ali → Askıda" in r["result"]["content"][0]["text"], r
        r = rpc(7, "tools/call", {"name": "khipu_kart_tasi", "arguments": {"ara": "Teklifi incele"}})
        assert not r["result"]["isError"] and "Askıda → Ajanlar" in r["result"]["content"][0]["text"], r

        # Şerit + Bağlantı (sütunsuz -> ayrı "ajanlar" havuzu)
        r = rpc(8, "tools/call", {"name": "khipu_serit_yaz", "arguments": {"metin": "Günlük kontrol tamam", "seviye": "bilgi"}})
        assert not r["result"]["isError"], r
        r = rpc(9, "tools/call", {"name": "khipu_baglanti_ekle", "arguments": {"url": "https://example.com/rapor", "aciklama": "Araştırma"}})
        assert not r["result"]["isError"] and "example.com/rapor" in r["result"]["content"][0]["text"], r
        bag_id = r["result"]["content"][0]["text"].split("[id:")[1].split("]")[0]

        # Dosya yükle (sütunsuz -> "ajanlar" havuzu; telegrama_gonder=true -> MEDIA: satırı) + geri indir/oku
        r = rpc(10, "tools/call", {"name": "khipu_dosya_yukle", "arguments": {
            "ad": "toplanti_notu.md",
            "icerik": "# Toplantı Notu\n- Karar 1: Test başarılı\n",
            "aciklama": "Toplantı özeti",
            "telegrama_gonder": True,
        }})
        assert not r["result"]["isError"], r
        up_txt = r["result"]["content"][0]["text"]
        assert "MEDIA:" in up_txt and "toplanti_notu.md" in up_txt, up_txt
        did = up_txt.split("[id:")[1].split("]")[0]

        dur = durum_al()
        assert "Ajanlar" not in [s["ad"] for s in dur["tahtalar"]["dosya"]["sutunlar"]]
        bag_rec = next(d for d in dur["tahtalar"]["dosya"]["dosyalar"] if d["id"] == bag_id)
        dos_rec = next(d for d in dur["tahtalar"]["dosya"]["dosyalar"] if d["id"] == did)
        assert bag_rec["sutun"] == "ajanlar", bag_rec
        assert dos_rec["sutun"] == "ajanlar", dos_rec

        # Ajan dosyasını Arşiv'e taşı -> geri al ("geri") -> Çöp'e taşı -> geri_al -> kalıcı sil -> geri_al: "ajanlar" korunmalı
        assert post_ham("/api/islem", {"tip": "dosya_tasi", "id": did, "sutun": "arsiv"})[0] == 200
        assert post_ham("/api/islem", {"tip": "dosya_tasi", "id": did, "sutun": "geri"})[0] == 200
        dur = durum_al()
        assert next(d for d in dur["tahtalar"]["dosya"]["dosyalar"] if d["id"] == did)["sutun"] == "ajanlar"
        assert post_ham("/api/islem", {"tip": "dosya_tasi", "id": did, "sutun": "cop"})[0] == 200
        assert post_ham("/api/islem", {"tip": "geri_al"})[0] == 200
        dur = durum_al()
        assert next(d for d in dur["tahtalar"]["dosya"]["dosyalar"] if d["id"] == did)["sutun"] == "ajanlar"
        assert post_ham("/api/islem", {"tip": "dosya_sil", "id": did})[0] == 200
        assert post_ham("/api/islem", {"tip": "geri_al"})[0] == 200
        dur = durum_al()
        assert next(d for d in dur["tahtalar"]["dosya"]["dosyalar"] if d["id"] == did)["sutun"] == "ajanlar"

        # Ajan kartı sil -> geri_al: "ajanlar" havuzu korunmalı
        assert post_ham("/api/islem", {"tip": "kart_sil", "tahta": "gorev", "id": ajan_kart["id"]})[0] == 200
        assert post_ham("/api/islem", {"tip": "geri_al"})[0] == 200
        dur = durum_al()
        assert next(k for k in dur["tahtalar"]["gorev"]["kartlar"] if k["id"] == ajan_kart["id"])["sutun"] == "ajanlar"

        # Sütun adı değişince sütundaki kartların sahip alanı güncellenmeli; Ajanlar adına yeniden adlandırma reddedilmeli
        can_sutun = next(s for s in dur["tahtalar"]["gorev"]["sutunlar"] if s["ad"] == "Can")
        kod_ck, ck_res = post_ham("/api/islem", {"tip": "kart_ekle", "tahta": "gorev", "sutun": can_sutun["id"], "metin": "Can kartı"})
        assert kod_ck == 200, (kod_ck, ck_res)
        assert post_ham("/api/islem", {"tip": "sutun_adi", "tahta": "gorev", "id": can_sutun["id"], "ad": "Ajanlar"})[0] == 400
        assert post_ham("/api/islem", {"tip": "sutun_adi", "tahta": "gorev", "id": can_sutun["id"], "ad": "Caner"})[0] == 200
        dur = durum_al()
        assert next(k for k in dur["tahtalar"]["gorev"]["kartlar"] if k["id"] == ck_res["id"]).get("sahip") == "Caner"
        assert post_ham("/api/islem", {"tip": "sutun_adi", "tahta": "gorev", "id": can_sutun["id"], "ad": "Can"})[0] == 200

        r = rpc(11, "tools/call", {"name": "khipu_dosya_indir", "arguments": {"id": did}})
        assert not r["result"]["isError"], r
        dl_txt = r["result"]["content"][0]["text"]
        assert "Karar 1: Test başarılı" in dl_txt and "MEDIA:" in dl_txt, dl_txt

        # Yerel ek yükle: sütun verilince Ali sütununa, sütunsuz olunca "ajanlar" havuzuna, izinli dizin dışı red
        ek_dosya = pathlib.Path(media_dir) / "telegram_eki.txt"
        ek_dosya.write_text("Telegram'dan gelen örnek ek", encoding="utf-8")
        r = rpc(12, "tools/call", {"name": "khipu_ek_yukle", "arguments": {
            "yol": str(ek_dosya), "aciklama": "TG test eki", "sutun": "Ali",
        }})
        assert not r["result"]["isError"] and "telegram_eki.txt" in r["result"]["content"][0]["text"], r
        ek_ali_id = r["result"]["content"][0]["text"].split("[id:")[1].split("]")[0]
        r_ek_aj = rpc(120, "tools/call", {"name": "khipu_ek_yukle", "arguments": {
            "yol": str(ek_dosya), "aciklama": "Ajan havuzu eki",
        }})
        assert not r_ek_aj["result"]["isError"], r_ek_aj
        ek_aj_id = r_ek_aj["result"]["content"][0]["text"].split("[id:")[1].split("]")[0]
        dur = durum_al()
        dosya_ali_id = next(s["id"] for s in dur["tahtalar"]["dosya"]["sutunlar"] if s["ad"] == "Ali")
        assert next(d for d in dur["tahtalar"]["dosya"]["dosyalar"] if d["id"] == ek_ali_id)["sutun"] == dosya_ali_id
        assert next(d for d in dur["tahtalar"]["dosya"]["dosyalar"] if d["id"] == ek_aj_id)["sutun"] == "ajanlar"
        r = rpc(13, "tools/call", {"name": "khipu_ek_yukle", "arguments": {"yol": os.path.join(KOK, "app.py")}})
        assert r["result"]["isError"], f"izinli dizin dışı kabul edildi: {r}"

        # Karalamaya görsel ekle (geçerli 200x100 PNG kabul, metin dosyası red)
        import struct, zlib
        def sahte_png(w, h):
            def parca(tur, veri):
                return struct.pack(">I", len(veri)) + tur + veri + struct.pack(">I", zlib.crc32(tur + veri) & 0xFFFFFFFF)
            ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
            ham = b"".join(b"\x00" + b"\xfa\xf9\xf6" * w for _ in range(h))
            return b"\x89PNG\r\n\x1a\n" + parca(b"IHDR", ihdr) + parca(b"IDAT", zlib.compress(ham)) + parca(b"IEND", b"")

        ornek_png = pathlib.Path(media_dir) / "sema.png"
        ornek_png.write_bytes(sahte_png(400, 200))
        r = rpc(130, "tools/call", {"name": "khipu_karalama_gorsel", "arguments": {
            "yol": str(ornek_png), "metin": "Mimari taslak", "genislik": 400,
        }})
        assert not r["result"]["isError"], r
        g_txt = r["result"]["content"][0]["text"]
        assert "400×200" in g_txt and "görsel:" in g_txt, g_txt
        gid = g_txt.split("görsel:")[1].split("]")[0]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tuval/gorsel/{gid}", timeout=5) as resp:
            assert resp.headers.get("Content-Type") == "image/png"
            assert resp.read()[:8] == b"\x89PNG\r\n\x1a\n"

        # Metin dosyası görsel olarak reddedilmeli
        r = rpc(131, "tools/call", {"name": "khipu_karalama_gorsel", "arguments": {"yol": str(ek_dosya)}})
        assert r["result"]["isError"], r

        # /api/metin çıktısında karalamadaki görsel görünmeli
        r = rpc(132, "tools/call", {"name": "khipu_oku", "arguments": {}})
        assert "[görsel] Mimari taslak" in r["result"]["content"][0]["text"], r["result"]["content"][0]["text"]

        # Arka plan değişiklik günlüğü: tüm işlemler kaydedilmiş olmalı + diskte olaylar.jsonl kalıcı olmalı
        r = rpc(14, "tools/call", {"name": "khipu_degisiklikler", "arguments": {"son_saat": 1}})
        assert not r["result"]["isError"], r
        log_txt = r["result"]["content"][0]["text"]
        assert "Toplantı özeti hazırla" in log_txt, log_txt
        assert "Ali → Askıda" in log_txt, log_txt
        assert "toplanti_notu.md" in log_txt, log_txt
        assert "telegram_eki.txt" in log_txt, log_txt
        assert os.path.exists(os.path.join(veri, "olaylar.jsonl")), "olaylar.jsonl oluşmadı"

        # Oda: mesaj yazma, tekrar engeli, son_id delta okuma, 6-tur kota sınırı, insan sıfırlaması, duraklatma ve karta çevirme
        def islem_post(govde):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/islem",
                data=json.dumps(govde, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        r = rpc(15, "tools/call", {"name": "khipu_oda_yaz", "arguments": {
            "metin": "API şeması hazır, inceleyebilir misin?",
            "kime": "Ali-Ajan",
            "etiket": "soru",
        }})
        assert not r["result"]["isError"], r
        oda_txt = r["result"]["content"][0]["text"]
        assert "kalan ajan turu: 5" in oda_txt, oda_txt
        oid1 = oda_txt.split("[id:")[1].split("]")[0]

        # Tekrar engeli
        r = rpc(16, "tools/call", {"name": "khipu_oda_yaz", "arguments": {
            "metin": "API şeması hazır, inceleyebilir misin?",
            "kime": "Ali-Ajan",
        }})
        assert r["result"]["isError"] and "tekrar" in r["result"]["content"][0]["text"].lower(), r

        # Okuma + delta imleci (son_id)
        r = rpc(17, "tools/call", {"name": "khipu_oda_oku", "arguments": {"kime": "Ali-Ajan"}})
        assert not r["result"]["isError"] and "API şeması hazır" in r["result"]["content"][0]["text"], r
        r = rpc(18, "tools/call", {"name": "khipu_oda_oku", "arguments": {"son_id": oid1}})
        assert not r["result"]["isError"] and "Yeni mesaj yok" in r["result"]["content"][0]["text"], r

        # Üst üste 6 ajan turu sınırı: 5 mesaj daha -> 6/6, 7. mesaj reddedilmeli
        for idx in range(2, 7):
            r = rpc(18 + idx, "tools/call", {"name": "khipu_oda_yaz", "arguments": {"metin": f"Ajan turu #{idx}"}})
            assert not r["result"]["isError"], f"Tur {idx} beklenmedik hata: {r}"
        r = rpc(25, "tools/call", {"name": "khipu_oda_yaz", "arguments": {"metin": "7. tur engellenmeli"}})
        assert r["result"]["isError"] and "kota" in r["result"]["content"][0]["text"].lower(), r

        # İnsan mesajı IP'den otomatik ad (127.0.0.1=Ayşe) + @Hermes inline çıkarımı + sayacı sıfırlama
        kim_res = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/kim", timeout=5).read().decode("utf-8"))
        assert kim_res == {"ad": "Ayşe", "tanindi": True}, kim_res
        insan_res = islem_post({"tip": "oda_yaz", "tur": "insan", "metin": "@Hermes devam edebilirsiniz", "etiket": "karar"})
        assert insan_res.get("ajan_zincir") == 0, insan_res
        r = rpc(26, "tools/call", {"name": "khipu_oda_oku", "arguments": {"kime": "@Hermes"}})
        assert not r["result"]["isError"] and "Ayşe" in r["result"]["content"][0]["text"], r
        r = rpc(27, "tools/call", {"name": "khipu_oda_yaz", "arguments": {"metin": "Sayaç sıfırlandı, devam ediyorum", "yanit": oid1}})
        assert not r["result"]["isError"] and "kalan ajan turu: 5" in r["result"]["content"][0]["text"], r

        # Manuel duraklatma ajanları kesmeli, devam ettir açmalı
        islem_post({"tip": "oda_duraklat", "duraklatildi": True})
        r = rpc(28, "tools/call", {"name": "khipu_oda_yaz", "arguments": {"metin": "Duraklatılmışken gitmemeli"}})
        assert r["result"]["isError"] and "duraklatıldı" in r["result"]["content"][0]["text"].lower(), r
        islem_post({"tip": "oda_duraklat", "duraklatildi": False})
        r = rpc(29, "tools/call", {"name": "khipu_oda_yaz", "arguments": {"metin": "Tekrar aktif"}})
        assert not r["result"]["isError"], r

        # Oda mesajını karta çevir -> Ajanlar havuzuna ("ajanlar") kart düşmeli, sutunlar'a Ajanlar eklenmemeli
        kart_res = islem_post({"tip": "oda_karta_cevir", "id": oid1})
        assert kart_res.get("sutun_ad") == "Ajanlar", kart_res
        dur_son = durum_al()
        assert "Ajanlar" not in [s["ad"] for s in dur_son["tahtalar"]["gorev"]["sutunlar"]]
        oda_kart = next(k for k in dur_son["tahtalar"]["gorev"]["kartlar"] if k["id"] == kart_res["id"])
        assert oda_kart["sutun"] == "ajanlar", oda_kart

        # /api/metin özeti + oda.jsonl kalıcılığı
        r = rpc(30, "tools/call", {"name": "khipu_oku", "arguments": {}})
        metin_son = r["result"]["content"][0]["text"]
        assert "## Oda" in metin_son and "Tekrar aktif" in metin_son, metin_son
        assert os.path.exists(os.path.join(veri, "oda.jsonl")), "oda.jsonl oluşmadı"

        # Eski pano.json göçü (gocur) testi
        test_gocur_ajan_havuzu()

        print("MCP + değişiklik günlüğü + Oda + Ajan havuzu testi: hepsi geçti.")
    finally:
        if mcp:
            mcp.terminate()
            mcp.wait(5)
        sv.terminate()
        sv.wait(5)
        shutil.rmtree(veri, ignore_errors=True)
        shutil.rmtree(media_dir, ignore_errors=True)


def test_gocur_ajan_havuzu():
    gecici = tempfile.mkdtemp(prefix="khipu-goc-test-")
    eski_veri = os.environ.get("PANO_VERI")
    os.environ["PANO_VERI"] = gecici
    try:
        import app as A
        eski = {
            "surum": 5,
            "gocler": ["ortak"],
            "tahtalar": {
                "gorev": {
                    "ad": "Kim ne yapıyor",
                    "kartli": True,
                    "sutunlar": [
                        {"id": "s_ali", "ad": "Ali"},
                        {"id": "s_ortak", "ad": "Ortak"},
                        {"id": "s_ajan", "ad": "Ajanlar"},
                    ],
                    "kartlar": [
                        {"id": "k_insan", "metin": "İnsan görevi", "sutun": "s_ali", "cizili": False, "zaman": 1},
                        {"id": "k_ajan_sut", "metin": "Eski sütun ajan görevi", "sutun": "s_ajan", "kaynak": "Hermes", "cizili": False, "zaman": 2},
                        {"id": "k_ajan_bit", "metin": "Eski bitti ajan görevi", "sutun": "bitti", "kaynak": "Hermes", "cizili": False, "kapanis": 99, "zaman": 3},
                        {"id": "k_ajan_ask", "metin": "Eski askıda ajan görevi", "sutun": "askida", "kaynak": "Hermes", "cizili": False, "zaman": 4},
                        {"id": "k_insan_bit", "metin": "İnsan bitti görevi", "sutun": "bitti", "sahip": "Ali", "kaynak": "Hermes", "cizili": False, "kapanis": 100, "zaman": 5},
                    ],
                    "cizimler": [],
                },
                "hedef": {
                    "ad": "Ortak hedefler",
                    "kartli": True,
                    "sutunlar": [{"id": "h1", "ad": "Hedefler"}],
                    "kartlar": [],
                    "cizimler": [],
                },
                "karalama": {"ad": "Karalama", "kartli": False, "sutunlar": [], "kartlar": [], "cizimler": []},
                "dosya": {
                    "ad": "Dosyalar",
                    "kartli": False,
                    "dosyali": True,
                    "sutunlar": [
                        {"id": "d_ali", "ad": "Ali"},
                        {"id": "d_ajan", "ad": "Ajanlar"},
                    ],
                    "kartlar": [],
                    "cizimler": [],
                    "dosyalar": [
                        {"id": "f1", "ad": "rapor.md", "boyut": 10, "aciklama": "", "kim": "Hermes", "sutun": "d_ajan", "zaman": 1},
                        {"id": "f2", "ad": "arsiv.md", "boyut": 10, "aciklama": "", "kim": "Hermes", "sutun": "arsiv", "onceki": "d_ajan", "zaman": 2},
                        {"id": "f3", "ad": "ali.md", "boyut": 10, "aciklama": "", "kim": "Ali", "sutun": "d_ali", "zaman": 3},
                    ],
                },
            },
            "serit": [],
            "arsiv": [],
            "cop": [],
        }
        # İki kez çalıştır (idempotent olmalı)
        d = A.gocur(eski)
        d = A.gocur(d)
        g = d["tahtalar"]["gorev"]
        ds = d["tahtalar"]["dosya"]
        assert [s["ad"] for s in g["sutunlar"]] == ["Ali", "Ortak"], g["sutunlar"]
        assert [s["ad"] for s in ds["sutunlar"]] == ["Ali"], ds["sutunlar"]
        kmap = {k["id"]: k for k in g["kartlar"]}
        assert kmap["k_insan"]["sutun"] == "s_ali" and kmap["k_insan"]["sahip"] == "Ali", kmap["k_insan"]
        assert kmap["k_ajan_sut"]["sutun"] == "ajanlar" and not kmap["k_ajan_sut"].get("sahip"), kmap["k_ajan_sut"]
        assert kmap["k_ajan_bit"]["sutun"] == "ajanlar" and kmap["k_ajan_bit"]["cizili"] is True and "kapanis" not in kmap["k_ajan_bit"], kmap["k_ajan_bit"]
        assert kmap["k_ajan_ask"]["sutun"] == "ajanlar", kmap["k_ajan_ask"]
        assert kmap["k_insan_bit"]["sutun"] == "bitti" and kmap["k_insan_bit"]["sahip"] == "Ali", kmap["k_insan_bit"]
        fmap = {f["id"]: f for f in ds["dosyalar"]}
        assert fmap["f1"]["sutun"] == "ajanlar", fmap["f1"]
        assert fmap["f2"]["sutun"] == "arsiv" and fmap["f2"]["onceki"] == "ajanlar", fmap["f2"]
        assert fmap["f3"]["sutun"] == "d_ali", fmap["f3"]
    finally:
        if eski_veri is None:
            os.environ.pop("PANO_VERI", None)
        else:
            os.environ["PANO_VERI"] = eski_veri
        shutil.rmtree(gecici, ignore_errors=True)


if __name__ == "__main__":
    main()
