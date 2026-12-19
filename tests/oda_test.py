#!/usr/bin/env python3
"""Khipu Oda: dinamik IP tanıma, çevrimiçi varlık, çoklu @etiket ve canlı ajan köprüsü testleri."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
import khipu_oda_kopru


def bos_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def sunucu_baslat(veri, port, **ek_env):
    env = {
        **os.environ,
        "PANO_VERI": veri,
        "PANO_PORT": str(port),
        "PANO_ADRES": "127.0.0.1",
        "KHIPU_KISILER": "Ali,Ayşe,Can",
        "KHIPU_ODA_BEKLE": "0",
        "KHIPU_AJANLAR": "Hermes,Ali-Ajan,Ayşe-Ajan",
        **ek_env,
    }
    p = subprocess.Popen([sys.executable, os.path.join(KOK, "app.py")], env=env)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/saglik", timeout=1)
            return p
        except Exception:
            time.sleep(0.1)
    p.kill()
    raise RuntimeError("Khipu sunucusu başlamadı")


def http_json(port, yol, govde=None):
    data = json.dumps(govde, ensure_ascii=False).encode("utf-8") if govde is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(f"http://127.0.0.1:{port}{yol}", data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def test_ip_tanima_ve_oda_kim_ata():
    with tempfile.TemporaryDirectory() as veri:
        port = bos_port()
        p = sunucu_baslat(veri, port, KHIPU_IP_AD="")
        try:
            # Başlangıçta IP tanınmıyor
            kim = http_json(port, "/api/kim")
            assert kim == {"ad": "Ekip", "tanindi": False}, kim
            detay = http_json(port, "/api/kim?detay=1")
            assert detay["ip"] == "127.0.0.1" and not detay["tanindi"], detay
            assert any(t["ip"] == "127.0.0.1" for t in detay["taninmayanlar"]), detay

            # Tanınmadan mesaj at -> Ekip
            r1 = http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "Selam arkadaşlar"})
            oda = http_json(port, "/api/oda")
            assert oda["mesajlar"][0]["kim"] == "Ekip", oda

            # Mevcut "Ekip" mesajını Ayşe'ye ata
            http_json(port, "/api/islem", {"tip": "oda_kim_ata", "id": r1["id"], "kim": "Ayşe"})
            oda2 = http_json(port, "/api/oda")
            assert oda2["mesajlar"][0]["kim"] == "Ayşe", oda2

            # Kendi IP'mizi ve örnek bir RFC6598/CGNAT test IP'sini tanıt
            r_ip = http_json(port, "/api/islem", {"tip": "ip_tanit", "ad": "Ayşe"})
            assert r_ip["tanindi"] is True and r_ip["ad"] == "Ayşe" and r_ip["ip"] == "127.0.0.1", r_ip
            http_json(port, "/api/islem", {"tip": "ip_tanit", "ip": "100.64.0.10", "ad": "Can"})

            kim2 = http_json(port, "/api/kim")
            assert kim2 == {"ad": "Ayşe", "tanindi": True}, kim2

            # Yeni mesaj otomatik Ayşe adıyla gider
            http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "Şimdi tanındım"})
            oda3 = http_json(port, "/api/oda")
            assert oda3["mesajlar"][-1]["kim"] == "Ayşe", oda3
            time.sleep(1.3)  # Windows'ta terminate() SIGTERM çalıştırmaz; kaydedici 1 sn sonra diske yazar
        finally:
            p.terminate()
            p.wait(timeout=5)

        # Yeniden başlatınca hem pano.json IP haritası hem oda.jsonl gönderen düzeltmesi kalıcı olmalı
        port2 = bos_port()
        p2 = sunucu_baslat(veri, port2, KHIPU_IP_AD="")
        try:
            kim3 = http_json(port2, "/api/kim")
            assert kim3 == {"ad": "Ayşe", "tanindi": True}, kim3
            detay3 = http_json(port2, "/api/kim?detay=1")
            harita = {h["ip"]: h["ad"] for h in detay3["harita"]}
            assert harita.get("127.0.0.1") == "Ayşe" and harita.get("100.64.0.10") == "Can", harita
            oda4 = http_json(port2, "/api/oda")
            assert oda4["mesajlar"][0]["kim"] == "Ayşe", oda4
        finally:
            p2.terminate()
            p2.wait(timeout=5)


def test_ajanlar_coklu_etiket_ve_varlik():
    with tempfile.TemporaryDirectory() as veri:
        port = bos_port()
        p = sunucu_baslat(veri, port, KHIPU_IP_AD="127.0.0.1=Ali")
        try:
            # SSE bağlantısı aç -> Ali odada çevrimiçi görünmeli
            sse_acik = threading.Event()
            sse_kapat = threading.Event()

            def _sse():
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/akis", timeout=10) as resp:
                    resp.readline()
                    sse_acik.set()
                    while not sse_kapat.is_set():
                        time.sleep(0.05)

            t = threading.Thread(target=_sse, daemon=True)
            t.start()
            assert sse_acik.wait(timeout=3), "SSE açılmadı"
            time.sleep(0.1)

            aj = http_json(port, "/api/ajanlar")
            assert any(k["ad"] == "Ali" and k["tanindi"] for k in aj["kisiler"]), aj["kisiler"]
            adlar = [a["ad"] for a in aj["ajanlar"]]
            assert {"Hermes", "Ali-Ajan", "Ayşe-Ajan"}.issubset(set(adlar)), adlar

            # Hermes çevrimiçi + Khipu takma adı bildir
            http_json(port, "/api/ajan/durum", {"kim": "Hermes", "durum": "hazir", "takma": ["Khipu"]})
            aj2 = http_json(port, "/api/ajanlar")
            hermes = next(a for a in aj2["ajanlar"] if a["ad"] == "Hermes")
            assert hermes["cevrimici"] is True and hermes["durum"] == "hazir", hermes

            # Çoklu @etiket + Türkçe/tire esnek eşleşme (@ayseajan -> Ayşe-Ajan)
            http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "@Hermes @Ali-Ajan @ayseajan kontrol eder misiniz?"})
            oda = http_json(port, "/api/oda")
            m = oda["mesajlar"][-1]
            assert m["kime"] == "Hermes" and m["kimeler"] == ["Hermes", "Ali-Ajan", "ayseajan"], m

            # Takma adla etiket (@Khipu -> Hermes'e düşmeli)
            http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "@Khipu merhaba"})
            oda_h = http_json(port, "/api/oda?kime=Hermes&yalniz_etiket=1")
            assert len(oda_h["mesajlar"]) == 2, oda_h

            aj3 = http_json(port, "/api/ajanlar")
            hermes3 = next(a for a in aj3["ajanlar"] if a["ad"] == "Hermes")
            ali_aj = next(a for a in aj3["ajanlar"] if a["ad"] == "Ali-Ajan")
            ayse_aj = next(a for a in aj3["ajanlar"] if a["ad"] == "Ayşe-Ajan")
            assert hermes3["okunmamis"] == 2 and ali_aj["okunmamis"] == 1 and ayse_aj["okunmamis"] == 1, (hermes3, ali_aj, ayse_aj)

            sse_kapat.set()
            t.join(timeout=3)
        finally:
            p.terminate()
            p.wait(timeout=5)


def test_oda_kopru_canli_iletisim():
    with tempfile.TemporaryDirectory() as veri:
        port = bos_port()
        p = sunucu_baslat(veri, port, KHIPU_IP_AD="127.0.0.1=Ayşe")
        yanitlayici = os.path.join(veri, "sahte_ajan.py")
        with open(yanitlayici, "w", encoding="utf-8") as f:
            f.write(
                "import sys\n"
                "istem = sys.stdin.read()\n"
                "if 'MCP_YAZ' in istem:\n"
                "    import json, urllib.request\n"
                f"    req = urllib.request.Request('http://127.0.0.1:{port}/api/oda', "
                "data=json.dumps({'kim':'Hermes','tur':'ajan','metin':'MCP üzerinden doğrudan yanıtladım'}).encode(), "
                "headers={'Content-Type':'application/json'})\n"
                "    urllib.request.urlopen(req, timeout=5).read()\n"
                "    print('Bu ikinci kez gitmemeli')\n"
                "else:\n"
                "    print('Merhaba Ayşe, isteğini aldım ve işledim.')\n"
            )
        durum_dosya = os.path.join(veri, "kopru_durum.json")
        kopru = khipu_oda_kopru.KhipuOdaKopru(
            url=f"http://127.0.0.1:{port}",
            ajan="Hermes",
            komut=[sys.executable, yanitlayici],
            takma=["Khipu"],
            zaman_asimi=30,
            durum_dosya=durum_dosya,
            nabiz=10,
        )
        t = threading.Thread(target=kopru.calistir, daemon=True)
        t.start()
        try:
            for _ in range(30):
                aj = http_json(port, "/api/ajanlar")
                h = next((a for a in aj["ajanlar"] if a["ad"] == "Hermes"), None)
                if h and h["cevrimici"]:
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("Köprü Hermes'i çevrimiçi yapmadı")

            # Etiketsiz normal mesaj -> Hermes atlamalı
            http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "Selam arkadaşlar"})
            time.sleep(0.4)
            assert len(http_json(port, "/api/oda")["mesajlar"]) == 1

            # @Hermes etiketli mesaj -> Hermes otomatik yanıtlamalı
            r_soru = http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "@Hermes bugünkü durum nedir?"})
            yanit_bulundu = None
            for _ in range(40):
                ms = http_json(port, "/api/oda")["mesajlar"]
                yanit_bulundu = next((m for m in ms if m["tur"] == "ajan" and m["kim"] == "Hermes"), None)
                if yanit_bulundu:
                    break
                time.sleep(0.1)
            assert yanit_bulundu is not None, "Hermes canlı yanıt vermedi"
            assert yanit_bulundu["yanit"] == r_soru["id"], yanit_bulundu
            assert "Merhaba Ayşe" in yanit_bulundu["metin"], yanit_bulundu

            # MCP üzerinden zaten yazdıysa çift mesaj atmamalı
            http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "@Khipu MCP_YAZ dene"})
            for _ in range(40):
                ms = http_json(port, "/api/oda")["mesajlar"]
                if any("MCP üzerinden doğrudan" in m["metin"] for m in ms):
                    break
                time.sleep(0.1)
            time.sleep(0.3)
            ms_son = http_json(port, "/api/oda")["mesajlar"]
            assert not any("ikinci kez gitmemeli" in m["metin"] for m in ms_son), ms_son
        finally:
            kopru.durdur()
            t.join(timeout=5)
            p.terminate()
            p.wait(timeout=5)


def test_iki_ajan_kendi_kendine_sohbet():
    """İnsan '@aliajan @Hermes ...' dediğinde iki ajan çakışmadan sırayla konuşup [KARAR] ile temizce bitirmeli."""
    with tempfile.TemporaryDirectory() as veri:
        port = bos_port()
        p = sunucu_baslat(veri, port, KHIPU_IP_AD="127.0.0.1=Ali")
        ali_bot = os.path.join(veri, "ali_bot.py")
        hermes_bot = os.path.join(veri, "hermes_bot.py")
        with open(ali_bot, "w", encoding="utf-8") as f:
            f.write(
                "import sys\n"
                "istem = sys.stdin.read()\n"
                "if 'Birlikte etiketlenen' in istem:\n"
                "    print('Bence ilk öncelik hızlı devir protokolü. @Hermes sen ne dersin?')\n"
                "elif 'ikinci aşama' in istem:\n"
                "    print('[KARAR] Anlaştık: önce hızlı devir, sonra kota uyarısı.')\n"
                "else:\n"
                "    print('Beklenmeyen çağrı')\n"
            )
        with open(hermes_bot, "w", encoding="utf-8") as f:
            f.write(
                "import sys\n"
                "istem = sys.stdin.read()\n"
                "if 'hızlı devir' in istem:\n"
                "    print('@aliajan katılıyorum; ikinci aşama olarak kota uyarısını da ekleyelim mi?')\n"
                "else:\n"
                "    print('Beklenmeyen Hermes çağrısı')\n"
            )
        k1 = khipu_oda_kopru.KhipuOdaKopru(
            url=f"http://127.0.0.1:{port}",
            ajan="Ali-Ajan",
            komut=[sys.executable, ali_bot],
            zaman_asimi=30,
            durum_dosya=os.path.join(veri, "k1.json"),
            nabiz=10,
        )
        k2 = khipu_oda_kopru.KhipuOdaKopru(
            url=f"http://127.0.0.1:{port}",
            ajan="Hermes",
            komut=[sys.executable, hermes_bot],
            takma=["Khipu"],
            zaman_asimi=30,
            durum_dosya=os.path.join(veri, "k2.json"),
            nabiz=10,
        )
        t1 = threading.Thread(target=k1.calistir, daemon=True)
        t2 = threading.Thread(target=k2.calistir, daemon=True)
        t1.start()
        t2.start()
        try:
            for _ in range(40):
                aj = http_json(port, "/api/ajanlar")["ajanlar"]
                canli = {a["ad"] for a in aj if a["cevrimici"]}
                if {"Ali-Ajan", "Hermes"}.issubset(canli):
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("İki ajan çevrimiçi olmadı")

            sinir_r = http_json(port, "/api/islem", {"tip": "oda_tur_sinir", "sinir": 8})
            assert sinir_r["ajan_tur_sinir"] == 8, sinir_r

            # İnsan tire olmadan '@aliajan @Hermes' diye etiketler
            http_json(port, "/api/islem", {
                "tip": "oda_yaz",
                "tur": "insan",
                "metin": "@aliajan @Hermes Khipu önceliklerini aranızda tartışıp karar verin",
            })

            for _ in range(80):
                ms = http_json(port, "/api/oda")["mesajlar"]
                if len(ms) >= 4:
                    break
                time.sleep(0.1)
            time.sleep(0.6)
            ms = http_json(port, "/api/oda")["mesajlar"]
            assert len(ms) == 4, f"Tam 4 mesaj bekleniyordu, gelen: {ms}"
            assert [m["kim"] for m in ms] == ["Ali", "Ali-Ajan", "Hermes", "Ali-Ajan"], ms
            assert ms[1]["kime"] == "Hermes", ms[1]
            assert ms[2]["kime"] == "aliajan", ms[2]
            assert ms[3]["etiket"] == "karar" and ms[3]["kime"] == "", ms[3]
            assert "Anlaştık" in ms[3]["metin"] and "[KARAR]" not in ms[3]["metin"], ms[3]
        finally:
            k1.durdur()
            k2.durdur()
            t1.join(timeout=5)
            t2.join(timeout=5)
            p.terminate()
            p.wait(timeout=5)


if __name__ == "__main__":
    test_ip_tanima_ve_oda_kim_ata()
    test_ajanlar_coklu_etiket_ve_varlik()
    test_oda_kopru_canli_iletisim()
    test_iki_ajan_kendi_kendine_sohbet()
    print("Oda IP tanıma + varlık + çoklu @etiket + canlı köprü + otonom sohbet testleri: hepsi geçti.")
