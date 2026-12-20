#!/usr/bin/env python3
"""Oda sağlamlık senaryoları: tur kilidi, insan isteğiyle ajan yazımı, uzun mesaj, ek, eşzamanlılık,
köprü zaman aşımı/yeniden deneme, @herkes, Türkçe karakter ve Telegram bağımsızlığı.

Her test kendi geçici veri dizini ve boş portuyla yerel sunucu açar; gerçek veriye dokunmaz.
    python -m pytest -q tests/oda_saglamlik_test.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
import khipu_oda_kopru  # noqa: E402

TURKCE = "Ayşe şöyle dedi: İĞNE, ığdır, ÖZÜ, çünkü ğ/ş/ı/İ — 🚀 tamam"


def bos_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Sunucu:
    def __init__(self, **ek_env):
        self.veri = tempfile.mkdtemp(prefix="khipu-oda-saglam-")
        self.port = bos_port()
        self.env = {
            **os.environ,
            "PANO_VERI": self.veri, "PANO_PORT": str(self.port), "PANO_ADRES": "127.0.0.1",
            "PYTHONUTF8": "1", "KHIPU_KISILER": "Ali,Ayşe,Can", "KHIPU_EKIP": "EKİP",
            "KHIPU_ODA_BEKLE": "0", "KHIPU_AJANLAR": "Can-Ajan,Ali-Ajan,Ayşe-Ajan",
            "KHIPU_IP_AD": "127.0.0.1=Ali", "TELEGRAM_CHAT_ID": "",
            **ek_env,
        }
        self.gunluk = os.path.join(self.veri, "sunucu.log")
        self.p = None

    def baslat(self, bekle=15):
        self._log = open(self.gunluk, "a", encoding="utf-8")
        self.p = subprocess.Popen([sys.executable, "-u", os.path.join(KOK, "app.py")], cwd=KOK, env=self.env,
                                  stdout=self._log, stderr=subprocess.STDOUT)
        son = time.time() + bekle
        while time.time() < son:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/saglik", timeout=1).read()
                return self
            except OSError:
                time.sleep(0.05)
        self.durdur()
        raise RuntimeError("Khipu sunucusu açılmadı")

    def durdur(self):
        if self.p:
            self.p.kill()
            self.p.wait(timeout=10)
            self.p = None
            self._log.close()

    def __enter__(self):
        return self.baslat()

    def __exit__(self, *a):
        self.durdur()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def istek(self, yol, govde=None, ham=None):
        """(kod, json|metin) döndürür; 4xx'te hata fırlatmaz."""
        if ham is not None:
            req = urllib.request.Request(self.url + yol, data=ham, headers={"Content-Type": "application/octet-stream"})
        elif govde is not None:
            req = urllib.request.Request(self.url + yol, data=json.dumps(govde, ensure_ascii=False).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        else:
            req = urllib.request.Request(self.url + yol)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                ham_y = r.read()
                kod = r.status
                tur = r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as h:
            ham_y, kod, tur = h.read(), h.code, h.headers.get("Content-Type", "")
        if "json" in tur:
            return kod, json.loads(ham_y.decode("utf-8"))
        return kod, (ham_y.decode("utf-8", "replace") if "text" in tur else ham_y)

    def ok(self, yol, govde=None):
        kod, j = self.istek(yol, govde)
        assert kod in (200, 201), (yol, kod, j)
        return j

    def insan(self, metin, **ek):
        return self.ok("/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": metin, **ek})

    def ajan(self, kim, metin, kaynak="kopru", **ek):
        govde = {"kim": kim, "tur": "ajan", "metin": metin, **ek}
        if kaynak is not None:
            govde["kaynak"] = kaynak
        return self.istek("/api/oda", govde)

    def mesajlar(self, limit=100):
        return self.ok(f"/api/oda?limit={limit}")["mesajlar"]

    def ayar(self):
        return self.ok("/api/oda?limit=1")["ayar"]


def bekle(kosul, sure=15.0, adim=0.05):
    son = time.time() + sure
    while time.time() < son:
        if kosul():
            return True
        time.sleep(adim)
    return kosul()


def kopru_kur(sv, ajan, betik, **ek):
    yol = os.path.join(sv.veri, f"bot_{ajan}.py")
    with open(yol, "w", encoding="utf-8") as f:
        f.write(betik)
    k = khipu_oda_kopru.KhipuOdaKopru(url=sv.url, ajan=ajan, komut=[sys.executable, yol],
                                      zaman_asimi=30, durum_dosya=os.path.join(sv.veri, f"k_{ajan}.json"), nabiz=10, **ek)
    t = threading.Thread(target=k.calistir, daemon=True)
    t.start()
    assert bekle(lambda: any(a["ad"] == ajan and a["cevrimici"] for a in sv.ok("/api/ajanlar")["ajanlar"])), "köprü çevrimiçi olmadı"
    return k, t


def kopru_kapat(*ciftler):
    """durdur() bekletmez; akış iş parçacığı sunucu kapanınca ya da bir sonraki nabızda biter."""
    for k, t in ciftler:
        bas = time.time()
        k.durdur()
        assert time.time() - bas < 1, "durdur() çağıranı bekletmemeli"
    for k, t in ciftler:
        t.join(timeout=0.5)


# ---------------------------------------------------------------- insan / Türkçe

def test_insan_mesaji_turkce_ve_ip_tanima():
    with Sunucu() as sv:
        r = sv.insan(TURKCE)
        m = sv.mesajlar()[-1]
        assert m["id"] == r["id"] and m["kim"] == "Ali" and m["tur"] == "insan" and m["metin"] == TURKCE, m
        kod, metin = sv.istek("/api/oda?bicim=metin")
        assert kod == 200 and TURKCE in metin, metin
        # diskten yeniden yüklenince de bozulmadan gelir
        sv.durdur()
        sv.baslat()
        assert sv.mesajlar()[-1]["metin"] == TURKCE


# ---------------------------------------------------------------- tur kilidi

def test_tur_kilidi_kapanis_yaniti_ve_insan_acar():
    with Sunucu() as sv:
        sv.insan("@Can-Ajan @Ali-Ajan konuşun")
        for i in range(4):
            kim = ("Can-Ajan", "Ali-Ajan")[i % 2]
            hedef = ("Ali-Ajan", "Can-Ajan")[i % 2]
            kod, j = sv.ajan(kim, f"tur {i + 1} @{hedef} ne dersin?")
            assert kod == 201, (i, j)
        a = sv.ayar()
        assert a["ajan_zincir"] == 4 and a["ajan_tur_sinir"] == 4, a
        son_id = sv.mesajlar()[-1]["id"]
        # Sınır dolu: etiketlenmeyen ajan yazamaz (kod: tur_kilidi)
        kod, j = sv.ajan("Ayşe-Ajan", "araya girerim")
        assert kod == 400 and j.get("kod") == "tur_kilidi" and "Tur kilidi" in j["hata"], j
        # Son mesajda soru sorulan ajan tek kapanış yanıtı verebilir
        kod, j = sv.ajan("Can-Ajan", "Kapanış: anlaştık.", yanit=son_id)
        assert kod == 201, j
        assert sv.mesajlar()[-1].get("son_tur") is True
        kod, j = sv.ajan("Ali-Ajan", "bir tur daha @Can-Ajan")
        assert kod == 400 and j.get("kod") == "tur_kilidi", j
        # Başlık ve günlük anlaşılır
        _, metin = sv.istek("/api/oda?bicim=metin&limit=3")
        assert "TUR KİLİDİ" in metin, metin
        assert bekle(lambda: "[oda] tur_kilidi" in open(sv.gunluk, encoding="utf-8").read(), 3), "red günlüğe düşmedi"
        # İnsan yazınca yeniden açılır
        sv.insan("devam edin")
        assert sv.ayar()["ajan_zincir"] == 0
        assert sv.ajan("Ayşe-Ajan", "şimdi yazabilirim")[0] == 201


def test_kapanis_yaniti_yalniz_etiketlenen_ajana():
    with Sunucu() as sv:
        sv.insan("başla")
        for i in range(4):
            assert sv.ajan("Can-Ajan" if i % 2 == 0 else "Ali-Ajan", f"etiketsiz tur {i}")[0] == 201
        # son mesaj kimseyi etiketlemedi: kapanış hakkı yok
        kod, j = sv.ajan("Can-Ajan", "kapanış denemesi")
        assert kod == 400 and j.get("kod") == "tur_kilidi", j


def test_duraklatma_dogrudan_yazimi_da_durdurur_sistem_bildirimi_gecer():
    with Sunucu() as sv:
        sv.ok("/api/islem", {"tip": "oda_duraklat", "duraklatildi": True})
        kod, j = sv.ajan("Ali-Ajan", "doğrudan istek", kaynak="mcp")
        assert kod == 400 and j.get("kod") == "duraklatildi", j
        kod, j = sv.ajan("Can-Ajan", "zaman aşımı oldu", kaynak="sistem")
        assert kod == 201, j
        m = sv.mesajlar()[-1]
        assert m.get("sistem") is True and m["etiket"] == "uyari" and sv.ayar()["ajan_zincir"] == 0, m
        # aynı ajanın ikinci bildirimi hemen ardından yazılmaz (hata yağmuru yok)
        kod, j = sv.ajan("Can-Ajan", "yine zaman aşımı", kaynak="sistem")
        assert kod == 400 and j.get("kod") == "sistem_tekrar", j


# ---------------------------------------------------------------- insan isteğiyle (MCP) yazım

def mcp_ac(sv, ajan, **ek_env):
    env = {k: v for k, v in os.environ.items() if k != "KHIPU_KOPRU_TETIK"}
    env.update(KHIPU_URL=sv.url, KHIPU_AJAN=ajan, PYTHONUTF8="1", KHIPU_MEDIA_DIR=os.path.join(sv.veri, "medya"), **ek_env)
    os.makedirs(env["KHIPU_MEDIA_DIR"], exist_ok=True)
    p = subprocess.Popen([sys.executable, "-u", os.path.join(KOK, "khipu_mcp.py")], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env)
    sayac = [0]

    def rpc(method, params=None):
        sayac[0] += 1
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": sayac[0], "method": method, "params": params or {}},
                                 ensure_ascii=False) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())

    rpc("initialize", {"protocolVersion": "2024-11-05"})

    def arac(ad, arg):
        r = rpc("tools/call", {"name": ad, "arguments": arg})["result"]
        return (not r.get("isError")), r["content"][0]["text"]
    return p, arac


def test_insan_istegiyle_mcp_yazimi_kilide_takilmaz_ve_hedef_yanitlar():
    """Gerçek olay: kilitliyken kullanıcı kendi ajanına soru yazdırdı; hem harf sınırı hem kilit reddediyordu."""
    with Sunucu() as sv:
        sv.insan("@Can-Ajan @Ayşe-Ajan bakın")
        for i in range(4):
            assert sv.ajan(("Can-Ajan", "Ayşe-Ajan")[i % 2], f"otomatik tur {i}")[0] == 201
        assert sv.ayar()["ajan_zincir"] == 4
        hedef_kopru = kopru_kur(sv, "Can-Ajan", "import sys\nsys.stdin.read()\nprint('Yanıt: evet, hazır.')\n")
        p, arac = mcp_ac(sv, "Ali-Ajan")
        try:
            uzun = ("Ali soruyor: " + "Özel poz kartındaki ölçüm tablosunu güncelledin mi? " * 20).strip()
            assert len(uzun) > 700
            ok, yazi = arac("khipu_oda_yaz", {"metin": "@Can-Ajan " + uzun, "etiket": "soru"})
            assert ok, yazi
            assert "mesajin-tamami.md" in yazi, yazi
            soru = [m for m in sv.mesajlar() if m["kim"] == "Ali-Ajan"][-1]
            assert soru["kaynak"] == "dogrudan" and len(soru["metin"]) <= 700, soru
            assert soru["ekler"][0]["ad"] == "mesajin-tamami.md"
            kod, tam = sv.istek(f"/api/oda/ek/{soru['ekler'][0]['id']}")
            tam = tam.decode("utf-8") if isinstance(tam, bytes) else tam
            assert kod == 200 and tam == "@Can-Ajan " + uzun
            # Hedef ajanın köprüsü yanıt verebilir (doğrudan istek yeni tur açtı)
            assert bekle(lambda: sv.mesajlar()[-1]["kim"] == "Can-Ajan"), sv.mesajlar()[-3:]
            yanit = sv.mesajlar()[-1]
            assert yanit["yanit"] == soru["id"] and yanit["kaynak"] == "kopru", yanit
            assert sv.ayar()["ajan_zincir"] == 1
        finally:
            p.kill()
            kopru_kapat(hedef_kopru)


def test_kopru_icindeki_mcp_yazimi_otomatik_sayilir():
    with Sunucu() as sv:
        sv.insan("başla")
        for i in range(4):
            assert sv.ajan("Can-Ajan", f"tur {i}")[0] == 201
        p, arac = mcp_ac(sv, "Ali-Ajan", KHIPU_KOPRU_TETIK="abc123")
        try:
            ok, yazi = arac("khipu_oda_yaz", {"metin": "köprüden otomatik"})
            assert not ok and "Tur kilidi" in yazi and "Zorlama" in yazi, yazi
        finally:
            p.kill()


def test_mcp_nabzi_kopru_dusunuyor_durumunu_bozmaz():
    with Sunucu() as sv:
        sv.ok("/api/ajan/durum", {"kim": "Ali-Ajan", "durum": "dusunuyor", "kaynak": "kopru", "not": "yanıt hazırlıyor"})
        sv.ok("/api/ajan/durum", {"kim": "Ali-Ajan", "durum": "hazir", "kaynak": "mcp"})   # eski MCP'nin nabzı
        a = next(x for x in sv.ok("/api/ajanlar")["ajanlar"] if x["ad"] == "Ali-Ajan")
        assert a["dusunuyor"], a
        # kaynak belirtmeyen (eski köprü/MCP) yazım bu pencerede otomatik tur sayılır
        sv.insan("x")
        kod, j = sv.ajan("Ali-Ajan", "eski istemciden yanıt", kaynak=None)
        assert kod == 201 and j["kaynak"] == "kopru" and j["ajan_zincir"] == 1, j
        # köprü bitince doğrudan yazım yeniden mümkün
        sv.ok("/api/ajan/durum", {"kim": "Ali-Ajan", "durum": "hazir", "kaynak": "kopru"})
        kod, j = sv.ajan("Ali-Ajan", "şimdi insan istedi", kaynak=None)
        assert kod == 201 and j["kaynak"] == "dogrudan" and j["ajan_zincir"] == 0, j


def test_dogrudan_yazim_pencere_siniri():
    with Sunucu(KHIPU_ODA_DOGRUDAN_MAX="3") as sv:
        for i in range(3):
            assert sv.ajan("Ali-Ajan", f"doğrudan {i}", kaynak="mcp")[0] == 201
        kod, j = sv.ajan("Ali-Ajan", "dördüncü", kaynak="mcp")
        assert kod == 400 and j.get("kod") == "dogrudan_sinir", j


# ---------------------------------------------------------------- uzun mesaj / ek

def test_uzun_mesaj_eke_doner_sinirlar():
    with Sunucu(KHIPU_ODA_UZUN_MAX="5000") as sv:
        uzun_insan = ("Bu bir insan cümlesi. " * 80).strip()
        r = sv.insan(uzun_insan)
        m = sv.mesajlar()[-1]
        assert r.get("uzun_ek") and len(m["metin"]) <= 1200 and m["metin"].endswith("(Mesajın tamamı ekte: mesajin-tamami.md)"), m
        assert m["metin"].startswith("Bu bir insan cümlesi.")
        kod, j = sv.istek("/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "z" * 5001})
        assert kod == 400 and j.get("kod") == "uzun", j
        # 10 ek dolu + uzun metin: açık hata, yarım dosya kalmaz
        idler = [sv.istek(f"/api/oda/ek?ad=e{i}.txt&kim=Ali", ham=b"x")[1]["id"] for i in range(10)]
        kod, j = sv.istek("/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "k" * 1300, "ekler": idler})
        assert kod == 400 and j.get("kod") == "uzun", j
        # kilitliyken reddedilen uzun ajan mesajı ek bırakmaz, sayacı değiştirmez
        sv.insan("başla")
        for i in range(4):
            sv.ajan("Can-Ajan", f"tur {i}")
        once = sorted(os.listdir(os.path.join(sv.veri, "oda_ekler")))
        kod, j = sv.ajan("Ayşe-Ajan", "u" * 900)
        assert kod == 400 and j["kod"] == "tur_kilidi"
        assert sorted(os.listdir(os.path.join(sv.veri, "oda_ekler"))) == once
        assert sv.ayar()["ajan_zincir"] == 4


def test_ekli_mesaj_turkce_ad_ve_yeniden_baslatma():
    with Sunucu() as sv:
        kod, j = sv.istek("/api/oda/ek?ad=" + urllib.parse.quote("Ölçüm_raporu_ğüş.md") + "&kim=Ali",
                          ham=TURKCE.encode("utf-8"))
        assert kod == 201, j
        sv.insan("ek burada @Can-Ajan", ekler=[j["id"]])
        m = sv.mesajlar()[-1]
        assert m["ekler"][0]["ad"] == "Ölçüm_raporu_ğüş.md" and m["kime"] == "Can-Ajan", m
        sv.durdur()
        sv.baslat()
        kod, icerik = sv.istek(f"/api/oda/ek/{j['id']}")
        icerik = icerik.decode("utf-8") if isinstance(icerik, bytes) else icerik
        assert kod == 200 and icerik == TURKCE
        # aynı ek ikinci mesaja bağlanamaz
        kod, h = sv.istek("/api/islem", {"tip": "oda_yaz", "tur": "insan", "metin": "tekrar", "ekler": [j["id"]]})
        assert kod == 400 and "Ek bulunamadı" in h["hata"], h


# ---------------------------------------------------------------- eşzamanlılık

def test_eszamanli_yazim_kayip_yok_ve_tur_sayaci_tutarli():
    with Sunucu() as sv:
        hatalar = []

        def yaz(n):
            try:
                for i in range(5):
                    sv.insan(f"kişi {n} mesaj {i} ğüşıöç")
            except Exception as h:   # noqa: BLE001
                hatalar.append(repr(h))
        ths = [threading.Thread(target=yaz, args=(n,)) for n in range(12)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        assert not hatalar, hatalar
        ms = sv.mesajlar(100)
        assert len(ms) == 60 and len({m["id"] for m in ms}) == 60
        # eşzamanlı otomatik ajan yazımında tam sınır kadarı geçer
        sonuc = []

        def ajan_yaz(ad):
            sonuc.append(sv.ajan(ad, f"{ad} otomatik")[0])
        ths = [threading.Thread(target=ajan_yaz, args=(f"Ajan{i}",)) for i in range(10)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        assert sonuc.count(201) == 4 and sonuc.count(400) == 6, sonuc
        sv.durdur()
        sv.baslat()
        assert len(sv.mesajlar(100)) == 64


# ---------------------------------------------------------------- köprü davranışı

def test_kopru_zaman_asimi_tek_bildirim_ve_tur_saymaz():
    with Sunucu() as sv:
        k, t = kopru_kur(sv, "Can-Ajan", "import sys,time\nsys.stdin.read()\ntime.sleep(20)\n")
        k.zaman_asimi = 1
        biten = []
        asil = k.mesaj_isle

        def izle(m, baglam=None, ayar=None):
            r = asil(m, baglam, ayar)
            biten.append(m.get("id"))
            return r
        k.mesaj_isle = izle
        try:
            sv.insan("@Can-Ajan uzun bir iş yap")
            assert bekle(lambda: any(m.get("sistem") for m in sv.mesajlar()), 20), sv.mesajlar()
            m = [m for m in sv.mesajlar() if m.get("sistem")][0]
            assert m["kim"] == "Can-Ajan" and m["kime"] == "Ali" and "yanıt çıkaramadı" in m["metin"], m
            assert sv.ayar()["ajan_zincir"] == 0, "zaman aşımı bildirimi tur saymamalı"
            # ikinci zaman aşımında yeni bildirim yağmuru yok
            ikinci = sv.insan("@Can-Ajan bir daha dene")["id"]
            assert bekle(lambda: ikinci in biten, 20), biten
            assert sum(1 for m in sv.mesajlar() if m.get("sistem")) == 1, sv.mesajlar()
        finally:
            kopru_kapat((k, t))


def test_kopru_gecici_hatada_bir_kez_yeniden_dener():
    with Sunucu() as sv:
        sayac = os.path.join(sv.veri, "sayac.txt")
        betik = (
            "import sys, os\n"
            f"yol = {sayac!r}\n"
            "n = int(open(yol).read()) if os.path.exists(yol) else 0\n"
            "open(yol, 'w').write(str(n + 1))\n"
            "sys.stdin.read()\n"
            "if n == 0:\n"
            "    sys.stderr.write('API 529 aşırı yük')\n"
            "    sys.exit(1)\n"
            "print('İkinci denemede oldu.')\n"
        )
        eski = khipu_oda_kopru.YENIDEN_DENE_BEKLE
        khipu_oda_kopru.YENIDEN_DENE_BEKLE = 0
        k, t = kopru_kur(sv, "Can-Ajan", betik)
        try:
            sv.insan("@Can-Ajan selam")
            assert bekle(lambda: sv.mesajlar()[-1]["kim"] == "Can-Ajan"), sv.mesajlar()
            assert sv.mesajlar()[-1]["metin"] == "İkinci denemede oldu."
            assert not any(m.get("sistem") for m in sv.mesajlar())
        finally:
            khipu_oda_kopru.YENIDEN_DENE_BEKLE = eski
            kopru_kapat((k, t))


def test_kopru_abonelik_oncesi_yazilan_mesaji_kacirmaz():
    """Köprü yeniden bağlanırken (kaçırılanları okuyup akışa abone olana dek) yazılan mesaj kaybolmamalı."""
    with Sunucu() as sv:
        yol = os.path.join(sv.veri, "bot.py")
        with open(yol, "w", encoding="utf-8") as f:
            f.write("import sys\nsys.stdin.read()\nprint('gördüm')\n")
        k = khipu_oda_kopru.KhipuOdaKopru(url=sv.url, ajan="Can-Ajan", komut=[sys.executable, yol], zaman_asimi=30, nabiz=10)
        asil = k.kacirilanlari_isle
        ilk = [True]

        def geciktir():
            n = asil()
            if ilk[0]:   # ilk okumadan hemen sonra, akışa abone olmadan önce mesaj düşsün
                ilk[0] = False
                sv.insan("@Can-Ajan arada yazdım")
            return n
        k.kacirilanlari_isle = geciktir
        t = threading.Thread(target=k.calistir, daemon=True)
        t.start()
        try:
            assert bekle(lambda: [m["kim"] for m in sv.mesajlar()] == ["Ali", "Can-Ajan"], 15), sv.mesajlar()
        finally:
            kopru_kapat((k, t))


def test_kopru_kurallari_birim():
    K = khipu_oda_kopru
    # sistem bildirimi kimseyi uyandırmaz
    assert not K.mesaj_bana_mi({"kim": "Can-Ajan", "tur": "ajan", "sistem": True, "metin": "@Ali-Ajan zaman aşımı"}, "Ali-Ajan")
    # @herkes yalnız insandan gelince ve tek ilk çevrimiçi ajanı uyandırır
    canli = [{"ad": "Can-Ajan", "cevrimici": True}, {"ad": "Ali-Ajan", "cevrimici": True}]
    hk = {"kim": "Ali", "tur": "insan", "metin": "@herkes durum?"}
    assert K.mesaj_bana_mi(hk, "Can-Ajan", cevrimici_ajanlar=canli)
    assert not K.mesaj_bana_mi(hk, "Ali-Ajan", cevrimici_ajanlar=canli)
    assert not K.mesaj_bana_mi({**hk, "tur": "ajan", "kim": "Ayşe-Ajan"}, "Can-Ajan", cevrimici_ajanlar=canli)
    k = K.KhipuOdaKopru(url="http://127.0.0.1:9", ajan="Can-Ajan", komut=["x"])
    # kapanış hakkı: sınır tam dolu ve beni etiketleyen son mesaj
    son = {"id": "b", "kim": "Ali-Ajan", "tur": "ajan", "metin": "@Can-Ajan son soru?"}
    baglam = [{"id": "a", "kim": "Ali", "tur": "insan", "metin": "x"}, son]
    assert k.oda_ayar_acik_mi({"ajan_zincir": 4, "ajan_tur_sinir": 4}, son, baglam)
    assert not k.oda_ayar_acik_mi({"ajan_zincir": 5, "ajan_tur_sinir": 4}, son, baglam)
    assert not k.oda_ayar_acik_mi({"ajan_zincir": 4, "ajan_tur_sinir": 4}, baglam[0], baglam)
    assert not k.oda_ayar_acik_mi({"ajan_zincir": 0, "duraklatildi": True}, son, baglam)
    # aynı göndericinin daha yeni mesajı varsa eskisi atlanır
    b2 = [{"id": "1", "kim": "Ali", "tur": "insan", "metin": "@Can-Ajan ilk"},
          {"id": "2", "kim": "Ali", "tur": "insan", "metin": "@Can-Ajan düzeltme"}]
    assert k._yeni_mesaj_var_mi(b2[0], b2) and not k._yeni_mesaj_var_mi(b2[1], b2)
    # bağlantı kopukken kaçan eski mesaja yanıt verilmez
    eski = {"id": "e1", "kim": "Ali", "tur": "insan", "metin": "@Can-Ajan dün", "z": int(time.time()) - 3 * 3600}
    k.http = lambda *a, **kw: (200, {"mesajlar": [eski], "ayar": {}, "ajanlar": []})
    assert k.mesaj_isle(eski) is False


def test_oda_kime_herkes_suzmesi():
    with Sunucu() as sv:
        sv.insan("@herkes toplantı 15:00")
        sv.ajan("Ayşe-Ajan", "@herkes ben de", kaynak="mcp")
        sv.insan("@Can bakar mısın")
        _, j = sv.istek("/api/oda?kime=Can-Ajan&yalniz_etiket=1")
        metinler = [m["metin"] for m in j["mesajlar"]]
        assert metinler == ["@herkes toplantı 15:00"], metinler


# ---------------------------------------------------------------- Telegram bağımsızlığı

def test_telegram_erisilemezken_oda_calisir():
    """Telegram API yanıt vermezse (getMe 90 sn'ye kadar asılı kalabilir) sunucu yine hemen açılmalı."""
    kara_delik = socket.socket()
    kara_delik.bind(("127.0.0.1", 0))
    kara_delik.listen(16)   # bağlantıyı kabul eder, hiç yanıt vermez
    jeton = tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt")
    jeton.write("123:sahte")
    jeton.close()
    try:
        sv = Sunucu(TELEGRAM_CHAT_ID="-100", KHIPU_TG_JETON=jeton.name,
                    KHIPU_TG_API=f"http://127.0.0.1:{kara_delik.getsockname()[1]}")
        bas = time.time()
        sv.baslat(bekle=8)
        try:
            assert time.time() - bas < 8
            sv.insan("Telegram yokken de " + TURKCE)
            assert sv.mesajlar()[-1]["metin"].endswith(TURKCE)
        finally:
            sv.durdur()
    finally:
        kara_delik.close()
        os.unlink(jeton.name)
