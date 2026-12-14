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
import urllib.request

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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
            "khipu_oda_oku", "khipu_oda_yaz",
        }
        assert adlar == beklenen, adlar

        # Sütunsuz kart ekle -> Ajanlar + şerit
        r = rpc(3, "tools/call", {"name": "khipu_kart_ekle", "arguments": {"metin": "Toplantı özeti hazırla"}})
        assert not r["result"]["isError"], r
        txt = r["result"]["content"][0]["text"]
        assert "Ajanlar" in txt and "Ajan şeridine not düştü" in txt, txt

        # Kişi sütununa kart ekle
        r = rpc(4, "tools/call", {"name": "khipu_kart_ekle", "arguments": {"metin": "Teklifi incele 28 aralık", "sutun": "Ali"}})
        assert not r["result"]["isError"] and "→ Ali." in r["result"]["content"][0]["text"], r

        # Oku: hem kart hem şerit hem [id:...] görünmeli
        r = rpc(5, "tools/call", {"name": "khipu_oku", "arguments": {}})
        metin = r["result"]["content"][0]["text"]
        assert "Toplantı özeti hazırla" in metin and "### Ajanlar" in metin and "[id:" in metin, metin

        # Taşı: metinle ara -> Askıda -> sütunsuz Ajanlar + şerit
        r = rpc(6, "tools/call", {"name": "khipu_kart_tasi", "arguments": {"ara": "Teklifi incele", "sutun": "Askıda"}})
        assert not r["result"]["isError"] and "Ali → Askıda" in r["result"]["content"][0]["text"], r
        r = rpc(7, "tools/call", {"name": "khipu_kart_tasi", "arguments": {"ara": "Teklifi incele"}})
        assert not r["result"]["isError"] and "Askıda → Ajanlar" in r["result"]["content"][0]["text"], r

        # Şerit + Bağlantı
        r = rpc(8, "tools/call", {"name": "khipu_serit_yaz", "arguments": {"metin": "Günlük kontrol tamam", "seviye": "bilgi"}})
        assert not r["result"]["isError"], r
        r = rpc(9, "tools/call", {"name": "khipu_baglanti_ekle", "arguments": {"url": "https://example.com/rapor", "aciklama": "Araştırma"}})
        assert not r["result"]["isError"] and "example.com/rapor" in r["result"]["content"][0]["text"], r

        # Dosya yükle (telegrama_gonder=true -> MEDIA: satırı) + geri indir/oku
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

        r = rpc(11, "tools/call", {"name": "khipu_dosya_indir", "arguments": {"id": did}})
        assert not r["result"]["isError"], r
        dl_txt = r["result"]["content"][0]["text"]
        assert "Karar 1: Test başarılı" in dl_txt and "MEDIA:" in dl_txt, dl_txt

        # Yerel ek yükle: izinli dizinden çalışmalı, dışarıdan reddedilmeli
        ek_dosya = pathlib.Path(media_dir) / "telegram_eki.txt"
        ek_dosya.write_text("Telegram'dan gelen örnek ek", encoding="utf-8")
        r = rpc(12, "tools/call", {"name": "khipu_ek_yukle", "arguments": {
            "yol": str(ek_dosya), "aciklama": "TG test eki", "sutun": "Ali",
        }})
        assert not r["result"]["isError"] and "telegram_eki.txt" in r["result"]["content"][0]["text"], r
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

        # Oda mesajını karta çevir -> Ajanlar sütununa kart düşmeli
        kart_res = islem_post({"tip": "oda_karta_cevir", "id": oid1})
        assert kart_res.get("sutun_ad") == "Ajanlar", kart_res

        # /api/metin özeti + oda.jsonl kalıcılığı
        r = rpc(30, "tools/call", {"name": "khipu_oku", "arguments": {}})
        metin_son = r["result"]["content"][0]["text"]
        assert "## Oda" in metin_son and "Tekrar aktif" in metin_son, metin_son
        assert os.path.exists(os.path.join(veri, "oda.jsonl")), "oda.jsonl oluşmadı"

        print("MCP + değişiklik günlüğü + Oda testi: hepsi geçti.")
    finally:
        if mcp:
            mcp.terminate()
            mcp.wait(5)
        sv.terminate()
        sv.wait(5)
        shutil.rmtree(veri, ignore_errors=True)
        shutil.rmtree(media_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
