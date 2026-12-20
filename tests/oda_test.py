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

            for _ in range(200):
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


def test_ajan_rehber_ve_kordon_mcp():
    """/api/ajan-rehber en güncel KHIPU-AGENT.md'yi döndürmeli; KORDON_URL varsa khipu_sistem_ozet çalışmalı."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class SahteKordon(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            veri = (
                {"guncelleme": "2026-12-19T12:00:00Z", "genel": "iyi",
                 "sunucular": {"metin": "2/2", "sorunlu": []},
                 "siteler": {"metin": "2/2"}, "alarmlar": {"metin": "0"},
                 "repolar": {"toplam": 3, "son": "khipu", "son_ne_zaman": "bugün"}}
                if self.path == "/api/ozet"
                else {"alarmlar": [{"seviye": "ozet", "metin": "Test uyarısı"}]}
            )
            gov = json.dumps(veri, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(gov)))
            self.end_headers()
            self.wfile.write(gov)

    with tempfile.TemporaryDirectory() as veri:
        port = bos_port()
        p = sunucu_baslat(veri, port, KHIPU_IP_AD="127.0.0.1=Ali")
        k_srv = HTTPServer(("127.0.0.1", 0), SahteKordon)
        k_port = k_srv.server_address[1]
        threading.Thread(target=k_srv.serve_forever, daemon=True).start()
        try:
            # Dosyalar'a özel KHIPU-AGENT.md yükle -> /api/ajan-rehber onu vermeli
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/dosya?ad=KHIPU-AGENT.md&kim=Ortak",
                data="# Ozel Rehber Testi\n".encode("utf-8"),
                headers={"Content-Type": "application/octet-stream"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=5).read()
            rehber = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ajan-rehber", timeout=5).read().decode("utf-8")
            assert "Ozel Rehber Testi" in rehber, rehber

            # MCP sunucusunu KORDON_URL ile başlat -> khipu_sistem_ozet çalışmalı
            mcp = subprocess.Popen(
                [sys.executable, os.path.join(KOK, "khipu_mcp.py")],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                env={**os.environ, "KHIPU_URL": f"http://127.0.0.1:{port}", "KORDON_URL": f"http://127.0.0.1:{k_port}", "KHIPU_AJAN": "Ali-Ajan"},
            )
            try:
                def rpc(mid, method, params=None):
                    req_j = {"jsonrpc": "2.0", "id": mid, "method": method}
                    if params is not None:
                        req_j["params"] = params
                    mcp.stdin.write(json.dumps(req_j, ensure_ascii=False) + "\n")
                    mcp.stdin.flush()
                    return json.loads(mcp.stdout.readline())

                rpc(1, "initialize", {"protocolVersion": "2024-11-05"})
                araclar = {t["name"] for t in rpc(2, "tools/list")["result"]["tools"]}
                assert "khipu_sistem_ozet" in araclar, araclar
                oz = rpc(3, "tools/call", {"name": "khipu_sistem_ozet", "arguments": {"bolum": "ozet"}})
                metin = oz["result"]["content"][0]["text"]
                assert not oz["result"]["isError"] and "Sunucular: 2/2" in metin and "Test uyarısı" in metin, metin
            finally:
                mcp.terminate()
                mcp.wait(timeout=5)
        finally:
            k_srv.shutdown()
            p.terminate()
            p.wait(timeout=5)


if __name__ == "__main__":
    test_ip_tanima_ve_oda_kim_ata()
    test_ajanlar_coklu_etiket_ve_varlik()
    test_oda_kopru_canli_iletisim()
    test_iki_ajan_kendi_kendine_sohbet()
    test_ajan_rehber_ve_kordon_mcp()
    print("Oda IP tanıma + varlık + çoklu @etiket + canlı köprü + otonom sohbet + rehber/Kordon testleri: hepsi geçti.")


def test_oda_gecici_ekler():
    """Oda ekleri Dosyalar'a girmez, her türü kabul eder, bir kez bağlanır, mesajla birlikte silinir."""
    import urllib.error
    with tempfile.TemporaryDirectory() as veri:
        port = bos_port()
        p = sunucu_baslat(veri, port, KHIPU_IP_AD="")
        try:
            def yukle(ad, bayt):
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/oda/ek?ad={ad}&kim=Ali", data=bayt,
                                             headers={"Content-Type": "application/octet-stream"})
                with urllib.request.urlopen(req, timeout=5) as r:
                    return json.loads(r.read())["id"]
            a = yukle("betik.py", b"print(1)\n")
            b = yukle("paket.zip", b"PK\x03\x04" + b"0" * 64)
            r = http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "", "ekler": [a, b]})
            durum = http_json(port, "/api/durum")
            m = durum["oda"][-1]
            assert [e["ad"] for e in m["ekler"]] == ["betik.py", "paket.zip"], m
            assert not durum["tahtalar"]["dosya"]["dosyalar"], "Oda eki Dosyalar'a girmemeli"
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/oda/ek/{a}") as y:
                assert y.headers["Content-Type"].startswith("text/plain") and y.read() == b"print(1)\n"
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/oda/ek/{b}") as y:
                assert "attachment" in y.headers["Content-Disposition"]
            try:
                http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "x", "ekler": [a]})
                raise AssertionError("aynı ek ikinci kez bağlanmamalı")
            except urllib.error.HTTPError as h:
                assert h.code == 400
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/oda?bicim=metin") as y:
                assert f"[ek:{a}]" in y.read().decode("utf-8")
            http_json(port, "/api/islem", {"tip": "oda_sil", "id": r["id"]})
            assert os.listdir(os.path.join(veri, "oda_ekler")) == []
        finally:
            p.kill()
            p.wait()


def test_markdown_etiket_ve_kisa_yanit():
    """**@Ad** gibi biçimli etiketler tanınır, `@Ad` (kod) tanınmaz; aşırı uzun yanıt cümle sonundan kesilir."""
    m = {"kim": "Ali-Ajan", "tur": "ajan", "metin": "**@Ayşe-Ajan** ve (@Hermes) bakın; `@Can-Ajan` örnektir"}
    hedef = khipu_oda_kopru.mesaj_hedefleri(m)
    assert hedef == {khipu_oda_kopru.etiket_norm("Ayşe-Ajan"), "hermes"}, hedef
    assert khipu_oda_kopru.mesaj_bana_mi(m, "Ayşe-Ajan")
    assert not khipu_oda_kopru.mesaj_bana_mi(m, "Can-Ajan")
    uzun = "Bu birinci cümle. " * 60
    assert khipu_oda_kopru.yanit_kirp(uzun) == uzun.strip()   # 700 üstünü artık sunucu eke çevirir
    k = khipu_oda_kopru.yanit_kirp(uzun, 690)
    assert len(k) <= 692 and k.endswith(". …"), k[-20:]


def test_ajan_mesaji_uzunluk_siniri():
    import urllib.error
    with tempfile.TemporaryDirectory() as veri:
        port = bos_port()
        p = sunucu_baslat(veri, port)
        try:
            http_json(port, "/api/oda", {"kim": "Hermes", "tur": "ajan", "metin": "kısa yanıt"})
            # 700'ü aşan ajan mesajı reddedilmez: kesit mesajda, tamamı .md ekte
            r = http_json(port, "/api/oda", {"kim": "Hermes", "tur": "ajan", "metin": "x" * 701})
            assert r.get("uzun_ek"), r
            m = http_json(port, "/api/oda")["mesajlar"][-1]
            assert len(m["metin"]) <= 700 and m["ekler"][0]["ad"] == "mesajin-tamami.md", m
            # insan için 1200'e kadar olduğu gibi kalır
            http_json(port, "/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "y" * 1000})
            assert http_json(port, "/api/oda")["mesajlar"][-1]["metin"] == "y" * 1000
        finally:
            p.kill()
            p.wait()


def test_zaman_asiminda_surec_agaci_kapanir():
    """Süre dolunca torun süreç de kapanmalı; yoksa açık kalan borular köprüyü kilitler."""
    torun = "import time; time.sleep(30)"
    cocuk = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{torun!r}]); time.sleep(30)"
    bas = time.time()
    try:
        khipu_oda_kopru.surec_calistir([sys.executable, "-c", cocuk], "", 2)
        raise AssertionError("zaman aşımı bekleniyordu")
    except subprocess.TimeoutExpired:
        pass
    assert time.time() - bas < 15, f"köprü {time.time() - bas:.1f} sn takıldı"
