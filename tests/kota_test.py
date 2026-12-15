#!/usr/bin/env python3
"""Khipu ortak kota alt sistemi, güvenlik sertleştirmesi, toplayıcı ve hatırlatıcı testleri.

Ağa çıkmaz: yerel test sunucusu + taklit (mock) sağlayıcı yanıtlarıyla çalışır.

    PYTHONUTF8=1 python tests/kota_test.py
"""
import hashlib
import io
import json
import os
import pathlib
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)

import khipu_hatirlat as H        # noqa: E402
import khipu_kota_toplayici as T  # noqa: E402


def bos_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def istek(url, *, metod="GET", govde=None, basliklar=None):
    hdr = dict(basliklar or {})
    data = None
    if govde is not None:
        if isinstance(govde, (dict, list)):
            data = json.dumps(govde, ensure_ascii=False).encode("utf-8")
            hdr.setdefault("Content-Type", "application/json")
        elif isinstance(govde, str):
            data = govde.encode("utf-8")
        else:
            data = govde
    req = urllib.request.Request(url, data=data, headers=hdr, method=metod)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, dict(r.headers.items()), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()


def sahte_png(w=40, h=40):
    def parca(tur, veri):
        return struct.pack(">I", len(veri)) + tur + veri + struct.pack(">I", zlib.crc32(tur + veri) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    ham = b"".join(b"\x00" + b"\xfa\xf9\xf6" * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + parca(b"IHDR", ihdr) + parca(b"IDAT", zlib.compress(ham)) + parca(b"IEND", b"")


def sunucu_baslat(veri, port, ek_env=None):
    env = dict(
        os.environ,
        PANO_VERI=veri,
        PANO_PORT=str(port),
        PANO_ADRES="127.0.0.1",
        PYTHONUTF8="1",
        KHIPU_KISILER="Kişi 1,Kişi 2",
        KHIPU_EKIP="TEST",
        TELEGRAM_CHAT_ID="",
        KHIPU_ODA_BEKLE="0",
    )
    if ek_env:
        env.update(ek_env)
    sv = subprocess.Popen(
        [sys.executable, "-u", os.path.join(KOK, "app.py")],
        cwd=KOK,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/saglik", timeout=1).read()
            return sv
        except OSError:
            time.sleep(0.1)
    sv.terminate()
    raise RuntimeError("Test sunucusu başlamadı")


def test_hatirlat_jeton_maskele():
    sahte_jeton = "987654321:AAFakeSecretTokenValueForTestOnly"
    url = f"https://api.telegram.org/bot{sahte_jeton}/sendMessage"
    maskeli = H.url_maskele(url)
    assert sahte_jeton not in maskeli and "/bot<gizli>/" in maskeli, maskeli

    eski_urlopen = urllib.request.urlopen
    def patlat(req, timeout=15):
        raise urllib.error.URLError(f"bağlantı reddedildi: {req.full_url}")

    urllib.request.urlopen = patlat
    try:
        try:
            H.http_json(url, {"chat_id": "1", "text": "x"}, deneme=1)
            raise AssertionError("http_json hata vermeliydi")
        except RuntimeError as e:
            msg = str(e)
            assert sahte_jeton not in msg, f"Bot jetonu hata mesajına sızdı: {msg}"
            assert "/bot<gizli>/" in msg, msg
    finally:
        urllib.request.urlopen = eski_urlopen


def test_app_birim_yardimcilar():
    gecici = tempfile.mkdtemp(prefix="khipu-kota-unit-")
    eski_veri = os.environ.get("PANO_VERI")
    os.environ["PANO_VERI"] = gecici
    try:
        import app as A

        # 1) IP guard: loopback + Tailscale izinli, genel/LAN red
        for ok_ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1", "100.64.0.1", "100.127.255.254",
                      "::ffff:100.88.12.34", "fd7a:115c:a1e0::42"):
            assert A.kota_ip_izinli(ok_ip), f"İzinli IP reddedildi: {ok_ip}"
        for red_ip in ("198.51.100.10", "192.168.1.5", "10.0.0.5", "100.63.255.255",
                       "100.128.0.1", "2001:db8::1", "gecersiz", ""):
            assert not A.kota_ip_izinli(red_ip), f"İzinsiz IP kabul edildi: {red_ip}"

        # 2) Weekly-exhausted suppression (haftalik == 0 -> etkin kalan 0, engelleyici sıfırlama her zaman haftalık)
        now = 1765760000
        h_kilit = {
            "id": "claude-2", "etiket": "Claude 2", "saglayici": "claude", "sira": 20,
            "durum": "ok", "neden": None,
            "bes_saat": {"kalan": 85, "sifirlama": now + 999999},
            "haftalik": {"kalan": 0, "sifirlama": now + 86400},
            "ek_pencereler": [], "guncellendi": now - 30,
        }
        etk = A.kota_etkin(h_kilit, simdi_z=now, bayat_sn=900)
        assert etk["durum"] == "ok" and etk["kalan"] == 0 and etk["haftalik_kilit"] is True, etk
        assert etk["sifirlama"] == now + 86400, etk

        # 2b) KHIPU_IZINLI_HOSTLAR DNS rebinding koruması
        izinli = frozenset({"khipu.local", "127.0.0.1:3003"})
        assert A.host_izinli_mi("khipu.local", izinli)
        assert A.host_izinli_mi("khipu.local:3003", izinli)
        assert A.host_izinli_mi("127.0.0.1:3003", izinli)
        assert not A.host_izinli_mi("rebind.evil.example:3003", izinli)
        assert not A.host_izinli_mi("", izinli)
        assert A.host_izinli_mi("herhangi.host", frozenset())  # boşsa kapalı (opt-in)

        # 3) Bayatlama (staleness) -> bilinmiyor + bayat=True
        h_bayat = dict(h_kilit, haftalik={"kalan": 70, "sifirlama": now + 86400}, guncellendi=now - 1200)
        etk_b = A.kota_etkin(h_bayat, simdi_z=now, bayat_sn=900)
        assert etk_b["durum"] == "bilinmiyor" and etk_b["bayat"] is True and etk_b["kalan"] is None, etk_b

        # 4) D["arsiv"] üst sınırı (ARSIV_MAX = 500)
        A.D["arsiv"].clear()
        for i in range(A.ARSIV_MAX + 55):
            A.arsive_ekle({"tahta": "gorev", "neden": "eski", "zaman": i})
        assert len(A.D["arsiv"]) == A.ARSIV_MAX == 500, len(A.D["arsiv"])
        assert A.D["arsiv"][0]["zaman"] == 55 and A.D["arsiv"][-1]["zaman"] == A.ARSIV_MAX + 54

        # 5) Socket timeout ve SSE_MAX sabitleri + SSE_MAX doluyken 503
        assert A.Isleyici.timeout == 30
        assert A.SSE_MAX == 64

        sahte_cevap = []
        class SahteIsleyici:
            def cevap(self, kod, govde, tur="application/json; charset=utf-8", ek_baslik=None):
                sahte_cevap.append((kod, govde))

        sahte_kuyruklar = [object() for _ in range(A.SSE_MAX)]
        with A.kilit:
            A.dinleyiciler.update(sahte_kuyruklar)
        try:
            A.Isleyici.akis(SahteIsleyici())
            assert sahte_cevap and sahte_cevap[0][0] == 503, sahte_cevap
        finally:
            with A.kilit:
                for q in sahte_kuyruklar:
                    A.dinleyiciler.discard(q)

        # 6) Epoch-0 sıfırlama düşürme
        h_ep0 = A.kota_hesap_denetle({
            "id": "agy-1", "etiket": "AGY 1", "saglayici": "antigravity",
            "durum": "ok",
            "bes_saat": {"kalan": 97.4, "sifirlama": "1970-01-01T00:00:00Z"},
            "haftalik": {"kalan": 50, "sifirlama": 0},
        })
        assert h_ep0["bes_saat"] == {"kalan": 97, "sifirlama": None}, h_ep0
        assert h_ep0["haftalik"] == {"kalan": 50, "sifirlama": None}, h_ep0
    finally:
        if eski_veri is None:
            os.environ.pop("PANO_VERI", None)
        else:
            os.environ["PANO_VERI"] = eski_veri
        shutil.rmtree(gecici, ignore_errors=True)


def test_http_kota_ve_guvenlik():
    port = bos_port()
    veri = tempfile.mkdtemp(prefix="khipu-kota-http-")
    jeton = "test-kota-jeton-gizli-99"
    onkayit = "claude-1:claude:Claude 1,claude-2:claude:Claude 2,agy-1:antigravity:AGY 1,codex-1:codex:Codex 1"
    sv = sunucu_baslat(veri, port, ek_env={
        "KHIPU_KOTA_HESAPLAR": onkayit,
        "KHIPU_KOTA_BAYAT_SN": "60",
        "KHIPU_KOTA_JETON": jeton,
        "KHIPU_IZINLI_HOSTLAR": f"127.0.0.1:{port},localhost",
    })
    base = f"http://127.0.0.1:{port}"
    try:
        # 1) Güvenlik başlıkları + CSP (/) + DNS rebinding Host reddi
        kod, hdr, body = istek(f"{base}/")
        hdr_l = {k.lower(): v for k, v in hdr.items()}
        assert kod == 200, kod
        assert hdr_l.get("x-content-type-options") == "nosniff", hdr_l
        assert hdr_l.get("x-frame-options") == "DENY", hdr_l
        assert hdr_l.get("referrer-policy") == "no-referrer", hdr_l
        csp = hdr_l.get("content-security-policy", "")
        assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "object-src 'none'" in csp, csp

        kod_rebind, _, _ = istek(f"{base}/api/durum", basliklar={"Host": "rebind.saldirgan.example"})
        assert kod_rebind == 403, f"İzinsiz Host engellenmedi: {kod_rebind}"

        # 2) Ön-kayıtlı hesaplar ilk açılışta sırayla 'bilinmiyor' görünmeli
        kod, _, body = istek(f"{base}/api/kota")
        assert kod == 200
        j = json.loads(body)
        assert j["bayat_sn"] == 60
        assert [h["id"] for h in j["hesaplar"]] == ["claude-1", "claude-2", "agy-1", "codex-1"], j
        assert all(h["durum"] == "bilinmiyor" for h in j["hesaplar"]), j

        # 3) CSRF koruması: cross-site ve Origin uyuşmazlığı 403
        kod, _, _ = istek(f"{base}/api/islem", metod="POST", govde={"tip": "kart_ekle"},
                          basliklar={"Sec-Fetch-Site": "cross-site"})
        assert kod == 403, f"Sec-Fetch-Site cross-site engellenmedi: {kod}"

        kod, _, _ = istek(f"{base}/api/kota", metod="POST", govde={"hesaplar": []},
                          basliklar={"Origin": "https://saldirgan.example", "Authorization": f"Bearer {jeton}"})
        assert kod == 403, f"Origin uyuşmazlığı engellenmedi: {kod}"

        kod, _, _ = istek(f"{base}/api/islem", metod="POST", govde={"tip": "kart_ekle"},
                          basliklar={"Origin": "null"})
        assert kod == 403, f"Origin: null engellenmedi: {kod}"

        # Aynı kaynak (same-origin) Origin kabul edilmeli
        kod, _, _ = istek(f"{base}/api/serit", metod="POST",
                          govde={"kim": "Test", "metin": "Aynı kaynak deneme"},
                          basliklar={"Origin": f"http://127.0.0.1:{port}"})
        assert kod == 201, f"Same-origin reddedildi: {kod}"

        # 4) /api/kota jeton kimlik doğrulaması (Bearer ve X-Kota-Jeton)
        ornek_push = {
            "mod": "birlestir",
            "hesaplar": [
                {
                    "id": "claude-1", "saglayici": "claude", "durum": "ok",
                    "bes_saat": None,
                    "haftalik": {"kalan": 95, "sifirlama": int(time.time()) + 86400},
                },
                {
                    "id": "claude-2", "saglayici": "claude", "durum": "ok",
                    "bes_saat": {"kalan": 80, "sifirlama": int(time.time()) + 3600},
                    "haftalik": {"kalan": 0, "sifirlama": int(time.time()) + 43200},
                },
            ],
        }
        kod, _, _ = istek(f"{base}/api/kota", metod="POST", govde=ornek_push)
        assert kod == 401, f"Jetonsuz POST /api/kota 401 dönmeliydi: {kod}"
        kod, _, _ = istek(f"{base}/api/kota", metod="POST", govde=ornek_push,
                          basliklar={"Authorization": "Bearer yanlis-jeton"})
        assert kod == 401, kod

        # Yanlış Content-Type -> 415
        kod, _, _ = istek(f"{base}/api/kota", metod="POST",
                          govde=json.dumps(ornek_push),
                          basliklar={"Authorization": f"Bearer {jeton}", "Content-Type": "text/plain"})
        assert kod == 415, f"text/plain 415 dönmeliydi: {kod}"

        # >32 KiB gövde -> 413
        buyuk = b" " * (33 * 1024)
        kod, _, _ = istek(f"{base}/api/kota", metod="POST", govde=buyuk,
                          basliklar={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"})
        assert kod == 413, f">32 KiB gövde 413 dönmeliydi: {kod}"

        # Başlangıç sürümünü al (kota güncellemesi D["surum"]'u artırmamalı!)
        _, _, d0_b = istek(f"{base}/api/durum")
        surum0 = json.loads(d0_b)["surum"]

        # SSE dinleyicisi aç: kota push geldiğinde sürüm artmadan yeni kota gelmeli
        sse_olaylar = []
        sse_baslik = {}
        sse_hazir = threading.Event()
        sse_dur = threading.Event()

        def sse_oku():
            req = urllib.request.Request(f"{base}/api/akis")
            try:
                with urllib.request.urlopen(req, timeout=8) as r:
                    sse_baslik.update({k.lower(): v for k, v in r.headers.items()})
                    while not sse_dur.is_set():
                        satir = r.readline().decode("utf-8", "replace")
                        if not satir:
                            break
                        if satir.startswith("data: "):
                            sse_olaylar.append(json.loads(satir[6:]))
                            sse_hazir.set()
                            if len(sse_olaylar) >= 2:
                                break
            except OSError:
                pass

        t_sse = threading.Thread(target=sse_oku, daemon=True)
        t_sse.start()
        assert sse_hazir.wait(4), "SSE ilk verisi gelmedi"
        assert sse_baslik.get("x-frame-options") == "DENY", sse_baslik
        assert sse_baslik.get("x-content-type-options") == "nosniff", sse_baslik
        assert sse_baslik.get("referrer-policy") == "no-referrer", sse_baslik

        # Geçerli Bearer push -> 200 + SSE yayını + sürüm DEĞİŞMEMELİ
        kod, _, body = istek(f"{base}/api/kota", metod="POST", govde=ornek_push,
                             basliklar={"Authorization": f"Bearer {jeton}"})
        assert kod == 200, (kod, body)
        yanit = json.loads(body)
        assert yanit["ok"] and yanit["degisti"] is True

        # İkinci SSE çerçevesini bekle
        t_sse.join(timeout=3)
        sse_dur.set()
        assert len(sse_olaylar) >= 2, f"SSE kota yayını gelmedi: {len(sse_olaylar)}"
        assert sse_olaylar[1]["surum"] == surum0, "Kota yayını D.surum'u artırdı!"
        k_map = {h["id"]: h for h in sse_olaylar[1]["kota"]["hesaplar"]}
        assert k_map["claude-1"]["haftalik"]["kalan"] == 95
        assert k_map["claude-1"]["etiket"] == "Claude 1"  # ön-kayıtlı etiket korundu

        # Yavaş toplayıcı saati gönderilse bile sunucu taze simdi() damgalamalı; birleştirme diğer hesapları ezmemeli
        kod, _, body = istek(f"{base}/api/kota", metod="POST", govde={
            "id": "codex-1", "saglayici": "codex", "durum": "ok",
            "bes_saat": None, "haftalik": {"kalan": 99, "sifirlama": int(time.time()) + 500000},
            "guncellendi": int(time.time()) - 3600,
        }, basliklar={"X-Kota-Jeton": jeton})
        assert kod == 200, (kod, body)
        _, _, kb = istek(f"{base}/api/kota")
        kj = json.loads(kb)
        assert [h["id"] for h in kj["hesaplar"]] == ["claude-1", "claude-2", "agy-1", "codex-1"]
        km = {h["id"]: h for h in kj["hesaplar"]}
        assert km["claude-1"]["haftalik"]["kalan"] == 95
        assert km["codex-1"]["haftalik"]["kalan"] == 99
        assert abs(km["codex-1"]["guncellendi"] - kj["sunucu_z"]) <= 5, "Sunucu taze saat damgalamadı!"
        assert km["agy-1"]["durum"] == "bilinmiyor"

        # Geçici hata (rate_limited) son geçerli okumayı ve guncellendi'yi korumalı; auth_expired hemen temizlemeli
        onceki_gunc = km["claude-1"]["guncellendi"]
        kod, _, _ = istek(f"{base}/api/kota", metod="POST", govde={
            "id": "claude-1", "saglayici": "claude", "durum": "bilinmiyor", "neden": "rate_limited",
            "bes_saat": None, "haftalik": None,
        }, basliklar={"X-Kota-Jeton": jeton})
        assert kod == 200
        km_gecici = {h["id"]: h for h in json.loads(istek(f"{base}/api/kota")[2])["hesaplar"]}
        assert km_gecici["claude-1"]["durum"] == "ok", km_gecici["claude-1"]
        assert km_gecici["claude-1"]["haftalik"]["kalan"] == 95, km_gecici["claude-1"]
        assert km_gecici["claude-1"]["guncellendi"] == onceki_gunc, km_gecici["claude-1"]
        assert km_gecici["claude-1"]["neden"] == "rate_limited", km_gecici["claude-1"]

        kod, _, _ = istek(f"{base}/api/kota", metod="POST", govde={
            "id": "claude-1", "saglayici": "claude", "durum": "bilinmiyor", "neden": "auth_expired",
            "bes_saat": None, "haftalik": None,
        }, basliklar={"X-Kota-Jeton": jeton})
        assert kod == 200
        km_auth = {h["id"]: h for h in json.loads(istek(f"{base}/api/kota")[2])["hesaplar"]}
        assert km_auth["claude-1"]["durum"] == "bilinmiyor" and km_auth["claude-1"]["haftalik"] is None, km_auth["claude-1"]

        # Sonraki testler için claude-1'i tekrar 95'e getir
        kod, _, _ = istek(f"{base}/api/kota", metod="POST", govde={
            "id": "claude-1", "saglayici": "claude", "durum": "ok",
            "bes_saat": None, "haftalik": {"kalan": 95, "sifirlama": int(time.time()) + 86400},
        }, basliklar={"X-Kota-Jeton": jeton})
        assert kod == 200

        # ?bicim=metin haftalık kilit bastırmasını göstermeli
        kod, _, tb = istek(f"{base}/api/kota?bicim=metin")
        assert kod == 200
        metin = tb.decode("utf-8")
        assert "Claude 1" in metin and "%95" in metin, metin
        assert "Claude 2" in metin and "haftalık tükendi" in metin, metin
        assert "AGY 1" in metin and "bilinmiyor" in metin, metin

        # 5) Sıkı şema / bilinmeyen alan / gizli veri reddi
        kotu_girdiler = [
            # Bilinmeyen alan (token / email)
            {"id": "claude-1", "saglayici": "claude", "token": "gizli", "durum": "ok"},
            {"id": "claude-1", "saglayici": "claude", "email": "ornek@example.com", "durum": "ok"},
            # Pencere içinde bilinmeyen alan
            {"id": "claude-1", "saglayici": "claude", "bes_saat": {"kalan": 50, "raw": "x"}},
            # Etikette e-posta / JWT / API anahtarı / IP
            {"id": "x1", "etiket": "ornek@example.com", "saglayici": "claude"},
            {"id": "x2", "etiket": "eyJhbGciOiJIUzI1NiJ9", "saglayici": "claude"},
            {"id": "x3", "etiket": "sk-testsecret1234", "saglayici": "claude"},
            {"id": "x4", "etiket": "198.51.100.10", "saglayici": "claude"},
            # Geçersiz ID / sağlayıcı / durum / neden / bool yüzde
            {"id": "Bad ID!", "etiket": "Bad", "saglayici": "claude"},
            {"id": "x5", "etiket": "X5", "saglayici": "bilinmeyen"},
            {"id": "x6", "etiket": "X6", "saglayici": "claude", "durum": "bozuk"},
            {"id": "x7", "etiket": "X7", "saglayici": "claude", "neden": "ornek@example.com"},
            {"id": "x8", "etiket": "X8", "saglayici": "claude", "bes_saat": {"kalan": True}},
            # >32 hesap
            {"mod": "birlestir", "hesaplar": [
                {"id": f"h-{i}", "etiket": f"H {i}", "saglayici": "claude"} for i in range(33)
            ]},
        ]
        for kg in kotu_girdiler:
            kod, _, _ = istek(f"{base}/api/kota", metod="POST", govde=kg,
                              basliklar={"Authorization": f"Bearer {jeton}"})
            assert kod == 400, f"Kötü kota girdisi kabul edildi ({kod}): {kg}"

        # 6) kota.json atomik kalıcılık + pano.json'a karışmama
        kota_dosya = os.path.join(veri, "kota.json")
        assert os.path.isfile(kota_dosya), "kota.json yazılmadı"
        pano_dosya = os.path.join(veri, "pano.json")
        if os.path.isfile(pano_dosya):
            pano_txt = pathlib.Path(pano_dosya).read_text(encoding="utf-8")
            assert '"claude-1"' not in pano_txt, "Kota verisi pano.json'a sızdı!"

        # 7) tuval_gorsel_al(): geçersiz tahtada diske yetim dosya yazmamalı
        kod, _, _ = istek(
            f"{base}/api/tuval/gorsel?tahta=gorev&ad=deneme.png",
            metod="POST",
            govde=sahte_png(),
            basliklar={"Content-Type": "image/png"},
        )
        assert kod == 400, f"Geçersiz tahtada görsel kabul edildi: {kod}"
        gorsel_dizin = os.path.join(veri, "tuval_gorsel")
        if os.path.isdir(gorsel_dizin):
            assert not os.listdir(gorsel_dizin), f"Yetim görsel dosyası kaldı: {os.listdir(gorsel_dizin)}"

        # 8) dosya_al(): kontrol karakterleri (< 0x20) dosya adından temizlenmeli
        kod, _, body = istek(
            f"{base}/api/dosya?ad=rapor%0d%0a%07.txt&kim=Test&aciklama=Deneme",
            metod="POST",
            govde=b"merhaba",
            basliklar={"Content-Type": "application/octet-stream"},
        )
        assert kod == 201, (kod, body)
        _, _, db = istek(f"{base}/api/durum")
        dosyalar = json.loads(db)["tahtalar"]["dosya"]["dosyalar"]
        assert dosyalar and dosyalar[0]["ad"] == "rapor.txt", dosyalar[0]

        # 9) Sunucu yeniden başlatılınca kota.json geri yüklenmeli
        sv.terminate()
        sv.wait(5)
        sv = sunucu_baslat(veri, port, ek_env={
            "KHIPU_KOTA_HESAPLAR": onkayit,
            "KHIPU_KOTA_BAYAT_SN": "60",
            "KHIPU_KOTA_JETON": jeton,
        })
        kod, _, kb2 = istek(f"{base}/api/kota")
        assert kod == 200
        km2 = {h["id"]: h for h in json.loads(kb2)["hesaplar"]}
        assert km2["claude-1"]["haftalik"]["kalan"] == 95 and km2["codex-1"]["haftalik"]["kalan"] == 99, km2
    finally:
        sv.terminate()
        sv.wait(5)
        shutil.rmtree(veri, ignore_errors=True)


def test_toplayici_ayristiricilar_ve_guvenlik():
    gecici = tempfile.mkdtemp(prefix="khipu-collector-test-")
    try:
        # 1) Claude Ultra (five_hour=null, seven_day aktif + ek limit)
        c_res = T.claude_yanit_coz({
            "five_hour": None,
            "seven_day": {"utilization": 5.0, "resets_at": "2026-12-21T20:00:00Z"},
            "seven_day_sonnet": {"utilization": 18.0, "resets_at": "2026-12-21T20:00:00Z"},
        })
        assert c_res["bes_saat"] is None, c_res
        assert c_res["haftalik"]["kalan"] == 95 and c_res["haftalik"]["sifirlama"] > 1700000000, c_res
        assert len(c_res["ek_pencereler"]) == 1 and c_res["ek_pencereler"][0]["kalan"] == 82, c_res

        # 2) Codex Pro 200 (primary_window = 604800 sn -> haftalik, bes_saat=None!)
        x_pro = T.codex_yanit_coz({
            "plan_type": "pro",
            "rate_limit": {
                "primary_window": {"used_percent": 1, "limit_window_seconds": 604800, "reset_at": 1766300000},
                "secondary_window": None,
            },
        }, simdi_z=1765760000)
        assert x_pro["bes_saat"] is None, f"Pro 200 7-gün penceresi yanlışlıkla bes_saat oldu: {x_pro}"
        assert x_pro["haftalik"] == {"kalan": 99, "sifirlama": 1766300000}, x_pro

        # Standart Codex (5h primary + 7d secondary)
        x_std = T.codex_yanit_coz({
            "rate_limit": {
                "primary_window": {"used_percent": 30, "limit_window_seconds": 18000, "reset_at": 1765778000},
                "secondary_window": {"used_percent": 60, "limit_window_seconds": 604800, "reset_at": 1766300000},
            },
        }, simdi_z=1765760000)
        assert x_std["bes_saat"]["kalan"] == 70 and x_std["haftalik"]["kalan"] == 40, x_std

        # 3) Antigravity: Gemini havuz min + Claude-in-AGY ek pencere + epoch-0 düşürme
        a_res = T.antigravity_yanit_coz({
            "models": {
                "gemini-2.5-pro": {
                    "displayName": "Gemini 2.5 Pro",
                    "quotaInfo": {"remainingFraction": 0.97, "resetTime": "2026-12-15T04:19:00Z"},
                },
                "gemini-2.5-flash": {
                    "displayName": "Gemini 2.5 Flash",
                    "quotaInfo": {"remainingFraction": 1.0, "resetTime": "1970-01-01T00:00:00Z"},
                },
                "claude-sonnet": {
                    "displayName": "Claude Sonnet",
                    "quotaInfo": {"remainingFraction": 1.0, "resetTime": "1970-01-01T00:00:00Z"},
                },
            }
        })
        assert a_res["bes_saat"]["kalan"] == 97 and a_res["bes_saat"]["sifirlama"] is not None, a_res
        assert a_res["haftalik"] is None
        assert len(a_res["ek_pencereler"]) == 1
        assert a_res["ek_pencereler"][0] == {"ad": "Claude (AGY)", "kalan": 100, "sifirlama": None}, a_res

        # 4) Salt-okunur kanıtı (mtime ve sha256 değişmemeli) + 401/expired + in-memory AGY
        claude_f = pathlib.Path(gecici) / "claude_creds.json"
        claude_f.write_text(json.dumps({
            "claudeAiOauth": {"accessToken": "sk-ant-fake-token", "expiresAt": int((time.time() + 3600) * 1000)}
        }), encoding="utf-8")
        claude_exp_f = pathlib.Path(gecici) / "claude_exp.json"
        claude_exp_f.write_text(json.dumps({
            "claudeAiOauth": {"accessToken": "sk-ant-expired", "expiresAt": 0}
        }), encoding="utf-8")
        codex_f = pathlib.Path(gecici) / "codex_auth.json"
        codex_f.write_text(json.dumps({
            "tokens": {"access_token": "fake-codex-jwt", "account_id": "acct-test-1"}
        }), encoding="utf-8")
        agy_f = pathlib.Path(gecici) / "acp_token.json"
        agy_f.write_text(json.dumps({
            "refresh_token": "1//fake-refresh", "client_id": "fake-cid", "client_secret": "fake-csec"
        }), encoding="utf-8")
        agy_t3_f = pathlib.Path(gecici) / "antigravity-oauth-token"
        agy_t3_f.write_text(json.dumps({
            "token": {
                "access_token": "ya29.fake-nested-t3-token",
                "expiry": "2099-01-01T00:00:00Z",
            }
        }), encoding="utf-8")

        onceki_ozet = {
            str(p): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in (claude_f, claude_exp_f, codex_f, agy_f, agy_t3_f)
        }

        cagrilar = []

        def sahte_http(url, *, metod="GET", basliklar=None, govde_bayt=None, **ek):
            cagrilar.append((metod, url, dict(basliklar or {})))
            if url == T.CLAUDE_USAGE_URL:
                assert basliklar.get("anthropic-beta") == "oauth-2025-04-20"
                assert "claude-code/" in (basliklar.get("User-Agent") or "")
                return {"five_hour": None, "seven_day": {"utilization": 22, "resets_at": "2026-12-20T00:00:00Z"}}
            if url == T.CODEX_USAGE_URL:
                assert basliklar.get("OpenAI-Beta") == "codex-1"
                assert basliklar.get("Chatgpt-Account-Id") == "acct-test-1"
                return {"rate_limit": {"primary_window": {"used_percent": 12, "limit_window_seconds": 604800, "reset_at": 1766300000}}}
            if url == T.GOOGLE_TOKEN_URL:
                return {"access_token": "ya29.fake-in-memory-access", "expires_in": 3600}
            if url == T.AGY_LOAD_URL:
                return {"cloudaicompanionProject": "proj-demo-1"}
            if url == T.AGY_MODELS_URL:
                return {"models": {"gemini-2.5-pro": {"quotaInfo": {"remainingFraction": 0.88, "resetTime": "2026-12-15T12:00:00Z"}}}}
            raise AssertionError(f"Beklenmeyen URL: {url}")

        ayar = {
            "khipu_url": "http://127.0.0.1:3003",
            "hesaplar": [
                {"id": "claude-1", "etiket": "Claude 1", "saglayici": "claude", "sira": 10, "kimlik_dosyasi": str(claude_f)},
                {"id": "claude-exp", "etiket": "Claude Exp", "saglayici": "claude", "sira": 15, "kimlik_dosyasi": str(claude_exp_f)},
                {"id": "codex-1", "etiket": "Codex 1", "saglayici": "codex", "sira": 20, "kimlik_dosyasi": str(codex_f)},
                {"id": "agy-1", "etiket": "AGY 1", "saglayici": "antigravity", "sira": 30, "kimlik_dosyasi": str(agy_f)},
                {"id": "agy-t3", "etiket": "AGY T3", "saglayici": "antigravity", "sira": 35, "kimlik_dosyasi": str(agy_t3_f)},
            ],
        }
        onbellek = {}
        gc = T.GeriCekilme()
        payload = T.payload_olustur(ayar, http_fn=sahte_http, bellek_onbellek=onbellek, geri_cekilme=gc)
        hmap = {h["id"]: h for h in payload["hesaplar"]}
        assert hmap["claude-1"]["durum"] == "ok" and hmap["claude-1"]["haftalik"]["kalan"] == 78
        assert hmap["claude-exp"]["durum"] == "bilinmiyor" and hmap["claude-exp"]["neden"] == "auth_expired"
        assert hmap["codex-1"]["durum"] == "ok" and hmap["codex-1"]["haftalik"]["kalan"] == 88 and hmap["codex-1"]["bes_saat"] is None
        assert hmap["agy-1"]["durum"] == "ok" and hmap["agy-1"]["bes_saat"]["kalan"] == 88
        assert hmap["agy-t3"]["durum"] == "ok" and hmap["agy-t3"]["bes_saat"]["kalan"] == 88
        # agy-t3 geçerli nested access_token kullandığı için oauth2/token yalnız 1 kez (agy-1 için) çağrılmış olmalı
        assert sum(1 for _, u, _ in cagrilar if u == T.GOOGLE_TOKEN_URL) == 1, cagrilar

        # Çıktıda tek bir jeton veya dosya yolu sızıntısı olmamalı
        metin_payload = json.dumps(payload, ensure_ascii=False)
        for sir in ("sk-ant-", "fake-codex-jwt", "fake-refresh", "fake-csec", "ya29.", gecici):
            assert sir not in metin_payload, f"Çıktıya gizli bilgi sızdı ({sir}): {metin_payload}"

        # Diskteki hiçbir kimlik dosyasına dokunulmamış olmalı!
        for p in (claude_f, claude_exp_f, codex_f, agy_f, agy_t3_f):
            simdi_ozet = (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            assert simdi_ozet == onceki_ozet[str(p)], f"Kimlik dosyası değiştirildi: {p}"

        # 5) 401 ve 429 üstel geri çekilme (5m -> 15m -> 30m)
        def http_401(url, **ek):
            raise T.UstIstekHatasi("auth_expired", http_kod=401)

        r401 = T.hesap_topla(ayar["hesaplar"][0], http_fn=http_401)
        assert r401["durum"] == "bilinmiyor" and r401["neden"] == "auth_expired", r401

        gc2 = T.GeriCekilme()
        sayac = [0]

        def http_429(url, **ek):
            sayac[0] += 1
            raise T.UstIstekHatasi("rate_limited", http_kod=429)

        t0 = 1765760000
        r1 = T.hesap_topla(ayar["hesaplar"][0], http_fn=http_429, geri_cekilme=gc2, simdi_z=t0)
        assert r1["durum"] == "bilinmiyor" and r1["neden"] == "rate_limited" and sayac[0] == 1
        # 5 dk dolmadan tekrar çağrılırsa üst uca gitmeden atlamalı
        r2 = T.hesap_topla(ayar["hesaplar"][0], http_fn=http_429, geri_cekilme=gc2, simdi_z=t0 + 120)
        assert r2["neden"] == "rate_limited" and sayac[0] == 1, "Backoff süresinde gereksiz istek atıldı"
        # 5 dk sonra 2. 429 -> 15 dk (900 sn) geri çekilme
        r3 = T.hesap_topla(ayar["hesaplar"][0], http_fn=http_429, geri_cekilme=gc2, simdi_z=t0 + 301)
        assert r3["neden"] == "rate_limited" and sayac[0] == 2
        assert gc2.bekleniyor_mu("claude-1", simdi_z=t0 + 301 + 800)
        # 15 dk sonra 3. 429 -> 30 dk (1800 sn) geri çekilme
        r4 = T.hesap_topla(ayar["hesaplar"][0], http_fn=http_429, geri_cekilme=gc2, simdi_z=t0 + 1205)
        assert r4["neden"] == "rate_limited" and sayac[0] == 3
        assert gc2.bekleniyor_mu("claude-1", simdi_z=t0 + 1205 + 1700)

        # 6) Upstream güvenlik: izin listesi dışı host / http / yönlendirme / >64 KiB gövde
        for yasak_url in (
            "http://api.anthropic.com/api/oauth/usage",
            "https://evil.example/api/oauth/usage",
            "https://169.254.169.254/latest/meta-data/",
            "https://127.0.0.1:3003/api/durum",
        ):
            try:
                T.ust_url_denetle(yasak_url)
                raise AssertionError(f"Yasak URL kabul edildi: {yasak_url}")
            except T.UstIstekHatasi:
                pass

        # >64 KiB yanıt gövdesi reddedilmeli
        class BuyukAcici:
            def open(self, req, timeout=10):
                return io.BytesIO(b"{" + b" " * (T.UST_MAX_YANIT + 10) + b"}")

        try:
            T.ust_http_json(T.CLAUDE_USAGE_URL, acici=BuyukAcici())
            raise AssertionError("64 KiB üstü yanıt kabul edildi")
        except T.UstIstekHatasi as e:
            assert e.neden == "probe_failed"

        # NoRedirectHandler 302'yi reddetmeli
        h = T.NoRedirectHandler()
        try:
            h.redirect_request(urllib.request.Request(T.CLAUDE_USAGE_URL), None, 302, "Found", {}, "https://evil.example/")
            raise AssertionError("302 yönlendirme engellenmedi")
        except urllib.error.HTTPError as e:
            assert e.code == 302

        # 7) CLI --kuru kuru çalışma testi (ağa çıkmadan eksik/süresi dolmuş dosyalarla temiz JSON üretmeli)
        ayar_f = pathlib.Path(gecici) / "ayar.json"
        ayar_f.write_text(json.dumps({
            "khipu_url": "http://127.0.0.1:3003",
            "hesaplar": [
                {"id": "claude-exp", "etiket": "Claude Exp", "saglayici": "claude", "sira": 10, "kimlik_dosyasi": str(claude_exp_f)},
                {"id": "agy-yok", "etiket": "AGY Yok", "saglayici": "antigravity", "sira": 20, "kimlik_dosyasi": str(pathlib.Path(gecici) / "yok.json")},
            ],
        }), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, os.path.join(KOK, "khipu_kota_toplayici.py"), "--ayar", str(ayar_f), "--kuru"],
            capture_output=True, text=True, encoding="utf-8", timeout=10, check=True,
        )
        kuru_j = json.loads(proc.stdout)
        assert kuru_j["mod"] == "birlestir" and len(kuru_j["hesaplar"]) == 2, kuru_j
        assert kuru_j["hesaplar"][0]["neden"] == "auth_expired"
        assert kuru_j["hesaplar"][1]["neden"] == "offline"
        assert "sk-ant-" not in proc.stdout and gecici not in proc.stdout

        # 8) ID temizleme + beklenmeyen istisna izolasyonu (tek bozuk hesap tüm yığını çökertmemeli)
        assert T.temiz_hesap_id("Claude.1") == "claude-1"
        assert T.temiz_hesap_id("!!!") is None

        def bozuk_http(url, **ek):
            if url == T.CLAUDE_USAGE_URL:
                raise RuntimeError("beklenmeyen ayrıştırma hatası")
            return ["liste-ama-sozluk-degil"]

        karisik_ayar = {
            "hesaplar": [
                {"id": "!!!", "etiket": "Atlanmali", "saglayici": "claude", "kimlik_dosyasi": str(claude_f)},
                {"id": "gecersiz-sag", "etiket": "Atlanmali 2", "saglayici": "bilinmeyen", "kimlik_dosyasi": str(claude_f)},
                {"id": "bos-sag", "etiket": "Atlanmali 3", "saglayici": "", "kimlik_dosyasi": str(claude_f)},
                {"id": "Claude.1", "etiket": "Claude Nokta", "saglayici": "claude", "sira": "bozuk", "kimlik_dosyasi": str(claude_f)},
                {"id": "uzun-hesap-kimligi-otuz-karakter", "etiket": "yasak@example.com", "saglayici": "antigravity", "kimlik_dosyasi": str(agy_f)},
            ]
        }
        kp = T.payload_olustur(karisik_ayar, http_fn=bozuk_http)
        assert [h["id"] for h in kp["hesaplar"]] == ["claude-1", "uzun-hesap-kimligi-otuz-karakter"], kp
        assert len(kp["hesaplar"][1]["etiket"]) <= 24 and kp["hesaplar"][1]["etiket"] == "uzun-hesap-kimligi-otuz-", kp
        assert all(h["durum"] == "bilinmiyor" and h["neden"] == "probe_failed" for h in kp["hesaplar"]), kp
    finally:
        shutil.rmtree(gecici, ignore_errors=True)


def main():
    test_hatirlat_jeton_maskele()
    test_app_birim_yardimcilar()
    test_http_kota_ve_guvenlik()
    test_toplayici_ayristiricilar_ve_guvenlik()
    print("Kota, güvenlik, toplayıcı ve hatırlatıcı testleri: hepsi geçti.")


if __name__ == "__main__":
    main()
