#!/usr/bin/env python3
"""Khipu: ofis tahtası gibi ortak not panosu.

Yalnız standart kitaplık. Durum tek JSON dosyasında (/veri/pano.json),
değişiklikler tüm açık ekranlara SSE ile anında gider. Ajanlar yalnız
şeride yazar (POST /api/serit), tahtayı düz metin okur (GET /api/metin).
"""
import datetime
import hmac
from html import escape as html_kacis
import ipaddress
import json
import math
import os
import queue
import re
import shutil
import signal
import struct
import sys
import threading
import time
import unicodedata
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

PORT = int(os.environ.get("PANO_PORT", "3003"))
ADRES = os.environ.get("PANO_ADRES", "0.0.0.0")
VERI = os.environ.get("PANO_VERI", "/veri")
# kişi sütunları yalnız ilk kurulumda kullanılır; sonra tahtadan değiştirilir
KISILER = [a.strip() for a in os.environ.get("KHIPU_KISILER", "Kişi 1,Kişi 2,Kişi 3").split(",") if a.strip()]
EKIP = os.environ.get("KHIPU_EKIP", "EKİP")
STATIK = os.path.dirname(os.path.abspath(__file__))
DOSYA = os.path.join(VERI, "pano.json")
GUNLUK = os.path.join(VERI, "gunluk")
OLAY_DOSYA = os.path.join(VERI, "olaylar.jsonl")
OLAY_MAX = 5000
ODA_DOSYA = os.path.join(VERI, "oda.jsonl")
ODA_MAX = 2000
ODA_EKRAN = 80
ODA_HARF = 1200
ODA_AJAN_TUR_MAX = 4
def _float_env(ad, varsayilan):
    ham = os.environ.get(ad)
    if ham is None or not str(ham).strip():
        return varsayilan
    try:
        return max(0.0, float(ham))
    except ValueError:
        return varsayilan


ODA_AJAN_BEKLE = _float_env("KHIPU_ODA_BEKLE", 2.0)
ODA_AJAN_HARF = int(_float_env("KHIPU_ODA_AJAN_HARF", 700))   # ajan mesajı kısa olsun (insan: ODA_HARF)
ODA_AJAN_ZAMAN_ASIMI = int(_float_env("KHIPU_AJAN_ZAMAN_ASIMI", 90))
# Sınırı aşan mesaj reddedilmez: tamamı .md oda ekine konur, mesajda baştan bir kesit kalır.
ODA_UZUN_MAX = int(_float_env("KHIPU_ODA_UZUN_MAX", 200000))
ODA_UZUN_EK_AD = "mesajin-tamami.md"
# Köprü (otomatik yanıt) dışındaki ajan yazımı = insanın kendi ajanına verdiği doğrudan istek.
# Tur kilidine takılmaz; yine de kaçak döngüye karşı ajan başına pencere sınırı var.
ODA_DOGRUDAN_MAX = int(_float_env("KHIPU_ODA_DOGRUDAN_MAX", 8))
ODA_DOGRUDAN_PENCERE = 600
ODA_KOPRU_PENCERE = 150          # köprü "düşünüyor" dedikten sonra bu kadar sn içinde gelen yazım otomatik sayılır
ODA_SISTEM_ARALIK = 120          # köprünün hata/zaman aşımı bildirimi: ajan başına bu kadar sn'de bir
ODA_SSE_MAX = 32
ODA_ETIKETLER = ("bilgi", "soru", "karar", "uyari")
TZ = datetime.timezone(datetime.timedelta(hours=3))

SUTUN_KAP = 10         # tahta gibi: sütun dolunca bir şey silinir
ASKIDA_KAP = 8
AJAN_SUTUN = "ajanlar" # ajan görev/dosya havuzu (tahta sütunu değil, ayrı düğmede)
AJAN_HAVUZ_KAP = 50
KAPALI_GORUNUR = 12    # bitti / vazgeçtik: fazlası sessizce arşive
ALT = ("askida", "bitti", "vazgectik")
ALT_AD = {"askida": "Askıda", "bitti": "Bitti", "vazgectik": "Vazgeçtik"}
SUTUN_MAX = 6
KART_HARF = 90
TARIH_HARF = 25
SUTUN_HARF = 20
SERIT_HARF = 200
SERIT_MAX = 30
SERIT_OMUR = 72 * 3600
CIZIM_MAX = 800
NOKTA_MAX = 4000
YAZI_HARF = 60
KART_RENK = ("sari", "yesil", "mavi", "pembe")
CIZIM_RENK = ("siyah", "kirmizi", "mavi", "yesil")
MAX_GOVDE = 1024 * 1024
DOSYA_DIZIN = os.path.join(VERI, "dosyalar")
DOSYA_MAX = 50 * 1024 * 1024          # tek dosya
DOSYA_TOPLAM = 3 * 1024 ** 3           # sunucu diski dar: toplam sınır
ACIKLAMA_HARF = 70
BAGLANTI_HARF = 2000                   # bağlantı (Drive klasörü vb.): yalnız adres saklanır, içerik indirilmez
# Tarayıcıda açılabilen türler (gerisi indirilir; yükleme her türü kabul eder).
# Kod/yapılandırma dosyaları bilerek text/plain sunulur: HTML/SVG/JS çalışmaz, yalnız okunur.
METIN_UZANTI = (
    ".txt .md .markdown .rst .csv .tsv .json .jsonl .ndjson .geojson .ipynb .log .out .err "
    ".py .pyi .js .mjs .cjs .ts .tsx .jsx .vue .svelte .astro .html .htm .css .scss .sass .less "
    ".java .kt .kts .scala .groovy .gradle .go .rs .c .h .cc .cpp .cxx .hpp .hh .cs .fs .vb .swift .m .mm "
    ".rb .php .pl .pm .lua .r .jl .dart .ex .exs .erl .hs .clj .elm .zig .nim .sol "
    ".sh .bash .zsh .fish .ps1 .psm1 .bat .cmd .sql .prisma .graphql .gql .proto "
    ".yaml .yml .toml .ini .cfg .conf .env .properties .xml .xsd .plist .tf .tfvars .hcl .nix "
    ".diff .patch .gitignore .dockerignore .editorconfig .lock .srt .vtt .tex .bib"
).split()
GORUNTULENIR = {
    ".pdf": "application/pdf",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".avif": "image/avif", ".bmp": "image/bmp", ".ico": "image/x-icon",
    ".svg": "image/svg+xml",   # CSP sandbox altında: betik çalışmaz
    ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".m4v": "video/mp4",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".oga": "audio/ogg",
    ".m4a": "audio/mp4", ".flac": "audio/flac", ".opus": "audio/ogg",
    **{u: "text/plain; charset=utf-8" for u in METIN_UZANTI},
}
# Uzantısız ama metin olan bilinen adlar
METIN_ADLAR = {"dockerfile", "makefile", "procfile", "readme", "license", "changelog", "jenkinsfile",
               "vagrantfile", "gemfile", "rakefile", "caddyfile", "justfile", "codeowners"}
# Oda ekleri: Dosyalar'dan ayrı, geçici. Kayıt (ad, boyut, kim, saat) sohbet geçmişinde kalır;
# dosyanın kendisi ODA_EK_GUN gün sonra ya da alan dolunca (en eskiden başlayarak) diskten silinir.
ODA_EK_DIZIN = os.path.join(VERI, "oda_ekler")
ODA_EK_MAX = 10                                               # bir mesaja en çok bu kadar dosya
ODA_EK_GUN = int(_float_env("KHIPU_ODA_EK_GUN", 14))
ODA_EK_TOPLAM = int(_float_env("KHIPU_ODA_EK_MB", 1024)) * 1024 * 1024
ODA_EK_BEKLE_SN = 3600                                        # yüklenip mesaja bağlanmayan ek bu kadar sonra silinir
ODA_EK_BEKLEYEN = {}                                          # id -> {"ad", "boyut", "z", "kim"}


def goruntulenir_tur(ad):
    """Dosya adından tarayıcıda açılacak türü bulur; açılmayacaksa None (indirilir)."""
    ad = str(ad or "")
    uz = os.path.splitext(ad)[1].lower()
    if uz in GORUNTULENIR:
        return GORUNTULENIR[uz]
    if not uz or ad.startswith("."):
        kok = os.path.basename(ad).lower().lstrip(".")
        if kok in METIN_ADLAR or ("." + kok) in METIN_UZANTI:
            return "text/plain; charset=utf-8"
    return None
COP_MAX = 30
DOSYA_KUTU = {"arsiv": "Arşiv", "cop": "Çöp"}   # dosyalar için alt kutular
COP_GUN = 30                                 # çöp kutusundaki dosya bu kadar gün sonra kalıcı silinir
GUNLUK_TUT = 30
ARSIV_MAX = 500
SSE_MAX = 64
SAYFA_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "object-src 'none'"
)

KOTA_DOSYA = os.path.join(VERI, "kota.json")
KOTA_MAX_GOVDE = 32 * 1024
KOTA_MAX_HESAP = 32
KOTA_EK_MAX = 4
KOTA_BAYAT_SN = max(1, int(_float_env("KHIPU_KOTA_BAYAT_SN", 900)))
KOTA_SAGLAYICILAR = ("claude", "antigravity", "codex")
KOTA_SAGLAYICI_ES = {
    "claude": "claude",
    "anthropic": "claude",
    "antigravity": "antigravity",
    "gemini": "antigravity",
    "agy": "antigravity",
    "codex": "codex",
    "openai": "codex",
    "chatgpt": "codex",
}
KOTA_SAGLAYICI_SIRA = {"claude": 0, "antigravity": 1, "codex": 2}
KOTA_DURUMLAR = ("ok", "bilinmiyor")
KOTA_NEDENLER = frozenset({
    "auth_expired", "rate_limited", "probe_failed", "offline", "stale", "unsupported", "unknown",
    "cevrimdisi", "yetkisiz", "limit", "zaman_asimi", "desteklenmiyor", "hata",
})
KOTA_GECICI_NEDENLER = frozenset({
    "rate_limited", "probe_failed", "offline", "hata",
    "cevrimdisi", "limit", "zaman_asimi",
})
KOTA_ID_RX = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
KOTA_GIZLI_RX = re.compile(
    r"(@|"
    r"\beyJ[A-Za-z0-9_-]{6,}|"
    r"\bsk-[A-Za-z0-9_-]{6,}|"
    r"\bya29\.[A-Za-z0-9._-]{6,}|"
    r"\bAIza[A-Za-z0-9_-]{8,}|"
    r"\bghp_[A-Za-z0-9]{8,}|"
    r"\bxox[baprs]-|"
    r"\bBearer\s+\S+|"
    r"\bbot\d+:[A-Za-z0-9_-]{8,}|"
    r"\b(?:\d{1,3}\.){3}\d{1,3}\b)"
)
KOTA_HESAP_ALANLAR = frozenset({
    "id", "etiket", "saglayici", "sira", "durum", "neden",
    "bes_saat", "haftalik", "ek_pencereler", "guncellendi",
})
KOTA_PENCERE_ALANLAR = frozenset({"kalan", "sifirlama"})
KOTA_EK_ALANLAR = frozenset({"ad", "kalan", "sifirlama"})
KOTA_TAILSCALE_AGLAR = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
)
KOTA = {}
KOTA_ONKAYIT = {}
_KOTA_SON_GORUNUM = None
kota_kayit_kilit = threading.Lock()


def _kota_jeton_yukle():
    val = (os.environ.get("KHIPU_KOTA_JETON") or os.environ.get("KHIPU_KOTA_TOKEN") or "").strip()
    if val:
        return val
    for env_ad in ("KHIPU_KOTA_JETON_DOSYA", "KHIPU_KOTA_TOKEN_DOSYA"):
        yol = (os.environ.get(env_ad) or "").strip()
        if yol and os.path.isfile(yol):
            try:
                with open(yol, encoding="utf-8") as f:
                    v = f.read().strip()
                    if v:
                        return v
            except OSError:
                pass
    return ""


KOTA_JETON = _kota_jeton_yukle()
KOTA_ACIK = os.environ.get("KHIPU_KOTA_ACIK", "").strip().lower() in ("1", "true", "evet")


def _izinli_hostlar_yukle():
    ham = os.environ.get("KHIPU_IZINLI_HOSTLAR", "")
    return frozenset(h.strip().lower() for h in ham.split(",") if h.strip())


IZINLI_HOSTLAR = _izinli_hostlar_yukle()


def host_izinli_mi(host_hdr, izinli=None):
    """İsteğe bağlı KHIPU_IZINLI_HOSTLAR DNS rebinding koruması."""
    liste = IZINLI_HOSTLAR if izinli is None else izinli
    if not liste:
        return True
    ham = str(host_hdr or "").strip().lower()
    if not ham:
        return False
    if ham in liste:
        return True
    try:
        hp = urlparse("http://" + ham)
        return bool(hp.hostname and hp.hostname.lower() in liste)
    except ValueError:
        return False

kilit = threading.RLock()
dinleyiciler = set()
dinleyici_ip = {}     # queue -> norm IP (odada çevrimiçi IP'ler)
son_gorulen_ip = {}   # norm IP -> son görülme epoch (en çok 40)
oda_dinleyiciler = set()  # /api/oda/akis ajan SSE kuyrukları
AJAN_DURUM = {}       # katla(ad) -> {"ad", "durum", "not", "son_gorulme", "kaynak", "takma", "son_okuma_z"}
_ODA_DURUM_IMZA = None
kirli = threading.Event()
OLAYLAR = []          # arka plan değişiklik günlüğü (UI'da gösterilmez; ajanlar /api/degisiklikler ile okur)
_OLAY_YAZILAN = 0
ODA = []              # 5. sekme: ekip + ajan ortak konuşma odası (kota korumalı)
_ODA_SON_ZAMAN = {}   # katla(kim) -> (epoch, metin): spam / tekrar koruması
_ODA_DOGRUDAN = {}    # katla(kim) -> [epoch...]: insan isteğiyle (köprü dışı) ajan yazımları
# @etiket: önünde boşluk ya da markdown işareti (**@Ad**, _@Ad_, (@Ad), "@Ad") olabilir; `@Ad` (kod) etiket sayılmaz
_ODA_ETIKET_RX = re.compile(r"""(?:^|[\s(\[*_~"'“‘>])@([A-Za-z0-9ÇĞİÖŞÜçğıöşü_-]{1,29}[A-Za-z0-9ÇĞİÖŞÜçğıöşü])""")


def ip_norm(ip):
    ham = str(ip or "").strip()
    if ham.startswith("::ffff:"):
        ham = ham[7:]
    return ham


def _ip_harita_yukle():
    h = {}
    for parca in os.environ.get("KHIPU_IP_AD", "").split(","):
        if "=" not in parca:
            continue
        ip, ad = parca.split("=", 1)
        ip, ad = ip_norm(ip), " ".join(ad.split())[:30]
        if ip and ad:
            h[ip] = ad
    return h


def _ajan_env_yukle():
    ham = os.environ.get("KHIPU_AJANLAR", "Hermes")
    liste = []
    gordu = set()
    for parca in ham.split(","):
        parca = parca.strip()
        if not parca:
            continue
        if ":" in parca:
            ad_ham, aciklama = parca.split(":", 1)
        else:
            ad_ham, aciklama = parca, ""
        ad = " ".join(ad_ham.split())[:30]
        acik = " ".join(aciklama.split())[:80]
        anahtar = ad.replace("İ", "i").replace("I", "ı").lower().strip()
        if ad and anahtar not in gordu:
            gordu.add(anahtar)
            liste.append({"ad": ad, "not": acik})
    return liste


IP_AD_HARITA = _ip_harita_yukle()
AJAN_ENV = _ajan_env_yukle()


def ip_goruldu(ip):
    ham = ip_norm(ip)
    if not ham:
        return
    son_gorulen_ip[ham] = int(time.time())
    if len(son_gorulen_ip) > 40:
        eski = sorted(son_gorulen_ip.items(), key=lambda kv: kv[1])[:-40]
        for k, _ in eski:
            son_gorulen_ip.pop(k, None)


def tum_ip_harita():
    birlesik = dict(IP_AD_HARITA)
    dinamik = D.get("ip_ad") if isinstance(globals().get("D"), dict) else None
    if isinstance(dinamik, dict):
        for ip, ad in dinamik.items():
            nip = ip_norm(ip)
            if not nip:
                continue
            if ad:
                birlesik[nip] = str(ad)
            else:
                birlesik.pop(nip, None)
    return birlesik


def istemci_ad(ip):
    ham = ip_norm(ip)
    if not ham:
        return ("Ekip", False)
    dinamik = D.get("ip_ad") if isinstance(globals().get("D"), dict) else None
    if isinstance(dinamik, dict) and ham in dinamik:
        ad = str(dinamik[ham] or "").strip()
        return (ad, True) if ad else ("Ekip", False)
    ad = IP_AD_HARITA.get(ham)
    return (ad, True) if ad else ("Ekip", False)


def oda_cevrimici():
    """Aktif SSE bağlantılarını IP'ye göre kişi bazında özetler."""
    taninan = {}
    bilinmeyen = {}
    for ip in list(dinleyici_ip.values()):
        ham = ip_norm(ip)
        if not ham:
            continue
        ad, ok = istemci_ad(ham)
        if ok:
            k = katla(ad)
            if k not in taninan:
                taninan[k] = {"ad": ad, "tanindi": True, "ip": ham, "sayi": 1}
            else:
                taninan[k]["sayi"] += 1
        else:
            if ham not in bilinmeyen:
                bilinmeyen[ham] = {"ad": "Ekip", "tanindi": False, "ip": ham, "sayi": 1}
            else:
                bilinmeyen[ham]["sayi"] += 1
    sonuc = sorted(taninan.values(), key=lambda x: katla(x["ad"]))
    sonuc.extend(sorted(bilinmeyen.values(), key=lambda x: x["ip"]))
    return sonuc


def ip_eslesme_ozet(ben_ip=None):
    """GET /api/kim?detay=1 için mevcut IP, tüm eşleştirmeler ve tanınmayan aktif/yakın IP'ler."""
    ben = ip_norm(ben_ip)
    ad, tanindi = istemci_ad(ben)
    aktif_set = set(dinleyici_ip.values())
    dinamik = D.get("ip_ad") if isinstance(globals().get("D"), dict) else {}
    birlesik = tum_ip_harita()
    harita = []
    for ip, kisi in sorted(birlesik.items(), key=lambda kv: (katla(kv[1]), kv[0])):
        harita.append({
            "ip": ip,
            "ad": kisi,
            "kaynak": "kayitli" if ip in dinamik else "ortam",
            "cevrimici": ip in aktif_set,
        })
    simdi_z = int(time.time())
    taninmayan = []
    for ip in sorted(set(aktif_set) | set(son_gorulen_ip.keys())):
        if ip in birlesik:
            continue
        gorulme = son_gorulen_ip.get(ip, 0)
        if ip not in aktif_set and (simdi_z - gorulme) > 86400:
            continue
        taninmayan.append({"ip": ip, "cevrimici": ip in aktif_set, "son_gorulme": gorulme})
    taninmayan.sort(key=lambda x: (not x["cevrimici"], -x["son_gorulme"], x["ip"]))
    return {"ad": ad, "tanindi": tanindi, "ip": ben, "harita": harita, "taninmayanlar": taninmayan}
TG_AKTIF = False      # khipu_tg açınca True
TG_BEKLEYEN = {}      # kart id -> {"z", "tur": yeni|degisti, "tahta"}: Telegram'a bildirilecek tarihler


def olay_yukle():
    OLAYLAR.clear()
    if not os.path.exists(OLAY_DOSYA):
        return
    try:
        with open(OLAY_DOSYA, encoding="utf-8") as f:
            for satir in f:
                satir = satir.strip()
                if not satir:
                    continue
                try:
                    OLAYLAR.append(json.loads(satir))
                except ValueError:
                    pass
        if len(OLAYLAR) > OLAY_MAX:
            del OLAYLAR[:-OLAY_MAX]
    except OSError:
        pass


def olay_yaz(tip, tahta, ozet, kim="ekip", **ek):
    """Yapılan her değişikliği arka planda kalıcı günlüğe (olaylar.jsonl) yazar."""
    global _OLAY_YAZILAN
    sim = datetime.datetime.now(TZ)
    kayit = {
        "z": int(sim.timestamp()),
        "saat": sim.strftime("%d.%m.%Y %H:%M"),
        "iso": sim.isoformat(timespec="seconds"),
        "tip": tip,
        "tahta": tahta or "",
        "kim": str(kim or "ekip")[:30],
        "ozet": str(ozet or "")[:300],
    }
    for k, v in ek.items():
        if v is not None and v != "":
            kayit[k] = v
    OLAYLAR.append(kayit)
    if len(OLAYLAR) > OLAY_MAX:
        del OLAYLAR[:-OLAY_MAX]
    try:
        os.makedirs(VERI, exist_ok=True)
        _OLAY_YAZILAN += 1
        if _OLAY_YAZILAN >= 500 and len(OLAYLAR) >= OLAY_MAX:
            _OLAY_YAZILAN = 0
            gecici = OLAY_DOSYA + ".gecici"
            with open(gecici, "w", encoding="utf-8") as f:
                for o in OLAYLAR:
                    f.write(json.dumps(o, ensure_ascii=False, separators=(",", ":")) + "\n")
            os.replace(gecici, OLAY_DOSYA)
        else:
            with open(OLAY_DOSYA, "a", encoding="utf-8") as f:
                f.write(json.dumps(kayit, ensure_ascii=False, separators=(",", ":")) + "\n")
    except OSError:
        pass


def _baslangic_coz(s):
    """ISO tarih/saat ('2026-12-14' veya '2026-12-14T15:00') -> epoch saniye."""
    s = str(s or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    try:
        if len(s) == 10:
            dt = datetime.datetime.fromisoformat(s + "T00:00:00").replace(tzinfo=TZ)
        else:
            dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TZ)
        return int(dt.timestamp())
    except ValueError:
        return None


def degisiklik_al(son_saat=None, baslangic=None, tahta_filtre=None, limit=50):
    sinir = None
    if baslangic:
        sinir = _baslangic_coz(baslangic)
    if son_saat is not None and str(son_saat).strip() != "":
        try:
            h = float(son_saat)
            if h > 0:
                s2 = int(time.time() - h * 3600)
                sinir = max(sinir, s2) if sinir is not None else s2
        except ValueError:
            pass
    tf = katla(tahta_filtre) if tahta_filtre else ""
    lim = max(1, min(300, int(limit or 50)))
    liste = [
        o for o in OLAYLAR
        if (sinir is None or o.get("z", 0) >= sinir)
        and (not tf or katla(o.get("tahta")) == tf)
    ]
    return liste[-lim:], len(liste)


def degisiklik_metin(son_saat=None, baslangic=None, tahta_filtre=None, limit=50):
    liste, toplam = degisiklik_al(son_saat=son_saat, baslangic=baslangic, tahta_filtre=tahta_filtre, limit=limit)
    bas = f"# Khipu değişiklik günlüğü ({datetime.datetime.now(TZ).strftime('%d.%m.%Y %H:%M')})"
    filtreler = []
    if son_saat:
        filtreler.append(f"son {son_saat} saat")
    if baslangic:
        filtreler.append(f"başlangıç: {baslangic}")
    if tahta_filtre:
        filtreler.append(f"tahta: {tahta_filtre}")
    alt = f"Gösterilen: {len(liste)}/{toplam}" + (f" ({', '.join(filtreler)})" if filtreler else "")
    if not liste:
        return f"{bas}\n{alt}\n\n(Bu aralıkta kaydedilmiş değişiklik yok.)\n"
    satirlar = [bas, alt, ""]
    for o in liste:
        ta = f" [{o['tahta']}]" if o.get("tahta") else ""
        kim = f" ({o['kim']})" if o.get("kim") else ""
        satirlar.append(f"- [{o.get('saat', '?')}]{ta}{kim} {o.get('ozet', o.get('tip'))}")
    return "\n".join(satirlar) + "\n"


def tg_haber(tur, ad, k):
    if TG_AKTIF and ad in ("gorev", "hedef") and k.get("tson"):
        onceki = TG_BEKLEYEN.get(k["id"])
        TG_BEKLEYEN[k["id"]] = {"z": time.time(), "tur": onceki["tur"] if onceki else tur, "tahta": ad}


class Hata(Exception):
    pass


def yeni_id():
    return uuid.uuid4().hex[:10]


def simdi():
    return int(time.time())


def bos_durum():
    def sutunlar(adlar):
        return [{"id": yeni_id(), "ad": a} for a in adlar]

    return {
        "surum": 0,
        "tahtalar": {
            "gorev": {"ad": "Kim ne yapıyor", "kartli": True,
                      "sutunlar": sutunlar(KISILER + ["Ortak"]),
                      "kartlar": [], "cizimler": []},
            "hedef": {"ad": "Ortak hedefler", "kartli": True, "tarihli": True, "kap": 8,
                      "sutunlar": sutunlar(["Hedefler", "Aklımızda"]),
                      "kartlar": [], "cizimler": []},
            "karalama": {"ad": "Karalama", "kartli": False,
                         "sutunlar": [], "kartlar": [], "cizimler": []},
            "dosya": dosya_tahtasi_bos(),
            "oda": oda_tahtasi_bos(),
        },
        "serit": [],
        "arsiv": [],
        "cop": [],
        "gocler": ["ortak"],
        "ip_ad": {},
        "oda_ayar": {"duraklatildi": False, "ajan_zincir": 0, "ajan_tur_sinir": ODA_AJAN_TUR_MAX},
    }


def oda_tahtasi_bos():
    return {"ad": "Oda", "kartli": False, "odali": True, "sutunlar": [], "kartlar": [], "cizimler": []}


def dosya_tahtasi_bos():
    return {"ad": "Dosyalar", "kartli": False, "dosyali": True,
            "sutunlar": [{"id": yeni_id(), "ad": a} for a in KISILER + ["Ortak"]],
            "kartlar": [], "cizimler": [], "dosyalar": []}


# ---------- yazının içinden tarih tanıma ----------
# "Rapor 22 aralık", "12-17 aralık", "12 aralık - 5 ocak", "ocak sonu", "Konferans ocakta",
# "ocağa kadar", "@18.12", "15.12–10.01" -> kartın tarih alanı; yazıdan çıkarılır.

AY_ADI = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
          "Eylül", "Ekim", "Kasım", "Aralık"]
AY_YONELME = ["Ocak'a", "Şubat'a", "Mart'a", "Nisan'a", "Mayıs'a", "Haziran'a", "Temmuz'a",
              "Ağustos'a", "Eylül'e", "Ekim'e", "Kasım'a", "Aralık'a"]
AY_TAM = {"ocak": 1, "ocağ": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "mayis": 5,
          "haziran": 6, "temmuz": 7, "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9, "ekim": 10,
          "kasım": 11, "kasim": 11, "aralık": 12, "aralik": 12, "aralığ": 12, "araliğ": 12}
AY_KISA = {"oca": 1, "şub": 2, "sub": 2, "mar": 3, "nis": 4, "may": 5, "haz": 6, "tem": 7,
           "ağu": 8, "agu": 8, "eyl": 9, "kas": 11}   # "ara", "eki" bilerek yok: gündelik kelime
NITELIK = {"başı": "başı", "başında": "başı", "ortası": "ortası", "ortasında": "ortası",
           "sonu": "sonu", "sonunda": "sonu"}


def _secenek(d):
    return "|".join(sorted(map(re.escape, d), key=len, reverse=True))


_TAM = _secenek(AY_TAM)
_AY = rf"((?:{_TAM})|(?:{_secenek(AY_KISA)})(?!\w))"   # kısaltma ancak tek başına: "3 ara" evet, "3 araç" hayır
_EK = r"(?:['’]?[a-zçğıöşü]*)"                        # 'ta, 'de, -ya ...
_SOL = r"(?<![\w.])(@?)"
_YIL = r"(?:\s+(\d{4}))?"
_TIRE = r"\s*[-–—]\s*"
_GUN = r"(\d{1,2})"
_KADAR = r"(?:\s+kadar)?"                              # "19 ocak'a kadar": tarih aynı, "kadar" da yazıdan çıkar
_RAKAMSIZ = r"(?<!\d\s)(?<!\d)"                         # "31 şubat": geçersiz gün, ayın tamamı sanılmasın
TARIH_DESEN = [
    ("capraz", re.compile(rf"{_SOL}{_GUN}\s*{_AY}\.?{_EK}{_YIL}{_TIRE}{_GUN}\s*{_AY}\.?{_EK}{_YIL}{_KADAR}(?!\w)")),
    ("aralik", re.compile(rf"{_SOL}{_GUN}{_TIRE}{_GUN}\s*{_AY}\.?{_EK}{_YIL}{_KADAR}(?!\w)")),
    ("gun", re.compile(rf"{_SOL}{_GUN}\s*{_AY}\.?{_EK}{_YIL}{_KADAR}(?!\w)")),
    ("sayi", re.compile(rf"{_SOL}(\d{{1,2}})[./](\d{{1,2}})(?:[./](\d{{2,4}}))?"
                        rf"(?:{_TIRE}(\d{{1,2}})[./](\d{{1,2}})(?:[./](\d{{2,4}}))?)?(?![\w.])(?:['’]?[a-zçğıöşü]*{_KADAR}(?!\w))?")),
    ("nitelik", re.compile(rf"{_SOL}{_RAKAMSIZ}({_TAM})\s+({_secenek(NITELIK)})(?!\w)")),
    ("kadar", re.compile(rf"{_SOL}{_RAKAMSIZ}({_TAM})(?:['’]?(?:a|e|ya|ye))?\s+kadar(?!\w)")),
    ("ay", re.compile(rf"{_SOL}{_RAKAMSIZ}({_TAM})(?:['’]?(?:ta|te|da|de)(?!\w)|\s+(?:ayında|ayı|içinde)(?!\w)|(?=\s*[.!]?\s*$))")),
    ("goreli", re.compile(rf"{_SOL}(bugün|yarın)(?:['’]?[a-zçğıöşü]*)?{_KADAR}(?!\w)")),
]


def _ay_no(s):
    return AY_TAM.get(s) or AY_KISA.get(s)


def _gun_kur(g, a, yil, bugun):
    """Gün+ay -> date. Yıl yazılmadıysa: 90 günden eski kalıyorsa gelecek yıl sayılır."""
    import calendar
    if not (1 <= a <= 12):
        return None
    y = int(yil) if yil else bugun.year
    if y < 100:
        y += 2000
    if not (1 <= g <= calendar.monthrange(y, a)[1]):
        return None
    t = datetime.date(y, a, g)
    if not yil and (bugun - t).days > 90:
        try:
            t = datetime.date(y + 1, a, g)
        except ValueError:
            return None
    return t


def _ay_sonu(y, a):
    import calendar
    return calendar.monthrange(y, a)[1]


def _tarih_kur(tur, m, bugun):
    g = m.groups()
    at = g[0] == "@"
    if tur == "goreli":   # "yarın" kartta kalıcı yazılır: ertesi gün eskimesin diye gün+ay olarak
        t = bugun + datetime.timedelta(days=1 if g[1] == "yarın" else 0)
        return {"yazi": f"{t.day} {AY_ADI[t.month - 1]}", "bas": t, "son": t}
    if tur == "gun":
        gun, ay, yil = int(g[1]), _ay_no(g[2]), g[3]
        t = _gun_kur(gun, ay, yil, bugun)
        if not t:
            return None
        return {"yazi": f"{gun} {AY_ADI[ay - 1]}" + (f" {yil}" if yil else ""), "bas": t, "son": t}
    if tur == "aralik":
        g1, g2, ay, yil = int(g[1]), int(g[2]), _ay_no(g[3]), g[4]
        b, s = _gun_kur(g1, ay, yil, bugun), _gun_kur(g2, ay, yil, bugun)
        if not b or not s or g2 < g1:
            return None
        if s < b:
            s = s.replace(year=b.year)
        return {"yazi": f"{g1}–{g2} {AY_ADI[ay - 1]}", "bas": b, "son": s}
    if tur == "capraz":
        g1, a1, y1, g2, a2, y2 = int(g[1]), _ay_no(g[2]), g[3], int(g[4]), _ay_no(g[5]), g[6]
        b, s = _gun_kur(g1, a1, y1, bugun), _gun_kur(g2, a2, y2, bugun)
        if not b or not s:
            return None
        if s < b:
            try:
                s = s.replace(year=b.year + 1) if s.replace(year=b.year) < b else s.replace(year=b.year)
            except ValueError:
                return None
        return {"yazi": f"{g1} {AY_ADI[a1 - 1]}–{g2} {AY_ADI[a2 - 1]}", "bas": b, "son": s}
    if tur == "sayi":
        g1, a1, y1, g2, a2, y2 = g[1], g[2], g[3], g[4], g[5], g[6]
        if not at and (len(a1) < 2 or (a2 and len(a2) < 2)):   # "1.5 milyon" tarih değil
            return None
        b = _gun_kur(int(g1), int(a1), y1, bugun)
        if not b:
            return None
        yazi = f"{int(g1):02d}.{int(a1):02d}"
        s = b
        if g2:
            s = _gun_kur(int(g2), int(a2), y2, bugun)
            if not s:
                return None
            if s < b:
                try:
                    s = s.replace(year=b.year + 1) if s.replace(year=b.year) < b else s.replace(year=b.year)
                except ValueError:
                    return None
            yazi += f"–{int(g2):02d}.{int(a2):02d}"
        return {"yazi": yazi, "bas": b, "son": s}
    ay = _ay_no(g[1])
    ilk = _gun_kur(1, ay, None, bugun)
    if not ilk:
        return None
    y = ilk.year
    if tur == "nitelik":
        n = NITELIK[g[2]]
        a, z = {"başı": (1, 10), "ortası": (11, 20), "sonu": (21, _ay_sonu(y, ay))}[n]
        return {"yazi": f"{AY_ADI[ay - 1]} {n}", "bas": datetime.date(y, ay, a), "son": datetime.date(y, ay, z)}
    if tur == "kadar":
        son = ilk - datetime.timedelta(days=1)
        return {"yazi": f"{AY_YONELME[ay - 1]} kadar", "bas": None, "son": son}
    son = datetime.date(y, ay, _ay_sonu(y, ay))
    if son < bugun:   # "kasımda" aralıkta yazıldıysa gelecek kasımdır, geçmiş değil
        y += 1
        ilk, son = datetime.date(y, ay, 1), datetime.date(y, ay, _ay_sonu(y, ay))
    return {"yazi": AY_ADI[ay - 1], "bas": ilk, "son": son}


def tarih_bul(metin, bugun=None):
    """Yazının içinden ilk tarihi bulur. (temiz yazı, {'yazi','bas','son'} | None)"""
    metin = str(metin or "")
    bugun = bugun or datetime.datetime.now(TZ).date()
    kucuk = metin.replace("İ", "i").replace("I", "ı").lower()
    if len(kucuk) != len(metin):
        return metin, None
    for tur, desen in TARIH_DESEN:
        for m in desen.finditer(kucuk):
            b = _tarih_kur(tur, m, bugun)
            if b:
                kalan = metin[:m.start()] + " " + metin[m.end():]
                kalan = re.sub(r"\s{2,}", " ", kalan).strip(" ,;:-–—@")
                b["bas"] = b["bas"].isoformat() if b["bas"] else None
                b["son"] = b["son"].isoformat()
                return kalan, b
    return metin, None


def tarih_coz(s):
    """Ayrı verilmiş tarih metni (API). Tanınmazsa kısa serbest yazı olarak kalır."""
    s = " ".join(str(s or "").split())
    if not s:
        return None
    _, b = tarih_bul(s)
    if b:
        return b
    if len(s) > TARIH_HARF:
        raise Hata(f"Tarih en çok {TARIH_HARF} harf olabilir")
    return {"yazi": s, "bas": None, "son": None}


def tarih_uygula(k, b):
    for a in ("tarih", "tbas", "tson"):
        k.pop(a, None)
    if b:
        k["tarih"] = b["yazi"]
        if b["son"]:
            k["tson"] = b["son"]
        if b["bas"]:
            k["tbas"] = b["bas"]


def kart_metni(o):
    """İstekten (yazı, tarih) çıkarır: ayrı 'tarih' verildiyse o, yoksa yazının içinden."""
    ham = str(o.get("metin") or "")
    if o.get("tarih"):
        return ham, tarih_coz(o["tarih"])
    metin, b = tarih_bul(ham)
    return (metin if metin.strip() else ham), b


def katla(s):
    return str(s or "").replace("İ", "i").replace("I", "ı").lower().strip()


# kişi sütunlu tahtalarda sütunlar adlarına göre Türkçe alfabe sırasında durur;
# "Ajanlar" ve "Ortak" her zaman en sağda (Ortak en sonda)
ISIMLI_TAHTALAR = ("gorev", "dosya")
SAG_SUTUNLAR = ("ajanlar", "ortak")
TR_ABC = "abcçdefgğhıijklmnoöprsştuüvyz"


def sutun_sira_anahtari(s):
    ad = katla(s["ad"])
    sag = SAG_SUTUNLAR.index(ad) + 1 if ad in SAG_SUTUNLAR else 0
    return sag, [TR_ABC.index(c) if c in TR_ABC else 100 + ord(c) for c in ad]


def sutun_sirala(ad, t):
    if ad in ISIMLI_TAHTALAR:
        t["sutunlar"].sort(key=sutun_sira_anahtari)


def gocur(d):
    """Eski kayıtları güncel biçime getirir."""
    tt = d["tahtalar"]
    h = tt.get("hedef")
    if h and not h["kartlar"] and [s["ad"] for s in h["sutunlar"]] == ["Bu ay", "Bu çeyrek", "Park"]:
        h["sutunlar"] = [{"id": yeni_id(), "ad": "Hedefler"}, {"id": yeni_id(), "ad": "Aklımızda"}]
    if h:
        h.setdefault("tarihli", True)
        h.setdefault("kap", 8)
    g = tt.get("gorev")
    gocler = d.setdefault("gocler", [])   # bir kez yapılan göçler: silinen "Ortak" her açılışta geri gelmesin
    if "ortak" not in gocler:
        if g and len(g["sutunlar"]) < SUTUN_MAX and not any(s["ad"].lower() == "ortak" for s in g["sutunlar"]):
            g["sutunlar"].append({"id": yeni_id(), "ad": "Ortak"})
        gocler.append("ortak")
    if "dosya" not in tt:
        tt["dosya"] = dosya_tahtasi_bos()
    if "oda" not in tt:
        tt["oda"] = oda_tahtasi_bos()
    gorev_ajan_ids = set()
    if g:
        gorev_ajan_ids = {s["id"] for s in g["sutunlar"] if katla(s["ad"]) in ("ajanlar", "ajan")}
        if gorev_ajan_ids:
            for k in g["kartlar"]:
                if k.get("sutun") in gorev_ajan_ids:
                    k["sutun"] = AJAN_SUTUN
            g["sutunlar"] = [s for s in g["sutunlar"] if s["id"] not in gorev_ajan_ids]
        for k in g["kartlar"]:
            if k.get("sutun") in ALT and k.get("kaynak") and not k.get("sahip"):
                if k["sutun"] == "bitti":
                    k["cizili"] = True
                k["sutun"] = AJAN_SUTUN
                k.pop("kapanis", None)
        sutun_map = {s["id"]: s["ad"] for s in g["sutunlar"]}
        for k in g["kartlar"]:
            if k.get("sutun") in sutun_map and not k.get("sahip"):
                k["sahip"] = sutun_map[k["sutun"]]
    ds = tt.get("dosya")
    dosya_ajan_ids = set()
    if ds:
        dosya_ajan_ids = {s["id"] for s in ds["sutunlar"] if katla(s["ad"]) in ("ajanlar", "ajan")}
        if dosya_ajan_ids:
            for f in ds.get("dosyalar", []):
                if f.get("sutun") in dosya_ajan_ids:
                    f["sutun"] = AJAN_SUTUN
                if f.get("onceki") in dosya_ajan_ids:
                    f["onceki"] = AJAN_SUTUN
            ds["sutunlar"] = [s for s in ds["sutunlar"] if s["id"] not in dosya_ajan_ids]
    if gorev_ajan_ids or dosya_ajan_ids:
        for c in d.get("cop", []):
            if c.get("tur") == "kart" and c.get("tahta") == "gorev":
                if c.get("kart", {}).get("sutun") in gorev_ajan_ids:
                    c["kart"]["sutun"] = AJAN_SUTUN
            elif c.get("tur") == "dosya" and c.get("dosya", {}).get("sutun") in dosya_ajan_ids:
                c["dosya"]["sutun"] = AJAN_SUTUN
            elif c.get("tur") == "dosya_yer" and c.get("sutun") in dosya_ajan_ids:
                c["sutun"] = AJAN_SUTUN
    oa = d.setdefault("oda_ayar", {})
    oa.setdefault("duraklatildi", False)
    oa.setdefault("ajan_zincir", 0)
    oa.setdefault("ajan_tur_sinir", ODA_AJAN_TUR_MAX)
    if not isinstance(d.get("ip_ad"), dict):
        d["ip_ad"] = {}
    for t in tt.values():
        for k in t["kartlar"]:
            if k.get("tarih") and "tson" not in k:
                try:
                    tarih_uygula(k, tarih_coz(k["tarih"]))
                except Hata:
                    pass
            k.setdefault("gecmis", [{"ne": "eklendi", "z": k.get("zaman", simdi()), "yer": k["sutun"]}])
    arsiv = d.setdefault("arsiv", [])
    if len(arsiv) > ARSIV_MAX:
        del arsiv[:-ARSIV_MAX]
    return d


def yukle():
    if os.path.exists(DOSYA):
        with open(DOSYA, encoding="utf-8") as f:
            d = gocur(json.load(f))
    else:
        d = bos_durum()
    for ad, t in d["tahtalar"].items():
        sutun_sirala(ad, t)
    return d


def oda_yukle():
    ODA.clear()
    if not os.path.exists(ODA_DOSYA):
        return
    try:
        with open(ODA_DOSYA, encoding="utf-8") as f:
            for satir in f:
                satir = satir.strip()
                if not satir:
                    continue
                try:
                    ODA.append(json.loads(satir))
                except ValueError:
                    pass
        if len(ODA) > ODA_MAX:
            del ODA[:-ODA_MAX]
    except OSError:
        pass


def oda_dosya_yenile():
    try:
        os.makedirs(VERI, exist_ok=True)
        gecici = ODA_DOSYA + ".gecici"
        with open(gecici, "w", encoding="utf-8") as f:
            for m in ODA:
                f.write(json.dumps(m, ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(gecici, ODA_DOSYA)
    except OSError:
        pass


def etiket_norm(s):
    """@etiket eşleştirmesi için Türkçe/ASCII ve tire-altçizgi duyarsız normalleştirme."""
    h = katla(str(s or "").lstrip("@")).translate(str.maketrans("çğıöşü", "cgiosu"))
    return h.replace("-", "").replace("_", "")


def _ajan_eslesen_adlar(ad_ham):
    """Bir ajan adı için anahtar + kayıtlı takma ad anahtarları kümesini döndürür."""
    hk = etiket_norm(ad_ham)
    if not hk:
        return set()
    hedefler = {hk}
    for k, v in AJAN_DURUM.items():
        vk = etiket_norm(v.get("ad") or k)
        takmalar = {etiket_norm(t) for t in (v.get("takma") or []) if etiket_norm(t)}
        if hk == vk or hk in takmalar:
            hedefler.add(vk)
            hedefler.update(takmalar)
    return hedefler


def _mesaj_hedef_anahtarlar(m):
    hedefler = set()
    if m.get("kime"):
        hedefler.add(etiket_norm(m["kime"]))
    for x in (m.get("kimeler") or []):
        hx = etiket_norm(x)
        if hx:
            hedefler.add(hx)
    for es in _ODA_ETIKET_RX.finditer(str(m.get("metin") or "")):
        hedefler.add(etiket_norm(es.group(1)))
    hedefler.discard("")
    return hedefler


def ajan_durum_guncelle(o):
    """Ajan çevrimiçi / düşünüyor / çevrimdışı durumunu günceller."""
    kim = temiz(o.get("kim"), 30, "Ajan adı")
    anahtar = katla(kim)
    onceki = AJAN_DURUM.get(anahtar) or {}
    durum = o.get("durum") if o.get("durum") in ("hazir", "dusunuyor", "cevrimdisi") else "hazir"
    not_ham = "".join(c for c in str(o.get("not") or "") if ord(c) >= 32)
    not_m = " ".join(not_ham.split())[:100]
    kaynak = " ".join(str(o.get("kaynak") or onceki.get("kaynak") or "kopru").split())[:20] or "kopru"
    if "takma" in o and isinstance(o.get("takma"), list):
        takma = []
        for x in o["takma"]:
            t = " ".join("".join(c for c in str(x or "") if ord(c) >= 32).split()).lstrip("@")[:30]
            if t and katla(t) != anahtar and katla(t) not in {katla(z) for z in takma}:
                takma.append(t)
        takma = takma[:5]
    else:
        takma = list(onceki.get("takma") or [])
    simdi_z = int(time.time())
    kopru_z = int(onceki.get("kopru_z") or 0)
    if kaynak == "kopru":
        kopru_z = simdi_z if durum == "dusunuyor" else 0
    elif onceki.get("durum") == "dusunuyor" and kopru_z and simdi_z - kopru_z <= ODA_KOPRU_PENCERE \
            and durum == "hazir":
        # Köprünün çalıştırdığı ajan MCP aracı çağırınca "hazir" nabzı gelir; bu, köprünün
        # "düşünüyor" durumunu silmesin (yoksa ekranda gösterge söner, yazımı da doğrudan sanılır).
        durum, not_m, kaynak = "dusunuyor", onceki.get("not") or "", "kopru"
    son_z = 0 if durum == "cevrimdisi" else simdi_z
    AJAN_DURUM[anahtar] = {
        "ad": kim,
        "durum": durum,
        "not": not_m if durum != "cevrimdisi" else "",
        "son_gorulme": son_z,
        "kaynak": kaynak,
        "takma": takma,
        "son_okuma_z": int(onceki.get("son_okuma_z") or 0),
        "kopru_z": kopru_z,
    }
    return AJAN_DURUM[anahtar]


def ajan_kopruyle_calisiyor(kim):
    """Ajanın köprüsü şu an bir Oda mesajına yanıt üretiyor mu (yazımı otomatik tur sayılır)?"""
    v = AJAN_DURUM.get(katla(kim)) or {}
    kz = int(v.get("kopru_z") or 0)
    return v.get("durum") == "dusunuyor" and kz > 0 and (time.time() - kz) <= ODA_KOPRU_PENCERE


def ajan_okudu_isaretle(ajan_ad):
    hk = katla(str(ajan_ad or "").lstrip("@"))
    if not hk:
        return
    kayit = AJAN_DURUM.get(hk)
    simdi_z = int(time.time())
    if kayit:
        kayit["son_okuma_z"] = simdi_z
        if kayit.get("durum") != "dusunuyor":
            kayit["son_gorulme"] = simdi_z
            if kayit.get("durum") == "cevrimdisi":
                kayit["durum"] = "hazir"


def ajan_listesi():
    """Yapılandırılan, bağlı ve Oda'da görülen tüm ajanları canlı durumlarıyla listeler."""
    simdi_z = int(time.time())
    tablo = {}
    for e in AJAN_ENV:
        k = katla(e["ad"])
        tablo[k] = {
            "ad": e["ad"],
            "durum": "beklemede",
            "cevrimici": False,
            "dusunuyor": False,
            "not": e.get("not") or "",
            "kaynak": "ayar",
            "takma": [],
            "son_gorulme": 0,
            "son_okuma_z": 0,
        }
    for m in ODA[-200:]:
        if m.get("tur") == "ajan" and m.get("kim"):
            k = katla(m["kim"])
            if k not in tablo:
                tablo[k] = {
                    "ad": m["kim"],
                    "durum": "beklemede",
                    "cevrimici": False,
                    "dusunuyor": False,
                    "not": "",
                    "kaynak": "oda",
                    "takma": [],
                    "son_gorulme": 0,
                    "son_okuma_z": 0,
                }
    for k, v in AJAN_DURUM.items():
        g = int(v.get("son_gorulme") or 0)
        canli = v.get("durum") in ("hazir", "dusunuyor") and g > 0 and (simdi_z - g) <= ODA_AJAN_ZAMAN_ASIMI
        dus = canli and v.get("durum") == "dusunuyor"
        mevcut = tablo.get(k) or {}
        tablo[k] = {
            "ad": v.get("ad") or mevcut.get("ad") or k,
            "durum": "dusunuyor" if dus else ("hazir" if canli else "beklemede"),
            "cevrimici": canli,
            "dusunuyor": dus,
            "not": (v.get("not") or "") if canli else (mevcut.get("not") or ""),
            "kaynak": v.get("kaynak") or mevcut.get("kaynak") or "kopru",
            "takma": list(v.get("takma") or []),
            "son_gorulme": g,
            "son_okuma_z": int(v.get("son_okuma_z") or 0),
        }
    # Her ajan için son kendi mesajından / okumasından sonra onu açıkça etiketleyen okunmamış mesaj sayısı
    son_mesaj_z = {}
    for m in ODA[-200:]:
        if m.get("tur") == "ajan" and m.get("kim"):
            km = katla(m["kim"])
            son_mesaj_z[km] = max(son_mesaj_z.get(km, 0), int(m.get("z") or 0))
    for k, a in tablo.items():
        esik = max(son_mesaj_z.get(k, 0), int(a.get("son_okuma_z") or 0))
        hedefler = {etiket_norm(a.get("ad") or k)} | {etiket_norm(t) for t in a.get("takma") or [] if etiket_norm(t)}
        say = 0
        for m in ODA[-100:]:
            if int(m.get("z") or 0) <= esik:
                continue
            if etiket_norm(m.get("kim")) in hedefler:
                continue
            m_hedef = _mesaj_hedef_anahtarlar(m)
            if m_hedef & hedefler:
                say += 1
        a["okunmamis"] = say
        a.pop("son_okuma_z", None)
    sira = {"dusunuyor": 0, "hazir": 1, "beklemede": 2}
    return sorted(tablo.values(), key=lambda x: (sira.get(x["durum"], 9), katla(x["ad"])))


def oda_durum_genel():
    return {"kisiler": oda_cevrimici(), "ajanlar": ajan_listesi()}


def _oda_durum_imza():
    od = oda_durum_genel()
    return json.dumps(od, ensure_ascii=False, separators=(",", ":"))


def oda_durum_yayinla(haric=None):
    """Odadaki çevrimiçi kişiler veya ajan durumu değiştiyse SSE'ye yayınlar; surum değişmez."""
    global _ODA_DURUM_IMZA
    imza = _oda_durum_imza()
    if imza == _ODA_DURUM_IMZA:
        return False
    _ODA_DURUM_IMZA = imza
    veri = json.dumps(genel(), ensure_ascii=False, separators=(",", ":"))
    for q in list(dinleyiciler):
        if q is haric:
            continue
        try:
            q.get_nowait()
        except queue.Empty:
            pass
        try:
            q.put_nowait(veri)
        except queue.Full:
            pass
    return True


def oda_olay_yayinla(mesaj):
    """Yeni Oda mesajını /api/oda/akis dinleyen ajan köprülerine anında iletir."""
    if not oda_dinleyiciler:
        return
    veri = json.dumps(mesaj, ensure_ascii=False, separators=(",", ":"))
    for q in list(oda_dinleyiciler):
        try:
            q.put_nowait(veri)
        except queue.Full:
            try:
                q.get_nowait()
                q.put_nowait(veri)
            except (queue.Empty, queue.Full):
                pass


def oda_kirp(metin, sinir):
    """Uzun metni mümkünse cümle/satır sonundan keser (tamamı ayrıca ek olarak saklanır)."""
    if len(metin) <= sinir:
        return metin
    parca = metin[: max(1, sinir - 2)]
    son = max(parca.rfind(". "), parca.rfind(".\n"), parca.rfind("? "), parca.rfind("! "), parca.rfind("\n"))
    if son >= sinir // 2:
        parca = parca[: son + 1]
    return parca.rstrip() + " …"


def oda_metin_eke_yaz(metin, kim):
    """Mesajın tamamını geçici Oda ekine (.md) yazar; ek kaydını döndürür. kilit içinde çağır."""
    bayt = metin.encode("utf-8")
    oda_ek_yer_ac(len(bayt))
    os.makedirs(ODA_EK_DIZIN, exist_ok=True)
    eid = yeni_id()
    gecici = oda_ek_yolu(eid) + ".part"
    with open(gecici, "wb") as f:
        f.write(bayt)
    os.replace(gecici, oda_ek_yolu(eid))
    return {"id": eid, "ad": ODA_UZUN_EK_AD, "boyut": len(bayt)}


def _oda_red(kim, tur, neden, kod="red"):
    """Reddedilen Oda yazımını sunucu günlüğüne (docker logs) bırakır; mesaj metnini yazmaz."""
    print(f"[oda] {kod}: {tur} {kim!r}: {neden}", flush=True)
    h = Hata(neden)
    h.kod = kod
    return h


def _oda_ajan_turu(o, kim):
    """Ajan yazımının türü: 'sistem' (köprü hata bildirimi), 'kopru' (otomatik yanıt) ya da
    'dogrudan' (insan kendi ajanına yazdırıyor; MCP'den, köprü çalışmıyorken)."""
    kaynak = str(o.get("kaynak") or "").strip().lower()
    if kaynak == "sistem":
        return "sistem"
    if kaynak == "kopru" or ajan_kopruyle_calisiyor(kim):
        return "kopru"
    return "dogrudan"


def _kapanis_yaniti_mi(kim, yanit):
    """Tur sınırı tam dolmuşken son ajan mesajı bu ajana soru sorduysa tek bir kapanış yanıtı serbest."""
    son = next((m for m in reversed(ODA) if not m.get("sistem")), None)
    if not son or son.get("tur") != "ajan" or katla(son.get("kim")) == katla(kim):
        return False
    if yanit and yanit != son["id"]:
        return False
    return bool(_mesaj_hedef_anahtarlar(son) & _ajan_eslesen_adlar(kim))


def oda_mesaj_ekle(o):
    """Oda'ya mesaj ekler. Ajanlar için kota/döngü/bekleme/tekrar korumalarını zorunlu uygular.

    Tur kilidi yalnız köprülerin otomatik yanıt zincirini durdurur. İnsanın kendi ajanına doğrudan
    yazdırdığı mesaj (MCP, köprü çalışmıyorken) insan mesajı gibi zinciri sıfırlar; köprünün hata
    bildirimi ('sistem') tur saymaz. Sınırı aşan metin reddedilmez, tamamı .md eke konur."""
    tur = "insan" if o.get("tur") == "insan" else "ajan"
    ham_ip = ip_norm(o.get("_ip"))
    if ham_ip:
        ip_goruldu(ham_ip)
    if tur == "insan":
        ip_ad, tanindi = istemci_ad(ham_ip)
        if tanindi:
            kim = ip_ad
        else:
            ham_kim = " ".join("".join(c for c in str(o.get("kim") or "") if ord(c) >= 32).split())[:30]
            kim = ham_kim or "Ekip"
            if o.get("hatirla") and ham_ip and ham_kim and katla(ham_kim) != "ekip":
                D.setdefault("ip_ad", {})[ham_ip] = ham_kim
    else:
        kim = temiz(o.get("kim"), 30, "Gönderen")
    metin = str(o.get("metin") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    metin = "".join(c for c in metin if c in "\n\t" or ord(c) >= 32)
    ekler = oda_ekleri_coz(o.get("ekler"))
    if not metin and not ekler:
        raise _oda_red(kim, tur, "Mesaj boş olamaz", "bos")
    if len(metin) > ODA_UZUN_MAX:
        raise _oda_red(kim, tur, f"Mesaj çok uzun ({len(metin)} harf; en çok {ODA_UZUN_MAX}). Dosya olarak ekle.", "uzun")
    harf_siniri = ODA_AJAN_HARF if tur == "ajan" else ODA_HARF
    uzun = len(metin) > harf_siniri
    if uzun and len(ekler) >= ODA_EK_MAX:
        raise _oda_red(kim, tur, f"Mesaj {harf_siniri} harften uzun ve ek yeri dolu ({ODA_EK_MAX}); kısalt ya da bir eki çıkar", "uzun")
    yanit = str(o.get("yanit") or "").strip() or None
    ref_m = next((m for m in ODA if m["id"] == yanit), None) if yanit else None
    if yanit and not ref_m:
        yanit = None

    kimeler = []
    gordu = set()

    def _hedef_ekle(ad_ham):
        h = " ".join(str(ad_ham or "").split()).lstrip("@")[:30]
        if h and katla(h) not in gordu:
            gordu.add(katla(h))
            kimeler.append(h)

    if o.get("kime"):
        _hedef_ekle(o.get("kime"))
    if isinstance(o.get("kimeler"), list):
        for x in o["kimeler"]:
            _hedef_ekle(x)
    for es in _ODA_ETIKET_RX.finditer(metin):
        _hedef_ekle(es.group(1))
    # İnsan 'Yanıtla' deyip @ yazmazsa hedefi yanıttan çıkar; ajanlar sohbeti bitirebilmek için hedefi açıkça yazar
    if tur == "insan" and not kimeler and ref_m and ref_m.get("kim") and katla(ref_m["kim"]) != katla(kim):
        _hedef_ekle(ref_m["kim"])
    kime = kimeler[0] if kimeler else ""
    etiket = o.get("etiket") if o.get("etiket") in ODA_ETIKETLER else "bilgi"

    ayar = D.setdefault("oda_ayar", {"duraklatildi": False, "ajan_zincir": 0, "ajan_tur_sinir": ODA_AJAN_TUR_MAX})
    sinir = max(1, int(ayar.get("ajan_tur_sinir") or ODA_AJAN_TUR_MAX))
    zincir = int(ayar.get("ajan_zincir") or 0)
    simdi_f = time.time()
    ajan_tur = None
    son_tur = False

    anahtar = katla(kim)
    pencere = None
    if tur == "ajan":   # 1) yalnız denetim: hiçbir durum değişmez
        ajan_tur = _oda_ajan_turu(o, kim)
        if ajan_tur == "sistem":
            son_sistem = _ODA_SON_ZAMAN.get(anahtar + "\0sistem")
            if son_sistem and simdi_f - son_sistem[0] < ODA_SISTEM_ARALIK:
                raise _oda_red(kim, tur, "Bu ajanın hata bildirimi az önce yazıldı (tekrar edilmedi)", "sistem_tekrar")
            etiket = "uyari"
        else:
            if ayar.get("duraklatildi"):
                raise _oda_red(kim, tur, "Oda duraklatıldı: ajanlar susturuldu. Bir ekip üyesi Oda'da '▶ Devam ettir'e basana ya da yazana kadar ajan mesajı gitmez.", "duraklatildi")
            if ajan_tur == "kopru" and zincir >= sinir:
                if zincir == sinir and _kapanis_yaniti_mi(kim, yanit):
                    son_tur = True
                else:
                    raise _oda_red(kim, tur, f"Tur kilidi: ajanlar üst üste {sinir} kez otomatik yanıtlaştı. Bir ekip üyesi yazana ya da '▶ Devam ettir'e basana kadar otomatik yanıtlar durdu.", "tur_kilidi")
            onceki = _ODA_SON_ZAMAN.get(anahtar)
            if onceki:
                oz, om = onceki
                if om == metin and (simdi_f - oz) < 60:
                    raise _oda_red(kim, tur, "Aynı mesaj az önce gönderildi (tekrar engellendi)", "tekrar")
                if ODA_AJAN_BEKLE > 0 and (simdi_f - oz) < ODA_AJAN_BEKLE:
                    raise _oda_red(kim, tur, f"Çok hızlı mesaj gönderildi; {ODA_AJAN_BEKLE:g} sn bekle", "hizli")
            if ajan_tur == "dogrudan":
                pencere = [z for z in _ODA_DOGRUDAN.get(anahtar, []) if simdi_f - z < ODA_DOGRUDAN_PENCERE]
                if len(pencere) >= ODA_DOGRUDAN_MAX:
                    raise _oda_red(kim, tur, f"{kim} son {ODA_DOGRUDAN_PENCERE // 60} dakikada {ODA_DOGRUDAN_MAX} doğrudan mesaj yazdı; biraz bekle ya da bir ekip üyesi Oda'ya yazsın.", "dogrudan_sinir")

    if uzun:   # 2) uzun metnin tamamı eke (alan doluysa burada reddedilir, durum hâlâ değişmemiştir)
        ek = oda_metin_eke_yaz(metin, kim)
        not_yazi = f"\n\n(Mesajın tamamı ekte: {ODA_UZUN_EK_AD})"
        metin_tam = metin
        metin = oda_kirp(metin, harf_siniri - len(not_yazi)) + not_yazi
        ekler = ekler + [ek]
    else:
        metin_tam = metin

    # 3) durum güncelle
    if tur == "ajan":
        if ajan_tur == "sistem":
            _ODA_SON_ZAMAN[anahtar + "\0sistem"] = (simdi_f, "")
        else:
            _ODA_SON_ZAMAN[anahtar] = (simdi_f, metin_tam)
            if ajan_tur == "kopru":
                ayar["ajan_zincir"] = zincir + 1
            else:
                # İnsanın isteğiyle yazıldı: insan mesajı gibi yeni bir sohbet açar (hedef ajan yanıt verebilsin)
                pencere.append(simdi_f)
                _ODA_DOGRUDAN[anahtar] = pencere
                ayar["ajan_zincir"] = 0
    else:
        ayar["ajan_zincir"] = 0
        ayar["duraklatildi"] = False

    sim = datetime.datetime.now(TZ)
    m = {
        "id": yeni_id(),
        "z": int(sim.timestamp()),
        "saat": sim.strftime("%d.%m %H:%M"),
        "kim": kim,
        "tur": tur,
        "kime": kime,
        "yanit": yanit,
        "etiket": etiket,
        "metin": metin,
    }
    if kimeler:
        m["kimeler"] = kimeler
    if ajan_tur:
        m["kaynak"] = ajan_tur
    if ajan_tur == "sistem":
        m["sistem"] = True
    if son_tur:
        m["son_tur"] = True
    if ekler:
        m["ekler"] = ekler
        for e in ekler:
            ODA_EK_BEKLEYEN.pop(e["id"], None)
    ODA.append(m)
    if tur == "ajan":
        if ajan_kopruyle_calisiyor(kim):
            # Köprü hâlâ bu ajanı çalıştırıyor: "düşünüyor" penceresini kapatma (yoksa aynı çalıştırmadaki
            # ikinci yazım doğrudan sayılıp tur sayacını sıfırlardı); köprü bitince kendisi "hazir" der.
            AJAN_DURUM[katla(kim)]["son_gorulme"] = int(time.time())
        else:
            ajan_durum_guncelle({"kim": kim, "durum": "hazir", "not": ""})
    if len(ODA) > ODA_MAX:
        del ODA[:-ODA_MAX]
        oda_dosya_yenile()
    else:
        try:
            os.makedirs(VERI, exist_ok=True)
            with open(ODA_DOSYA, "a", encoding="utf-8") as f:
                f.write(json.dumps(m, ensure_ascii=False, separators=(",", ":")) + "\n")
        except OSError:
            pass
    oda_olay_yayinla(m)
    hedef_ek = (" → " + ", ".join(f"@{x}" for x in kimeler)) if kimeler else ""
    ek_yazi = (f" [+{len(ekler)} dosya: " + ", ".join(e["ad"] for e in ekler) + "]") if ekler else ""
    tur_yazi = tur if not ajan_tur else f"{tur}/{ajan_tur}"
    olay_yaz("oda_yaz", "oda", f"Oda mesajı ({tur_yazi}{hedef_ek}): {kisa(metin, 80)}{kisa(ek_yazi, 120)}", kim=kim, id=m["id"])
    if tur == "ajan" and ajan_tur == "kopru" and int(ayar.get("ajan_zincir") or 0) >= sinir and zincir < sinir:
        print(f"[oda] tur kilidi devrede ({sinir} otomatik ajan turu)", flush=True)
    return m


def oda_ekleri_coz(ham):
    """Mesaja eklenecek, Oda'ya yeni yüklenmiş (bekleyen) ek kimliklerini denetler."""
    if not ham:
        return []
    if isinstance(ham, str):
        ham = [x for x in re.split(r"[\s,]+", ham) if x]
    if not isinstance(ham, list):
        raise Hata("ekler bir kimlik listesi olmalı")
    ekler, gordu = [], set()
    for x in ham:
        eid = str((x.get("id") if isinstance(x, dict) else x) or "").strip()
        if not eid or eid in gordu:
            continue
        b = ODA_EK_BEKLEYEN.get(eid)
        if not b:
            raise Hata(f"Ek bulunamadı ya da zaten gönderildi: {eid} (önce /api/oda/ek ile yükle)")
        gordu.add(eid)
        ekler.append({"id": eid, "ad": b["ad"], "boyut": b["boyut"]})
    if len(ekler) > ODA_EK_MAX:
        raise Hata(f"Bir mesaja en çok {ODA_EK_MAX} dosya eklenir")
    return ekler


def oda_ek_yolu(eid):
    return os.path.join(ODA_EK_DIZIN, eid)


def oda_ek_diskten_sil(eid):
    try:
        os.remove(oda_ek_yolu(eid))
    except OSError:
        pass


def oda_ek_bul(eid):
    """GET için: bekleyen ya da mesaja bağlı ek kaydı (silinmişse 'silindi': True)."""
    if eid in ODA_EK_BEKLEYEN:
        return ODA_EK_BEKLEYEN[eid]
    for m in reversed(ODA):
        for e in m.get("ekler") or []:
            if e.get("id") == eid:
                return e
    return None


def oda_ek_yer_ac(n):
    """Toplam ek alanı dolarsa en eski mesaj eklerini diskten siler (kayıt sohbette kalır)."""
    if n > ODA_EK_TOPLAM:
        raise Hata("Dosya Oda ek alanından büyük")
    kullanilan = sum(b["boyut"] for b in ODA_EK_BEKLEYEN.values()) + \
        sum(e.get("boyut", 0) for m in ODA for e in (m.get("ekler") or []) if not e.get("silindi"))
    degisti_mi = False
    for m in ODA:
        if kullanilan + n <= ODA_EK_TOPLAM:
            break
        for e in m.get("ekler") or []:
            if not e.get("silindi"):
                oda_ek_diskten_sil(e["id"])
                e["silindi"] = True
                kullanilan -= e.get("boyut", 0)
                degisti_mi = True
    if degisti_mi:
        oda_dosya_yenile()
    if kullanilan + n > ODA_EK_TOPLAM:
        raise Hata("Oda ek alanı dolu; biraz sonra yeniden dene")


def oda_ek_temizle():
    """Süresi dolan ekleri, mesaja bağlanmamış yüklemeleri ve sahipsiz dosyaları diskten kaldırır."""
    simdi_z = time.time()
    for eid, b in list(ODA_EK_BEKLEYEN.items()):
        if simdi_z - b["z"] > ODA_EK_BEKLE_SN:
            ODA_EK_BEKLEYEN.pop(eid, None)
            oda_ek_diskten_sil(eid)
    sinir = simdi_z - ODA_EK_GUN * 86400
    degisti_mi = False
    canli = set(ODA_EK_BEKLEYEN)
    for m in ODA:
        for e in m.get("ekler") or []:
            if e.get("silindi"):
                continue
            if m.get("z", 0) < sinir:
                oda_ek_diskten_sil(e["id"])
                e["silindi"] = True
                degisti_mi = True
            else:
                canli.add(e["id"])
    if degisti_mi:
        oda_dosya_yenile()
    try:
        adlar = os.listdir(ODA_EK_DIZIN)
    except OSError:
        adlar = []
    for ad in adlar:   # sahipsiz: silinen ya da ODA_MAX ile düşen mesajın eki
        kok = ad[:-5] if ad.endswith(".part") else ad
        if kok in canli:
            continue
        yol = os.path.join(ODA_EK_DIZIN, ad)
        try:
            if ad.endswith(".part") and simdi_z - os.path.getmtime(yol) < ODA_EK_BEKLE_SN:
                continue   # yükleme sürüyor olabilir
            os.remove(yol)
        except OSError:
            pass


def oda_ek_satiri(e):
    if e.get("silindi"):
        return f"  📎 {e['ad']} ({boyut_yazi(e.get('boyut', 0))}) — süresi doldu, dosya silindi"
    return f"  📎 {e['ad']} ({boyut_yazi(e.get('boyut', 0))}) /api/oda/ek/{e['id']} [ek:{e['id']}]"


def oda_al(limit=20, son_id=None, kime=None, etiket=None, yalniz_etiket=False):
    bas = 0
    if son_id:
        for i, m in enumerate(ODA):
            if m["id"] == son_id:
                bas = i + 1
                break
    dilim = ODA[bas:]
    if kime:
        hedefler = _ajan_eslesen_adlar(kime)
        if hedefler:
            suzulmus = []
            for m in dilim:
                if etiket_norm(m.get("kim")) in hedefler:
                    continue
                m_hedef = _mesaj_hedef_anahtarlar(m)
                if (m_hedef & hedefler) or ("herkes" in m_hedef and (not yalniz_etiket or m.get("tur") == "insan")):
                    suzulmus.append(m)
                elif not yalniz_etiket and not m_hedef and katla(m.get("kime")) in ("", "herkes"):
                    suzulmus.append(m)
            dilim = suzulmus
    if etiket and etiket in ODA_ETIKETLER:
        dilim = [m for m in dilim if m.get("etiket") == etiket]
    lim = max(1, min(100, int(limit or 20)))
    return dilim[-lim:], len(dilim)


def oda_metin(limit=20, son_id=None, kime=None, etiket=None, yalniz_etiket=False):
    liste, toplam = oda_al(limit=limit, son_id=son_id, kime=kime, etiket=etiket, yalniz_etiket=yalniz_etiket)
    ayar = D.get("oda_ayar") or {}
    sinir = int(ayar.get("ajan_tur_sinir") or ODA_AJAN_TUR_MAX)
    zincir = int(ayar.get("ajan_zincir") or 0)
    durum = ("DURAKLATILDI (ajan mesajı gitmez; bir ekip üyesi devam ettirmeli)" if ayar.get("duraklatildi") else
             (f"TUR KİLİDİ: {sinir} otomatik ajan turu doldu, köprüler susuyor; insan mesajı ya da insanın kendi ajanına "
              "verdiği doğrudan istek yeni tur açar" if zincir >= sinir else f"açık (otomatik ajan turu: {zincir}/{sinir})"))
    bas = f"# Khipu Oda ({datetime.datetime.now(TZ).strftime('%d.%m.%Y %H:%M')}) — {durum}"
    alt = f"Gösterilen: {len(liste)}/{toplam}" + (f" (hedef: {kime})" if kime else "") + (f" (son_id sonrası)" if son_id else "")
    if not liste:
        return f"{bas}\n{alt}\n\n(Yeni mesaj yok.)\n"
    satirlar = [bas, alt, ""]
    for m in liste:
        kimeler = m.get("kimeler") or ([m["kime"]] if m.get("kime") else [])
        hedef = (" → " + ", ".join(f"@{x}" for x in kimeler)) if kimeler else ""
        et = f" [{m['etiket'].upper()}]" if m.get("etiket") and m["etiket"] != "bilgi" else ""
        yn = f" (yanıt:{m['yanit']})" if m.get("yanit") else ""
        tur_e = "SİSTEM" if m.get("sistem") else m["tur"].upper()
        satirlar.append(f"- [{m['saat']}] [{tur_e}] {m['kim']}{hedef}{et}{yn} [id:{m['id']}]: {m['metin']}")
        for e in m.get("ekler") or []:
            satirlar.append(oda_ek_satiri(e))
    return "\n".join(satirlar) + "\n"


# ---------- ortak kota izleme (salt-okunur) ----------

def _kota_gizli_var_mi(s):
    return bool(KOTA_GIZLI_RX.search(str(s or "")))


def _kota_temiz_metin(v, max_len, ne):
    if not isinstance(v, str):
        raise Hata(f"{ne} metin olmalı")
    s = "".join(c for c in v if ord(c) >= 32)
    s = " ".join(s.split())
    if not s:
        raise Hata(f"{ne} boş olamaz")
    if len(s) > max_len:
        raise Hata(f"{ne} en çok {max_len} harf olabilir")
    if _kota_gizli_var_mi(s):
        raise Hata(f"{ne} içinde e-posta, IP ya da gizli anahtar olamaz")
    return s


def _kota_yuzde(v, ne="kalan", bos_izin=False):
    if v is None:
        if bos_izin:
            return None
        raise Hata(f"{ne} boş olamaz")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise Hata(f"{ne} sayı olmalı")
    f = float(v)
    if not math.isfinite(f):
        raise Hata(f"{ne} sonlu sayı olmalı")
    return int(round(max(0.0, min(100.0, f))))


def _kota_zaman_coz(v):
    """Epoch saniye veya ISO-8601 metnini epoch int'e çevirir; epoch-0/geçersiz -> None."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        raise Hata("sifirlama geçersiz")
    if isinstance(v, (int, float)):
        f = float(v)
        if not math.isfinite(f):
            raise Hata("sifirlama geçersiz")
        z = int(f)
        if z > 10**12:
            z = z // 1000
        return z if z >= 86400 else None
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        try:
            dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            z = int(dt.timestamp())
            return z if z >= 86400 else None
        except ValueError:
            raise Hata("sifirlama zaman biçimi bozuk")
    raise Hata("sifirlama geçersiz")


def _kota_pencere_denetle(p, ne):
    if p is None:
        return None
    if not isinstance(p, dict):
        raise Hata(f"{ne} nesne olmalı")
    bilinmeyen = set(p.keys()) - KOTA_PENCERE_ALANLAR
    if bilinmeyen:
        raise Hata(f"{ne} içinde bilinmeyen alan: {', '.join(sorted(bilinmeyen))}")
    if "kalan" not in p:
        raise Hata(f"{ne}.kalan gerekli")
    return {
        "kalan": _kota_yuzde(p.get("kalan"), f"{ne}.kalan"),
        "sifirlama": _kota_zaman_coz(p.get("sifirlama")),
    }


def _kota_ek_denetle(liste):
    if liste is None:
        return []
    if not isinstance(liste, list):
        raise Hata("ek_pencereler liste olmalı")
    if len(liste) > KOTA_EK_MAX:
        raise Hata(f"ek_pencereler en çok {KOTA_EK_MAX} öğe olabilir")
    sonuc = []
    for o in liste:
        if not isinstance(o, dict):
            raise Hata("ek_pencereler öğesi nesne olmalı")
        bilinmeyen = set(o.keys()) - KOTA_EK_ALANLAR
        if bilinmeyen:
            raise Hata(f"ek_pencereler içinde bilinmeyen alan: {', '.join(sorted(bilinmeyen))}")
        sonuc.append({
            "ad": _kota_temiz_metin(o.get("ad"), 24, "ek_pencereler.ad"),
            "kalan": _kota_yuzde(o.get("kalan"), "ek_pencereler.kalan", bos_izin=True),
            "sifirlama": _kota_zaman_coz(o.get("sifirlama")),
        })
    return sonuc


def kota_hesap_denetle(o, mevcut=None, sunucu_damgasi=False):
    """Tek bir kota hesabını sıkı şema/enum/gizli-sızıntı kurallarıyla doğrular."""
    if not isinstance(o, dict):
        raise Hata("Hesap nesne olmalı")
    bilinmeyen = set(o.keys()) - KOTA_HESAP_ALANLAR
    if bilinmeyen:
        raise Hata(f"Bilinmeyen alan: {', '.join(sorted(bilinmeyen))}")
    aid = o.get("id")
    if not isinstance(aid, str) or not KOTA_ID_RX.fullmatch(aid):
        raise Hata("Geçersiz hesap id (yalnız küçük harf, rakam, - ve _, en çok 32 harf)")

    ham_sag = o.get("saglayici")
    if ham_sag is None and mevcut:
        saglayici = mevcut["saglayici"]
    else:
        if not isinstance(ham_sag, str):
            raise Hata("saglayici gerekli")
        saglayici = KOTA_SAGLAYICI_ES.get(ham_sag.strip().lower())
        if not saglayici:
            raise Hata("Geçersiz saglayici (claude, antigravity, codex)")

    if "etiket" in o and o.get("etiket") is not None:
        etiket = _kota_temiz_metin(o.get("etiket"), 24, "etiket")
    elif mevcut:
        etiket = mevcut["etiket"]
    else:
        raise Hata("etiket gerekli")

    if "sira" in o and o.get("sira") is not None:
        sr = o.get("sira")
        if isinstance(sr, bool) or not isinstance(sr, int) or not (0 <= sr <= 9999):
            raise Hata("sira 0..9999 arası tam sayı olmalı")
        sira = sr
    elif mevcut:
        sira = mevcut["sira"]
    else:
        sira = (KOTA_SAGLAYICI_SIRA.get(saglayici, 9) + 1) * 100

    durum = o.get("durum", "ok")
    if durum not in KOTA_DURUMLAR:
        raise Hata("durum 'ok' veya 'bilinmiyor' olmalı")

    neden = o.get("neden")
    if neden is not None:
        if not isinstance(neden, str):
            raise Hata("neden metin olmalı")
        neden = neden.strip().lower()
        if not neden:
            neden = None
        elif _kota_gizli_var_mi(neden) or neden not in KOTA_NEDENLER:
            raise Hata("Geçersiz neden kodu")

    bes_saat = _kota_pencere_denetle(o.get("bes_saat"), "bes_saat")
    haftalik = _kota_pencere_denetle(o.get("haftalik"), "haftalik")
    ek_pencereler = _kota_ek_denetle(o.get("ek_pencereler"))

    if "guncellendi" in o:
        g_ham = o.get("guncellendi")
        if g_ham is None:
            guncellendi = None
        else:
            if isinstance(g_ham, bool) or not isinstance(g_ham, (int, float)) or not math.isfinite(float(g_ham)):
                raise Hata("guncellendi geçersiz")
            guncellendi = max(0, min(simdi() + 60, int(g_ham)))
    else:
        guncellendi = simdi() if durum == "ok" else (mevcut.get("guncellendi") if mevcut else None)
    if sunucu_damgasi and durum == "ok":
        guncellendi = simdi()

    return {
        "id": aid,
        "etiket": etiket,
        "saglayici": saglayici,
        "sira": sira,
        "durum": durum,
        "neden": neden,
        "bes_saat": bes_saat,
        "haftalik": haftalik,
        "ek_pencereler": ek_pencereler,
        "guncellendi": guncellendi,
    }


def _kota_onkayit_coz(ham):
    """KHIPU_KOTA_HESAPLAR ortam değişkenini (JSON listesi veya id:saglayici:etiket,...) çözer."""
    ham = str(ham or "").strip()
    if not ham:
        return {}
    sonuc = {}
    if ham.startswith("["):
        try:
            liste = json.loads(ham)
        except ValueError:
            return {}
        if not isinstance(liste, list):
            return {}
        for idx, o in enumerate(liste[:KOTA_MAX_HESAP]):
            if not isinstance(o, dict):
                continue
            kopya = {
                "id": o.get("id"),
                "saglayici": o.get("saglayici"),
                "etiket": o.get("etiket") or o.get("id"),
                "sira": o.get("sira", (idx + 1) * 10),
                "durum": "bilinmiyor",
                "neden": None,
                "bes_saat": None,
                "haftalik": None,
                "ek_pencereler": [],
                "guncellendi": None,
            }
            try:
                h = kota_hesap_denetle(kopya)
                sonuc[h["id"]] = h
            except Hata:
                pass
        return sonuc

    for idx, parca in enumerate(ham.split(",")):
        parca = parca.strip()
        if not parca or len(sonuc) >= KOTA_MAX_HESAP:
            continue
        bol = [x.strip() for x in parca.split(":")]
        if len(bol) < 2:
            continue
        aid, sag = bol[0], bol[1]
        etiket = bol[2] if len(bol) >= 3 and bol[2] else aid
        sira = (idx + 1) * 10
        if len(bol) >= 4 and bol[3].isdigit():
            sira = int(bol[3])
        try:
            h = kota_hesap_denetle({
                "id": aid,
                "saglayici": sag,
                "etiket": etiket,
                "sira": sira,
                "durum": "bilinmiyor",
                "neden": None,
                "bes_saat": None,
                "haftalik": None,
                "ek_pencereler": [],
                "guncellendi": None,
            })
            sonuc[h["id"]] = h
        except Hata:
            pass
    return sonuc


def _kota_sirali_hesaplar():
    return sorted(
        KOTA.values(),
        key=lambda a: (a.get("sira", 999), KOTA_SAGLAYICI_SIRA.get(a.get("saglayici"), 9), a.get("id", "")),
    )


def _kota_gorunum_imza():
    return json.dumps(_kota_sirali_hesaplar(), ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def kota_yukle():
    global _KOTA_SON_GORUNUM
    KOTA_ONKAYIT.clear()
    KOTA_ONKAYIT.update(_kota_onkayit_coz(os.environ.get("KHIPU_KOTA_HESAPLAR", "")))
    KOTA.clear()
    for aid, h in KOTA_ONKAYIT.items():
        KOTA[aid] = dict(h)
    if os.path.exists(KOTA_DOSYA):
        try:
            with open(KOTA_DOSYA, encoding="utf-8") as f:
                kayitli = json.load(f)
            liste = kayitli.get("hesaplar") if isinstance(kayitli, dict) else kayitli
            if isinstance(liste, list):
                for o in liste:
                    if not isinstance(o, dict):
                        continue
                    aid = o.get("id")
                    if aid not in KOTA and len(KOTA) >= KOTA_MAX_HESAP:
                        continue
                    mevcut = KOTA_ONKAYIT.get(aid) or KOTA.get(aid)
                    try:
                        h = kota_hesap_denetle(o, mevcut=mevcut)
                        if aid in KOTA_ONKAYIT:
                            h["sira"] = KOTA_ONKAYIT[aid]["sira"]
                        KOTA[h["id"]] = h
                    except Hata:
                        pass
        except (OSError, ValueError):
            pass
    _KOTA_SON_GORUNUM = _kota_gorunum_imza()


def kota_kaydet():
    with kota_kayit_kilit:
        with kilit:
            veri = json.dumps({"hesaplar": _kota_sirali_hesaplar()}, ensure_ascii=False, separators=(",", ":"))
        try:
            os.makedirs(VERI, exist_ok=True)
            gecici = KOTA_DOSYA + ".gecici"
            with open(gecici, "w", encoding="utf-8") as f:
                f.write(veri)
            os.replace(gecici, KOTA_DOSYA)
        except OSError:
            pass


def kota_etkin(hesap, simdi_z=None, bayat_sn=None):
    """Hesabın etkin kalan yüzdesi ve engelleyici sıfırlama zamanını hesaplar.

    Haftalık kota %0 ise 5 saatlik kota yüksek görünse bile etkin kalan %0'a
    bastırılır ve engelleyici sıfırlama haftalık sıfırlama zamanı olur.
    """
    simdi_z = simdi() if simdi_z is None else int(simdi_z)
    bayat_sn = KOTA_BAYAT_SN if bayat_sn is None else int(bayat_sn)
    gunc = hesap.get("guncellendi")
    if hesap.get("durum") != "ok" or not gunc or (simdi_z - gunc) > bayat_sn:
        bayat = bool(hesap.get("durum") == "ok" and gunc and (simdi_z - gunc) > bayat_sn)
        return {
            "durum": "bilinmiyor",
            "bayat": bayat,
            "kalan": None,
            "sifirlama": None,
            "haftalik_kilit": False,
        }
    b = hesap.get("bes_saat")
    h = hesap.get("haftalik")
    if h is not None and h.get("kalan") == 0:
        return {
            "durum": "ok",
            "bayat": False,
            "kalan": 0,
            "sifirlama": h.get("sifirlama"),
            "haftalik_kilit": True,
        }
    adaylar = [w for w in (b, h) if w is not None and w.get("kalan") is not None]
    if not adaylar:
        return {
            "durum": "ok",
            "bayat": False,
            "kalan": None,
            "sifirlama": None,
            "haftalik_kilit": False,
        }
    dar = min(adaylar, key=lambda w: (w["kalan"], w["sifirlama"] if w.get("sifirlama") is not None else 10**18))
    return {
        "durum": "ok",
        "bayat": False,
        "kalan": dar["kalan"],
        "sifirlama": dar.get("sifirlama"),
        "haftalik_kilit": False,
    }


def kota_genel():
    return {
        "sunucu_z": simdi(),
        "bayat_sn": KOTA_BAYAT_SN,
        "hesaplar": [dict(a) for a in _kota_sirali_hesaplar()],
    }


def kota_metin():
    sim_z = simdi()
    bas = f"# Khipu Kota ({datetime.datetime.now(TZ).strftime('%d.%m.%Y %H:%M')})"
    hesaplar = _kota_sirali_hesaplar()
    if not hesaplar:
        return f"{bas}\n\n(Tanımlı kota hesabı yok.)\n"
    satirlar = [bas, f"Bayatlama eşiği: {KOTA_BAYAT_SN} sn", ""]
    for h in hesaplar:
        etk = kota_etkin(h, simdi_z=sim_z, bayat_sn=KOTA_BAYAT_SN)
        if etk["durum"] != "ok":
            neden = "bayat" if etk["bayat"] else (h.get("neden") or "bilinmiyor")
            satirlar.append(f"- [{h['saglayici']}] {h['etiket']} ({h['id']}): bilinmiyor ({neden})")
            continue
        parca = []
        if h.get("bes_saat") is not None:
            b = h["bes_saat"]
            ek = f" (sıfırlama {saat(b['sifirlama'])})" if b.get("sifirlama") else ""
            parca.append(f"5s: %{b['kalan']}{ek}")
        if h.get("haftalik") is not None:
            hf = h["haftalik"]
            ek = f" (sıfırlama {saat(hf['sifirlama'])})" if hf.get("sifirlama") else ""
            parca.append(f"7g: %{hf['kalan']}{ek}")
        for ekp in h.get("ek_pencereler") or []:
            if ekp.get("kalan") is not None:
                parca.append(f"{ekp['ad']}: %{ekp['kalan']}")
        kilit_not = " [haftalık tükendi -> %0]" if etk["haftalik_kilit"] else ""
        etk_yuz = f"%{etk['kalan']}" if etk["kalan"] is not None else "—"
        detay = " | ".join(parca) if parca else "pencere yok"
        satirlar.append(f"- [{h['saglayici']}] {h['etiket']} ({h['id']}): {etk_yuz}{kilit_not} ({detay})")
    return "\n".join(satirlar) + "\n"


def kota_yayinla():
    """Görünür kota görüntüsü değiştiyse SSE'ye yayınlar; D['surum'] ve kirli dokunulmaz."""
    global _KOTA_SON_GORUNUM
    imza = _kota_gorunum_imza()
    if imza == _KOTA_SON_GORUNUM:
        return False
    _KOTA_SON_GORUNUM = imza
    veri = json.dumps(genel(), ensure_ascii=False, separators=(",", ":"))
    for q in list(dinleyiciler):
        try:
            q.get_nowait()
        except queue.Empty:
            pass
        try:
            q.put_nowait(veri)
        except queue.Full:
            pass
    return True


def kota_guncelle(o):
    """POST /api/kota gövdesini doğrular, birleştirir veya değiştirir, kalıcı kaydeder."""
    if not isinstance(o, dict):
        raise Hata("JSON nesnesi bekleniyor")
    if "hesaplar" in o or "mod" in o:
        bilinmeyen = set(o.keys()) - {"mod", "hesaplar"}
        if bilinmeyen:
            raise Hata(f"Bilinmeyen alan: {', '.join(sorted(bilinmeyen))}")
        mod = o.get("mod", "birlestir")
        if mod not in ("birlestir", "degistir"):
            raise Hata("mod 'birlestir' veya 'degistir' olmalı")
        liste = o.get("hesaplar")
        if not isinstance(liste, list):
            raise Hata("hesaplar liste olmalı")
        if mod == "birlestir" and not liste:
            raise Hata("hesaplar boş olamaz")
    else:
        mod = "birlestir"
        liste = [o]

    if len(liste) > KOTA_MAX_HESAP:
        raise Hata(f"En çok {KOTA_MAX_HESAP} hesap gönderilebilir")

    if mod == "degistir":
        yeni_harita = {aid: dict(h) for aid, h in KOTA_ONKAYIT.items()}
    else:
        yeni_harita = {aid: dict(h) for aid, h in KOTA.items()}

    gorulen = set()
    for oge in liste:
        if not isinstance(oge, dict):
            raise Hata("Hesap nesne olmalı")
        aid = oge.get("id")
        if isinstance(aid, str) and aid in gorulen:
            raise Hata(f"Yinelenen hesap id: {aid}")
        mevcut = yeni_harita.get(aid) if isinstance(aid, str) else None
        h = kota_hesap_denetle(oge, mevcut=mevcut, sunucu_damgasi=True)
        if h["id"] in KOTA_ONKAYIT and "sira" not in oge:
            h["sira"] = KOTA_ONKAYIT[h["id"]]["sira"]
        if (
            mod == "birlestir"
            and mevcut
            and mevcut.get("durum") == "ok"
            and (mevcut.get("bes_saat") is not None or mevcut.get("haftalik") is not None)
            and h["durum"] == "bilinmiyor"
            and h["bes_saat"] is None
            and h["haftalik"] is None
            and (h["neden"] is None or h["neden"] in KOTA_GECICI_NEDENLER)
        ):
            # Geçici hatalarda (429/ağ kesintisi) son geçerli okumayı koru; bayatlama süresine bırak
            h["durum"] = "ok"
            h["bes_saat"] = mevcut.get("bes_saat")
            h["haftalik"] = mevcut.get("haftalik")
            h["ek_pencereler"] = mevcut.get("ek_pencereler") or []
            h["guncellendi"] = mevcut.get("guncellendi")
        if h["id"] not in yeni_harita and len(yeni_harita) >= KOTA_MAX_HESAP:
            raise Hata(f"En çok {KOTA_MAX_HESAP} hesap saklanabilir")
        yeni_harita[h["id"]] = h
        gorulen.add(h["id"])

    KOTA.clear()
    KOTA.update(yeni_harita)
    degisti_mi = kota_yayinla()
    return {"degisti": degisti_mi}


def kota_ip_izinli(ip_str):
    """Loopback (127.0.0.0/8, ::1) veya Tailscale (100.64.0.0/10, fd7a:115c:a1e0::/48) mi?"""
    ham = str(ip_str or "").strip()
    if ham.startswith("::ffff:"):
        ham = ham[7:]
    try:
        addr = ipaddress.ip_address(ham)
    except ValueError:
        return False
    if addr.is_loopback:
        return True
    return any(addr in ag for ag in KOTA_TAILSCALE_AGLAR if addr.version == ag.version)


D = yukle()
olay_yukle()
oda_yukle()
kota_yukle()


# ---------- yardımcılar ----------

def temiz(s, n, ne="Not"):
    s = " ".join(str(s or "").split())
    if not s:
        raise Hata(f"{ne} boş olamaz")
    if len(s) > n:
        raise Hata(f"{ne} en çok {n} harf olabilir ({len(s)} yazıldı)")
    return s


def olay(k, ne, **ek):
    """Kartın gizli zaman kaydı: ne zaman eklendi, taşındı, silindi..."""
    k.setdefault("gecmis", []).append({"ne": ne, "z": simdi(), **ek})


def tahta(ad):
    t = D["tahtalar"].get(ad)
    if not t:
        raise Hata("Böyle bir tahta yok")
    return t


def kartli(ad):
    t = tahta(ad)
    if not t["kartli"]:
        raise Hata("Bu tahtada kart yok")
    return t


def sutunlu(ad):
    t = tahta(ad)
    if not (t.get("kartli") or t.get("dosyali")):
        raise Hata("Bu tahtada sütun yok")
    return t


def dosya_bul(did):
    for d in D["tahtalar"]["dosya"]["dosyalar"]:
        if d["id"] == did:
            return d
    raise Hata("Dosya bulunamadı (başkası silmiş olabilir)")


def dosya_yolu(did):
    return os.path.join(DOSYA_DIZIN, did)


def baglanti_mi(d):
    """Dosyalar listesindeki bağlantı kaydı: diskte dosyası yoktur."""
    return d.get("tur") == "baglanti"


def diskten_sil(d):
    if baglanti_mi(d):
        return
    try:
        os.remove(dosya_yolu(d["id"]))
    except OSError:
        pass


def url_denetle(url):
    """Yalnız http/https; boşluk ve görünmez harf yok. Temiz adresi döndürür."""
    url = str(url or "").strip()
    if not url:
        raise Hata("Bağlantı boş")
    if len(url) > BAGLANTI_HARF:
        raise Hata(f"Bağlantı en çok {BAGLANTI_HARF} harf olabilir")
    if any(c.isspace() or unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp", "Zs") for c in url):
        raise Hata("Bağlantıda boşluk ya da görünmez harf olamaz")
    p = urlparse(url)
    if p.scheme.lower() not in ("http", "https") or not p.netloc:
        raise Hata("Yalnız http:// ya da https:// ile başlayan bağlantı eklenir")
    try:
        p.port   # bozuk port: hata verir
    except ValueError:
        raise Hata("Bağlantı bozuk")
    if not p.hostname:
        raise Hata("Bağlantı bozuk")
    return url


def baglanti_basligi(url):
    """Adresten okunur ad: Drive klasörü, Google tablo... yoksa alan adı + kısa yol."""
    p = urlparse(url)
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    yol = p.path or ""
    if host == "drive.google.com":
        if "/folders/" in yol:
            return "Drive klasörü"
        if "/file/" in yol or yol.rstrip("/") in ("/open", "/uc"):
            return "Drive dosyası"
        return "Google Drive"
    if host == "docs.google.com":
        for parca, ad in (("/document/", "Google doküman"), ("/spreadsheets/", "Google tablo"),
                          ("/presentation/", "Google sunu"), ("/forms/", "Google form")):
            if parca in yol + "/":
                return ad
    parcalar = [unquote(x) for x in yol.split("/") if x][:2]
    kisa_yol = "/".join(parcalar)
    if len(kisa_yol) > 40:
        kisa_yol = kisa_yol[:39] + "…"
    return (host + ("/" + kisa_yol if kisa_yol else ""))[:150] or "bağlantı"


def _baglanti_ekle(url, kim, aciklama, sutun=None, ek=None):
    """kilit içinde çağır; degisti() çağırmaz."""
    url = url_denetle(url)
    aciklama = " ".join(str(aciklama or "").split())
    if len(aciklama) > ACIKLAMA_HARF:
        raise Hata(f"Açıklama en çok {ACIKLAMA_HARF} harf olabilir")
    kim = " ".join(str(kim or "").split())[:30] or "?"
    t = D["tahtalar"]["dosya"]
    d = {"id": yeni_id(), "tur": "baglanti", "url": url, "ad": baglanti_basligi(url), "boyut": 0,
         "aciklama": aciklama, "kim": kim, "sutun": dosya_sutunu(t, sutun, kim), "zaman": simdi(), **(ek or {})}
    t["dosyalar"].insert(0, d)
    olay_yaz("baglanti_ekle", "dosya",
             f"Bağlantı eklendi ({sutun_adi(t, d['sutun'])}): {d['aciklama'] or d['ad']}",
             kim=kim, id=d["id"], url=url)
    return d


def baglanti_kaydet(url, kim, aciklama, sutun=None, ek=None):
    """Bağlantıyı dosya gibi sütuna koyar (Telegram, ajan). İçerik indirilmez."""
    with kilit:
        d = _baglanti_ekle(url, kim, aciklama, sutun, ek)
        degisti()
    return d


def alan_denetle(n):
    if n <= 0:
        raise Hata("Dosya boş")
    if n > DOSYA_MAX:
        raise Hata(f"Dosya en çok {DOSYA_MAX // 1024 // 1024} MB olabilir")
    with kilit:
        kullanilan = sum(d["boyut"] for d in D["tahtalar"]["dosya"]["dosyalar"]) + \
            sum(g["dosya"]["boyut"] for g in D["cop"] if g["tur"] == "dosya")
    if kullanilan + n > DOSYA_TOPLAM:
        raise Hata("Dosya alanı doldu (3 GB). Eskileri sil.")


def dosya_kaydet_bayt(ad, bayt, kim, aciklama, sutun=None, ek=None):
    """Bellekteki dosyayı kaydeder (Telegram). Tarayıcı/ajan yüklemesi akışla gelir: dosya_al."""
    alan_denetle(len(bayt))
    ad = "".join(c for c in os.path.basename(str(ad).replace("\\", "/")) if ord(c) >= 32).strip()[:150] or "dosya"
    os.makedirs(DOSYA_DIZIN, exist_ok=True)
    did = yeni_id()
    with open(dosya_yolu(did) + ".part", "wb") as f:
        f.write(bayt)
    os.replace(dosya_yolu(did) + ".part", dosya_yolu(did))
    with kilit:
        t = D["tahtalar"]["dosya"]
        d = {"id": did, "ad": ad, "boyut": len(bayt), "aciklama": " ".join(str(aciklama or "").split()),
             "kim": kim, "sutun": dosya_sutunu(t, sutun, kim), "zaman": simdi(), **(ek or {})}
        t["dosyalar"].insert(0, d)
        olay_yaz("dosya_ekle", "dosya",
                 f"Dosya yüklendi ({sutun_adi(t, d['sutun'])}): {d['aciklama'] or d['ad']} ({d['ad']})",
                 kim=kim, id=d["id"], kaynak=(ek or {}).get("kaynak"))
        degisti()
    return d


def dosya_sutunu(t, sutun, kim):
    """Dosya kimden geldiyse onun sütununa; tanınmayan gönderen (ajan) ayrı Ajanlar havuzuna."""
    s_ham = str(sutun or "").strip()
    if s_ham:
        if s_ham == AJAN_SUTUN or katla(s_ham) in ("ajanlar", "ajan"):
            return AJAN_SUTUN
        if any(s["id"] == s_ham for s in t["sutunlar"]):
            return s_ham
        sk = katla(s_ham)
        for s in t["sutunlar"]:
            if katla(s["ad"]) == sk:
                return s["id"]
    if kim:
        kk = katla(kim)
        for s in t["sutunlar"]:
            if katla(s["ad"]) == kk:
                return s["id"]
    return AJAN_SUTUN


def kart_bul(t, kid):
    for k in t["kartlar"]:
        if k["id"] == kid:
            return k
    raise Hata("Kart bulunamadı (başkası silmiş olabilir)")


def sutun_adi(t, sid):
    if sid == AJAN_SUTUN:
        return "Ajanlar"
    if sid in ALT:
        return ALT_AD[sid]
    for s in t["sutunlar"]:
        if s["id"] == sid:
            return s["ad"]
    return None


def ajan_sutunu_bul_veya_ac(ad, t):
    """Görev tahtasında ayrı Ajanlar havuzunu döndürür; hedef tahtasında Ortak/ilk sütun."""
    if ad == "gorev":
        return AJAN_SUTUN
    for s in t["sutunlar"]:
        if katla(s["ad"]) == "ortak":
            return s["id"]
    if not t["sutunlar"]:
        raise Hata("Bu tahtada sütun yok")
    return t["sutunlar"][0]["id"]


def sutun_coz(ad, t, hedef, varsayilan_ajan=False):
    """Sütunu ID ya da Türkçe adla (ör. 'Kişi 1', 'Ajanlar', 'Askıda', 'Bitti') çözer."""
    h = str(hedef or "").strip()
    if not h:
        if varsayilan_ajan:
            return ajan_sutunu_bul_veya_ac(ad, t)
        raise Hata("Sütun belirtilmedi")
    if ad == "gorev" and (h == AJAN_SUTUN or katla(h) in ("ajanlar", "ajan")):
        return AJAN_SUTUN
    if h in ALT or any(s["id"] == h for s in t["sutunlar"]):
        return h
    hk = katla(h)
    for k, v in ALT_AD.items():
        if katla(v) == hk or k == hk:
            return k
    for s in t["sutunlar"]:
        if katla(s["ad"]) == hk:
            return s["id"]
    raise Hata(f"Sütun bulunamadı: {h}")


def kart_ara(t, kid=None, ara=None):
    """Kartı ID ile ya da metin parçasıyla bulur (birden çok eşleşmede hata verir)."""
    if kid:
        return kart_bul(t, kid)
    q = katla(ara)
    if not q:
        raise Hata("Kart id ya da arama metni gerekli")
    eslesen = [k for k in t["kartlar"] if q in katla(k["metin"])]
    if not eslesen:
        raise Hata(f"Kart bulunamadı: {ara}")
    if len(eslesen) > 1:
        ornek = ", ".join(f"{k['id']}: {kisa(k['metin'], 30)}" for k in eslesen[:4])
        raise Hata(f"Birden çok kart eşleşti ({len(eslesen)}): {ornek}")
    return eslesen[0]


def kapasite_denetle(t, sid, haric=None):
    if sutun_adi(t, sid) is None:
        raise Hata("Sütun bulunamadı (başkası silmiş olabilir)")
    if sid == AJAN_SUTUN:
        kap = AJAN_HAVUZ_KAP
    elif sid == "askida":
        kap = ASKIDA_KAP
    elif sid in ("bitti", "vazgectik"):
        kap = None
    else:
        kap = t.get("kap", SUTUN_KAP)
    if kap is None:
        return
    n = sum(1 for k in t["kartlar"] if k["sutun"] == sid and k["id"] != haric)
    if n >= kap:
        raise Hata(f"“{sutun_adi(t, sid)}” dolu ({kap}/{kap}). Önce bir şey sil ya da taşı.")


def yerlestir(t, kart, sid, sira):
    liste = t["kartlar"]
    if kart in liste:
        liste.remove(kart)
    kart["sutun"] = sid
    hedef = [k for k in liste if k["sutun"] == sid]
    if sira is None or not isinstance(sira, int) or sira >= len(hedef):
        liste.append(kart)
    else:
        liste.insert(liste.index(hedef[max(0, sira)]), kart)


def arsive_ekle(kayit):
    D["arsiv"].append(kayit)
    if len(D["arsiv"]) > ARSIV_MAX:
        del D["arsiv"][:-ARSIV_MAX]


def kapali_kirp(ad, t):
    for sid in ("bitti", "vazgectik"):
        ks = [k for k in t["kartlar"] if k["sutun"] == sid]
        fazla = len(ks) - KAPALI_GORUNUR
        if fazla > 0:
            for k in sorted(ks, key=lambda k: k.get("kapanis", 0))[:fazla]:
                t["kartlar"].remove(k)
                olay(k, "arsivlendi")
                arsive_ekle({"tahta": ad, "kart": k, "neden": "eski", "zaman": simdi()})


def cope(oge):
    D["cop"].append(oge)
    dusen = D["cop"][:-COP_MAX]
    del D["cop"][:-COP_MAX]
    for g in dusen:   # geri alınamayacak kadar eskiyen dosya diskten de kalkar (bağlantının diski yok)
        if g["tur"] == "dosya":
            diskten_sil(g["dosya"])


def cizim_denetle(c):
    if not isinstance(c, dict):
        raise Hata("Çizim bozuk")
    tip = c.get("tip")
    renk = c.get("renk") if c.get("renk") in CIZIM_RENK else "siyah"
    n = c.get("n")
    if tip not in ("kalem", "ok", "yazi") or not isinstance(n, list) or not n or len(n) > NOKTA_MAX:
        raise Hata("Çizim bozuk")
    noktalar = []
    for p in n:
        if not (isinstance(p, list) and len(p) == 2):
            raise Hata("Çizim bozuk")
        x, y = (int(round(float(v))) for v in p)
        noktalar.append([max(-50, min(1330, x)), max(-50, min(770, y))])
    yeni = {"id": yeni_id(), "tip": tip, "renk": renk, "n": noktalar}
    if tip == "kalem" and len(noktalar) < 2:
        raise Hata("Çizim bozuk")
    if tip == "ok":
        if len(noktalar) != 2:
            raise Hata("Ok iki noktalı olmalı")
    if tip == "yazi":
        yeni["n"] = noktalar[:1]
        yeni["metin"] = temiz(c.get("metin"), YAZI_HARF, "Yazı")
    return yeni


# ---------- işlemler ----------

def kisa(s, n=40):
    s = str(s or "")
    return s if len(s) <= n else s[:n - 1] + "…"


def islem(o):
    """Tahtayı değiştirir. Kullanıcıya gösterilecek bir mesaj (str) ya da yanıta eklenecek alanlar (dict) döndürür."""
    tip = o.get("tip")
    ad = o.get("tahta")
    if tuval_islem(o):   # karalama tuvali: KARALAMA bölümü
        return

    if tip == "kart_ekle":
        t = kartli(ad)
        sid = o.get("sutun")
        if sid in ("bitti", "vazgectik"):
            raise Hata("Buraya yeni kart yazılmaz, sürükle")
        kapasite_denetle(t, sid)
        renk = o.get("renk") if o.get("renk") in KART_RENK else "sari"
        metin, b = kart_metni(o)
        k = {"id": yeni_id(), "metin": temiz(metin, KART_HARF), "renk": renk,
             "cizili": False, "sutun": sid, "zaman": simdi()}
        if ad == "gorev" and sid not in ALT and sid != AJAN_SUTUN:
            k["sahip"] = sutun_adi(t, sid)
        tarih_uygula(k, b)
        olay(k, "eklendi", yer=sid)
        tg_haber("yeni", ad, k)
        yerlestir(t, k, sid, None)
        olay_yaz("kart_ekle", ad, f"Kart eklendi ({sutun_adi(t, sid)}): {k['metin']}" + (f" [{k['tarih']}]" if k.get("tarih") else ""),
                 id=k["id"], sutun=sutun_adi(t, sid))
        return {"id": k["id"]}

    elif tip == "ajan_kart_ekle":
        ad = o.get("tahta") or "gorev"
        t = kartli(ad)
        kim = temiz(o.get("kim"), 30, "Ajan adı")
        hedef_verildi = bool(str(o.get("sutun") or "").strip())
        sid = sutun_coz(ad, t, o.get("sutun"), varsayilan_ajan=True)
        if ad == "gorev" and sid in ALT:
            raise Hata("Ajan görevleri ekibin Askıda/Bitti/Vazgeçtik kutularına eklenmez")
        if sid in ("bitti", "vazgectik"):
            raise Hata("Buraya yeni kart yazılmaz, önce ekleyip sonra taşı")
        kapasite_denetle(t, sid)
        renk = o.get("renk") if o.get("renk") in KART_RENK else "mavi"
        metin, b = kart_metni(o)
        k = {"id": yeni_id(), "metin": temiz(metin, KART_HARF), "renk": renk,
             "cizili": False, "sutun": sid, "zaman": simdi(), "kaynak": kim}
        if ad == "gorev" and sid not in ALT and sid != AJAN_SUTUN:
            k["sahip"] = sutun_adi(t, sid)
        tarih_uygula(k, b)
        olay(k, "eklendi", yer=sid, ajan=kim)
        tg_haber("yeni", ad, k)
        yerlestir(t, k, sid, o.get("sira"))
        serit_kayit = None
        if (not hedef_verildi and o.get("serit") is not False) or o.get("serit") is True:
            ham_serit = " ".join(str(o.get("serit_metin") or o.get("metin") or k["metin"]).split())
            serit_kayit = serit_ekle({"kim": kim, "metin": ham_serit[:SERIT_HARF], "seviye": o.get("seviye")})
        olay_yaz("ajan_kart_ekle", ad,
                 f"Kart eklendi ({sutun_adi(t, sid)}): {k['metin']}" + (f" [{k['tarih']}]" if k.get("tarih") else ""),
                 kim=kim, id=k["id"], sutun=sutun_adi(t, sid))
        sonuc = {"id": k["id"], "tahta": ad, "sutun": sid, "sutun_ad": sutun_adi(t, sid)}
        if serit_kayit:
            sonuc["serit_id"] = serit_kayit["id"]
        return sonuc

    elif tip == "ajan_kart_tasi":
        ad = o.get("tahta") or "gorev"
        t = kartli(ad)
        kim = temiz(o.get("kim"), 30, "Ajan adı")
        k = kart_ara(t, o.get("id"), o.get("ara"))
        hedef_verildi = bool(str(o.get("sutun") or "").strip())
        sid = sutun_coz(ad, t, o.get("sutun"), varsayilan_ajan=True)
        eski = k["sutun"]
        eski_ad = sutun_adi(t, eski)
        if ad == "gorev" and eski == AJAN_SUTUN and sid in ALT:
            if sid == "bitti":
                k["cizili"] = True
                olay(k, "ustu_cizildi", ajan=kim)
                olay_yaz("ajan_kart_tasi", ad, f"Ajan görevi tamamlandı (üstü çizildi): {k['metin']}",
                         kim=kim, id=k["id"], sutun="Ajanlar")
                serit_kayit = None
                if o.get("serit") is True:
                    not_yazi = f"Tamamlandı (Ajanlar): {k['metin']}"
                    serit_kayit = serit_ekle({"kim": kim, "metin": not_yazi[:SERIT_HARF], "seviye": o.get("seviye")})
                sonuc = {"id": k["id"], "tahta": ad, "onceki": "Ajanlar", "sutun": AJAN_SUTUN, "sutun_ad": "Ajanlar", "cizili": True}
                if serit_kayit:
                    sonuc["serit_id"] = serit_kayit["id"]
                return sonuc
            raise Hata("Ajan görevleri ekibin Askıda/Bitti/Vazgeçtik kutularına taşınmaz; Ajanlar havuzunda kalır")
        if sid != eski:
            kapasite_denetle(t, sid, haric=k["id"])
        yerlestir(t, k, sid, o.get("sira"))
        if ad == "gorev":
            if sid not in ALT and sid != AJAN_SUTUN:
                k["sahip"] = sutun_adi(t, sid)
            elif eski not in ALT and eski != AJAN_SUTUN and sid in ALT:
                k["sahip"] = sutun_adi(t, eski)
        if sid != eski:
            olay(k, "tasindi", yer=sid, once=eski, ajan=kim)
            olay_yaz("ajan_kart_tasi", ad, f"Kart taşındı ({eski_ad} → {sutun_adi(t, sid)}): {k['metin']}",
                     kim=kim, id=k["id"], onceki=eski_ad, sutun=sutun_adi(t, sid))
        if sid in ("bitti", "vazgectik") and eski != sid:
            k["kapanis"] = simdi()
            kapali_kirp(ad, t)
        elif sid not in ("bitti", "vazgectik"):
            k.pop("kapanis", None)
        serit_kayit = None
        if (not hedef_verildi and o.get("serit") is not False) or o.get("serit") is True:
            not_yazi = f"Taşındı → {sutun_adi(t, sid)}: {k['metin']}"
            serit_kayit = serit_ekle({"kim": kim, "metin": not_yazi[:SERIT_HARF], "seviye": o.get("seviye")})
        sonuc = {"id": k["id"], "tahta": ad, "onceki": eski_ad, "sutun": sid, "sutun_ad": sutun_adi(t, sid)}
        if serit_kayit:
            sonuc["serit_id"] = serit_kayit["id"]
        return sonuc

    elif tip == "kart_tasi":
        t = kartli(ad)
        k = kart_bul(t, o.get("id"))
        sid = o.get("sutun")
        eski = k["sutun"]
        if ad == "gorev" and eski == AJAN_SUTUN and sid in ALT:
            raise Hata("Ajan görevleri ekibin Askıda/Bitti/Vazgeçtik kutularına taşınmaz")
        if sid != eski:
            kapasite_denetle(t, sid, haric=k["id"])
        yerlestir(t, k, sid, o.get("sira"))
        if ad == "gorev":
            if sid not in ALT and sid != AJAN_SUTUN:
                k["sahip"] = sutun_adi(t, sid)
            elif eski not in ALT and eski != AJAN_SUTUN and sid in ALT:
                k["sahip"] = sutun_adi(t, eski)
        if sid != eski:
            olay(k, "tasindi", yer=sid, once=eski)
            olay_yaz("kart_tasi", ad, f"Kart taşındı ({sutun_adi(t, eski)} → {sutun_adi(t, sid)}): {k['metin']}",
                     id=k["id"], onceki=sutun_adi(t, eski), sutun=sutun_adi(t, sid))
        if sid in ("bitti", "vazgectik") and eski != sid:
            k["kapanis"] = simdi()
            kapali_kirp(ad, t)
        elif sid not in ("bitti", "vazgectik"):
            k.pop("kapanis", None)

    elif tip == "kart_duzenle":
        t = kartli(ad)
        k = kart_bul(t, o.get("id"))
        onceki_m = k["metin"]
        metin, b = kart_metni(o)
        eski_tarih = (k.get("tbas"), k.get("tson"))
        k["metin"] = temiz(metin, KART_HARF)
        tarih_uygula(k, b)
        olay(k, "duzenlendi")
        olay_yaz("kart_duzenle", ad,
                 f"Kart düzenlendi ({sutun_adi(t, k['sutun'])}): “{kisa(onceki_m, 35)}” → “{kisa(k['metin'], 35)}”"
                 + (f" [{k['tarih']}]" if k.get("tarih") else ""),
                 id=k["id"])
        if (k.get("tbas"), k.get("tson")) != eski_tarih:
            tg_haber("degisti" if eski_tarih[1] else "yeni", ad, k)

    elif tip == "kart_renk":
        t = kartli(ad)
        k = kart_bul(t, o.get("id"))
        k["renk"] = o.get("renk") if o.get("renk") in KART_RENK else "sari"

    elif tip == "kart_ciz":
        t = kartli(ad)
        k = kart_bul(t, o.get("id"))
        k["cizili"] = not k.get("cizili")
        olay(k, "ustu_cizildi" if k["cizili"] else "cizik_kalkti")
        olay_yaz("kart_ciz", ad,
                 f"Kart {'tamamlandı (üstü çizildi)' if k['cizili'] else 'geri açıldı'}: {k['metin']}",
                 id=k["id"])

    elif tip == "kart_sil":
        t = kartli(ad)
        k = kart_bul(t, o.get("id"))
        t["kartlar"].remove(k)
        olay(k, "silindi", yer=k["sutun"])
        olay_yaz("kart_sil", ad, f"Kart silindi ({sutun_adi(t, k['sutun'])}): {k['metin']}", id=k["id"])
        cope({"tur": "kart", "tahta": ad, "kart": k})
        arsive_ekle({"tahta": ad, "kart": k, "neden": "silindi", "zaman": simdi()})

    elif tip == "sutun_ekle":
        t = sutunlu(ad)
        if len(t["sutunlar"]) >= SUTUN_MAX:
            raise Hata(f"En çok {SUTUN_MAX} sütun sığar")
        y_ad = temiz(o.get("ad"), SUTUN_HARF, "Sütun adı")
        if ad in ("gorev", "dosya") and katla(y_ad) in ("ajanlar", "ajan"):
            raise Hata("Ajanlar ayrı düğmede tutulur, sütun olarak eklenmez")
        t["sutunlar"].append({"id": yeni_id(), "ad": y_ad})
        sutun_sirala(ad, t)
        olay_yaz("sutun_ekle", ad, f"Sütun eklendi: {y_ad}")

    elif tip == "sutun_adi":
        t = sutunlu(ad)
        yeni_ad = temiz(o.get("ad"), SUTUN_HARF, "Sütun adı")
        if ad in ("gorev", "dosya") and katla(yeni_ad) in ("ajanlar", "ajan"):
            raise Hata("Ajanlar ayrı düğmede tutulur, sütun olarak eklenmez")
        for s in t["sutunlar"]:
            if s["id"] == o.get("id"):
                eski_ad = s["ad"]
                s["ad"] = yeni_ad
                if ad == "gorev":
                    for k in t["kartlar"]:
                        if k["sutun"] == s["id"]:
                            k["sahip"] = s["ad"]
                olay_yaz("sutun_adi", ad, f"Sütun adı değişti: {eski_ad} → {s['ad']}")
                break
        else:
            raise Hata("Sütun bulunamadı")
        sutun_sirala(ad, t)

    elif tip == "sutun_sil":
        t = sutunlu(ad)
        sid = o.get("id")
        s_ad = sutun_adi(t, sid)
        if s_ad is None or sid in ALT or sid == AJAN_SUTUN:
            raise Hata("Sütun bulunamadı (başkası silmiş olabilir)")
        kart_say = sum(1 for k in t["kartlar"] if k["sutun"] == sid)
        dosya_say = sum(1 for d in t.get("dosyalar", []) if d["sutun"] == sid)
        if kart_say:
            raise Hata(f"“{s_ad}” sütununda {kart_say} kart var. Önce kartları başka yere taşı ya da sil.")
        if dosya_say:
            raise Hata(f"“{s_ad}” sütununda {dosya_say} dosya var. Önce dosyaları başka sütuna ya da Arşiv'e taşı.")
        if len(t["sutunlar"]) <= 1:
            raise Hata("Son sütun silinemez")
        t["sutunlar"] = [s for s in t["sutunlar"] if s["id"] != sid]
        olay_yaz("sutun_sil", ad, f"Sütun silindi: {s_ad}")

    elif tip == "cizim_ekle":
        t = tahta(ad)
        if len(t["cizimler"]) >= CIZIM_MAX:
            raise Hata("Tahta çizimle doldu, biraz sil")
        t["cizimler"].append(cizim_denetle(o.get("cizim")))

    elif tip == "cizim_guncelle":
        # oku taşı / yönünü çevir / uzat-kısalt
        t = tahta(ad)
        c = next((c for c in t["cizimler"] if c["id"] == o.get("id")), None)
        if not c:
            raise Hata("Çizim bulunamadı (başkası silmiş olabilir)")
        yeni = cizim_denetle({"tip": c["tip"], "renk": c["renk"], "n": o.get("n"), "metin": c.get("metin")})
        if c["tip"] in ("ok", "yazi"):
            c["n"] = yeni["n"]
        else:
            raise Hata("Yalnız ok ve yazı taşınır")

    elif tip == "cizim_sil":
        t = tahta(ad)
        for c in t["cizimler"]:
            if c["id"] == o.get("id"):
                t["cizimler"].remove(c)
                cope({"tur": "cizim", "tahta": ad, "cizimler": [c]})
                break
        else:
            raise Hata("Çizim zaten silinmiş")

    elif tip == "cizim_temizle":
        t = tahta(ad)
        if not t["cizimler"]:
            raise Hata("Silinecek çizim yok")
        cope({"tur": "cizim", "tahta": ad, "cizimler": t["cizimler"]})
        t["cizimler"] = []

    elif tip == "geri_al":
        if not D["cop"]:
            raise Hata("Geri alınacak bir şey yok")
        g = D["cop"].pop()
        t = D["tahtalar"].get(g["tahta"])
        if not t:
            raise Hata("Tahta artık yok")
        nerede = t["ad"]
        if g["tur"] == "dosya_yer":   # × ile çöpe atılan dosya eski sütununa döner
            d = next((x for x in t["dosyalar"] if x["id"] == g["id"]), None)
            if not d or d["sutun"] != "cop":
                raise Hata("Dosya artık çöpte değil, geri alınacak bir şey kalmadı")
            gs = g["sutun"]
            d["sutun"] = gs if (gs == AJAN_SUTUN or any(s["id"] == gs for s in t["sutunlar"])) else dosya_sutunu(t, None, d.get("kim"))
            d.pop("kutu_zaman", None)
            d.setdefault("gecmis", []).append({"ne": "copten_dondu", "yer": d["sutun"], "zaman": simdi()})
            return f"Geri geldi: {kisa(d['aciklama'] or d['ad'])} ({nerede} / {sutun_adi(t, d['sutun'])})"
        if g["tur"] == "kart":
            k = g["kart"]
            if sutun_adi(t, k["sutun"]) is None:
                k["sutun"] = t["sutunlar"][0]["id"] if t["sutunlar"] else "askida"
            t["kartlar"].append(k)
            olay(k, "geri_getirildi", yer=k["sutun"])
            D["arsiv"] = [a for a in D["arsiv"] if not (a["neden"] == "silindi" and a.get("kart", {}).get("id") == k["id"])]
            return f"Geri geldi: “{kisa(k['metin'])}” ({nerede} / {sutun_adi(t, k['sutun'])})"
        elif g["tur"] == "dosya":
            d = g["dosya"]
            if not baglanti_mi(d) and not os.path.exists(dosya_yolu(d["id"])):
                raise Hata("Dosya diskten silinmiş, geri gelemez")
            if d["sutun"] not in DOSYA_KUTU and d["sutun"] != AJAN_SUTUN and not any(s["id"] == d["sutun"] for s in t["sutunlar"]):
                d["sutun"] = dosya_sutunu(t, None, d["kim"])
            t["dosyalar"].append(d)
            t["dosyalar"].sort(key=lambda x: -x["zaman"])
            D["arsiv"] = [a for a in D["arsiv"] if not (a["neden"] == "silindi" and a.get("dosya", {}).get("id") == d["id"])]
            yer = DOSYA_KUTU.get(d["sutun"]) or sutun_adi(t, d["sutun"])
            return f"Geri geldi: {kisa(d['aciklama'] or d['ad'])} ({nerede} / {yer})"
        else:
            t["cizimler"].extend(g["cizimler"])
            return f"Geri geldi: {len(g['cizimler'])} çizim ({nerede})"

    elif tip == "dosya_aciklama":
        d = dosya_bul(o.get("id"))
        a = " ".join(str(o.get("aciklama") or "").split())
        if len(a) > ACIKLAMA_HARF:
            raise Hata(f"Açıklama en çok {ACIKLAMA_HARF} harf olabilir")
        d["aciklama"] = a
        olay_yaz("dosya_aciklama", "dosya", f"Dosya açıklaması güncellendi ({d['ad']}): {a}", id=d["id"])

    elif tip == "dosya_tasi":
        t = D["tahtalar"]["dosya"]
        d = dosya_bul(o.get("id"))
        hedef = o.get("sutun")
        if hedef == "geri":
            onc = d.get("onceki")
            hedef = onc if (onc == AJAN_SUTUN or any(s["id"] == onc for s in t["sutunlar"])) \
                else dosya_sutunu(t, None, d.get("kim"))
        if hedef not in DOSYA_KUTU and hedef != AJAN_SUTUN and not any(s["id"] == hedef for s in t["sutunlar"]):
            raise Hata("Sütun bulunamadı")
        if hedef != d["sutun"]:
            onceki_ad = DOSYA_KUTU.get(d["sutun"]) or sutun_adi(t, d["sutun"])
            if hedef == "cop" and d["sutun"] != "cop":   # çöpe atmak Geri al ile geri alınabilsin
                cope({"tur": "dosya_yer", "tahta": "dosya", "id": d["id"], "sutun": d["sutun"]})
            if d["sutun"] not in DOSYA_KUTU:
                d["onceki"] = d["sutun"]
            d["sutun"] = hedef
            yeni_ad = DOSYA_KUTU.get(hedef) or sutun_adi(t, hedef)
            ne = {"arsiv": "arsive_kondu", "cop": "cope_atildi"}.get(hedef, "tasindi")
            if hedef in DOSYA_KUTU:
                d["kutu_zaman"] = simdi()
            else:
                d.pop("kutu_zaman", None)
            d.setdefault("gecmis", []).append({"ne": ne, "yer": hedef, "zaman": simdi()})
            olay_yaz("dosya_tasi", "dosya", f"Dosya taşındı ({onceki_ad} → {yeni_ad}): {d['aciklama'] or d['ad']}", id=d["id"])

    elif tip == "baglanti_ekle":   # {url, kim, aciklama, sutun}: Drive klasörü vb. dosya gibi sütuna
        d = _baglanti_ekle(o.get("url"), o.get("kim"), o.get("aciklama"), o.get("sutun"))
        return {"id": d["id"], "ad": d["ad"]}

    elif tip == "dosya_sil":
        t = D["tahtalar"]["dosya"]
        d = dosya_bul(o.get("id"))
        t["dosyalar"].remove(d)
        olay_yaz("dosya_sil", "dosya", f"Dosya kalıcı silindi: {d['aciklama'] or d['ad']}", id=d["id"])
        cope({"tur": "dosya", "tahta": "dosya", "dosya": d})
        arsive_ekle({"tahta": "dosya", "dosya": d, "neden": "silindi", "zaman": simdi()})

    elif tip == "serit_sil":
        D["serit"] = [s for s in D["serit"] if s["id"] != o.get("id")]

    elif tip == "serit_tasi":
        t = kartli(ad)
        s = next((s for s in D["serit"] if s["id"] == o.get("id")), None)
        if not s:
            raise Hata("Ajan notu bulunamadı")
        sid = o.get("sutun")
        if sid in ("bitti", "vazgectik"):
            raise Hata("Ajan notunu önce bir sütuna ya da Askıda'ya al")
        kapasite_denetle(t, sid)
        metin = s["metin"] if len(s["metin"]) <= KART_HARF else s["metin"][:KART_HARF - 1] + "…"
        k = {"id": yeni_id(), "metin": metin, "renk": "mavi", "cizili": False,
             "sutun": sid, "zaman": simdi(), "kaynak": s["kim"]}
        if ad == "gorev" and sid not in ALT and sid != AJAN_SUTUN:
            k["sahip"] = sutun_adi(t, sid)
        olay(k, "eklendi", yer=sid, ajan=s["kim"], ajan_zaman=s["zaman"])
        yerlestir(t, k, sid, o.get("sira"))
        D["serit"].remove(s)
        olay_yaz("serit_tasi", ad, f"Ajan notu tahtaya alındı ({sutun_adi(t, sid)}): {k['metin']}", kim=s["kim"], id=k["id"])

    elif tip == "oda_yaz":
        m = oda_mesaj_ekle(o)
        ayar = D.get("oda_ayar") or {}
        sinir = int(ayar.get("ajan_tur_sinir") or ODA_AJAN_TUR_MAX)
        sonuc = {"id": m["id"], "ajan_zincir": ayar.get("ajan_zincir", 0), "kalan_tur": max(0, sinir - ayar.get("ajan_zincir", 0))}
        if m.get("kaynak"):
            sonuc["kaynak"] = m["kaynak"]
        uzun_ek = next((e for e in (m.get("ekler") or []) if e.get("ad") == ODA_UZUN_EK_AD), None)
        if uzun_ek and m["metin"].endswith(f"(Mesajın tamamı ekte: {ODA_UZUN_EK_AD})"):
            sonuc["uzun_ek"] = uzun_ek["id"]
        return sonuc

    elif tip == "oda_sil":
        mid = o.get("id")
        once = len(ODA)
        for m in ODA:
            if m["id"] == mid:
                for e in m.get("ekler") or []:
                    oda_ek_diskten_sil(e["id"])
        ODA[:] = [m for m in ODA if m["id"] != mid]
        if len(ODA) == once:
            raise Hata("Mesaj bulunamadı")
        oda_dosya_yenile()
        olay_yaz("oda_sil", "oda", f"Oda mesajı silindi ({mid})", id=mid)

    elif tip == "oda_duraklat":
        ayar = D.setdefault("oda_ayar", {"duraklatildi": False, "ajan_zincir": 0, "ajan_tur_sinir": ODA_AJAN_TUR_MAX})
        yeni = (not ayar.get("duraklatildi")) if o.get("duraklatildi") is None else bool(o.get("duraklatildi"))
        ayar["duraklatildi"] = yeni
        if not yeni:
            ayar["ajan_zincir"] = 0
        olay_yaz("oda_duraklat", "oda", "Oda ajanları duraklatıldı" if yeni else "Oda ajanları devam ettirildi")
        return {"duraklatildi": yeni, "ajan_zincir": ayar["ajan_zincir"]}

    elif tip == "oda_tur_sinir":
        ayar = D.setdefault("oda_ayar", {"duraklatildi": False, "ajan_zincir": 0, "ajan_tur_sinir": ODA_AJAN_TUR_MAX})
        try:
            sinir = int(o.get("sinir"))
        except (TypeError, ValueError):
            raise Hata("Tur sınırı sayı olmalı")
        if sinir < 2 or sinir > 20:
            raise Hata("Tur sınırı 2 ile 20 arasında olmalı")
        ayar["ajan_tur_sinir"] = sinir
        olay_yaz("oda_tur_sinir", "oda", f"Oda ajan tur sınırı güncellendi: {sinir}")
        return {"ajan_tur_sinir": sinir, "ajan_zincir": ayar.get("ajan_zincir", 0)}

    elif tip == "oda_karta_cevir":
        mid = o.get("id")
        m = next((x for x in ODA if x["id"] == mid), None)
        if not m:
            raise Hata("Oda mesajı bulunamadı")
        hedef_tahta = o.get("tahta") or "gorev"
        t = kartli(hedef_tahta)
        sid = sutun_coz(hedef_tahta, t, o.get("sutun"), varsayilan_ajan=True)
        if hedef_tahta == "gorev" and sid in ALT:
            raise Hata("Ajan görevleri ekibin Askıda/Bitti/Vazgeçtik kutularına eklenmez")
        if sid in ("bitti", "vazgectik"):
            raise Hata("Buraya yeni kart yazılmaz")
        kapasite_denetle(t, sid)
        ham = " ".join(m["metin"].split()) or ("📎 " + ", ".join(e["ad"] for e in m.get("ekler") or []))
        if len(ham) > KART_HARF:
            ham = ham[:KART_HARF - 1] + "…"
        metin, b = kart_metni({"metin": ham})
        k = {"id": yeni_id(), "metin": temiz(metin, KART_HARF), "renk": "mavi",
             "cizili": False, "sutun": sid, "zaman": simdi(), "kaynak": m["kim"]}
        if hedef_tahta == "gorev" and sid not in ALT and sid != AJAN_SUTUN:
            k["sahip"] = sutun_adi(t, sid)
        tarih_uygula(k, b)
        olay(k, "eklendi", yer=sid, ajan=m["kim"])
        tg_haber("yeni", hedef_tahta, k)
        yerlestir(t, k, sid, None)
        olay_yaz("oda_karta_cevir", hedef_tahta, f"Oda mesajı karta çevrildi ({sutun_adi(t, sid)}): {k['metin']}", kim=m["kim"], id=k["id"])
        return {"id": k["id"], "sutun_ad": sutun_adi(t, sid), "mesaj": f"Karta çevrildi → {sutun_adi(t, sid)}"}

    elif tip == "ip_tanit":
        hedef_ip = ip_norm(o.get("ip") or o.get("_ip"))
        if not hedef_ip:
            raise Hata("IP adresi gerekli")
        try:
            ipaddress.ip_address(hedef_ip)
        except ValueError:
            raise Hata("Geçersiz IP adresi")
        ad = " ".join("".join(c for c in str(o.get("ad") or "") if ord(c) >= 32).split())[:30]
        ip_map = D.setdefault("ip_ad", {})
        if ad:
            ip_map[hedef_ip] = ad
            ip_goruldu(hedef_ip)
            olay_yaz("ip_tanit", "oda", f"IP tanındı: {hedef_ip} → {ad}", kim=ad)
            return {"ip": hedef_ip, "ad": ad, "tanindi": True, "mesaj": f"{hedef_ip} → {ad} kaydedildi"}
        if hedef_ip in IP_AD_HARITA:
            ip_map[hedef_ip] = ""
        else:
            ip_map.pop(hedef_ip, None)
        olay_yaz("ip_tanit", "oda", f"IP eşleştirmesi kaldırıldı: {hedef_ip}")
        return {"ip": hedef_ip, "ad": "Ekip", "tanindi": False, "mesaj": f"{hedef_ip} eşleştirmesi kaldırıldı"}

    elif tip == "oda_kim_ata":
        mid = o.get("id")
        yeni_kim = temiz(o.get("kim"), 30, "Kişi adı")
        m = next((x for x in ODA if x["id"] == mid), None)
        if not m:
            raise Hata("Oda mesajı bulunamadı")
        eski_kim = m.get("kim") or "Ekip"
        m["kim"] = yeni_kim
        oda_dosya_yenile()
        olay_yaz("oda_kim_ata", "oda", f"Oda göndereni güncellendi: {eski_kim} → {yeni_kim}", kim=yeni_kim, id=mid)
        return {"id": mid, "kim": yeni_kim, "mesaj": f"Gönderen → {yeni_kim}"}

    else:
        raise Hata("Bilinmeyen işlem")


def serit_ekle(o):
    kim = temiz(o.get("kim"), 30, "Ajan adı")
    metin = temiz(o.get("metin"), SERIT_HARF, "Not")
    seviye = "uyari" if o.get("seviye") == "uyari" else "bilgi"
    s = {"id": yeni_id(), "kim": kim, "metin": metin, "seviye": seviye, "zaman": simdi()}
    D["serit"].insert(0, s)
    del D["serit"][SERIT_MAX:]
    olay_yaz("serit_ekle", "serit", f"Şerit notu ({seviye}): {metin}", kim=kim, id=s["id"])
    return s


def serit_bayat_temizle():
    sinir = simdi() - SERIT_OMUR
    once = len(D["serit"])
    D["serit"] = [s for s in D["serit"] if s["zaman"] >= sinir]
    return len(D["serit"]) != once


# ---------- yayın ve kayıt ----------

def genel():
    return {
        "surum": D["surum"],
        "tahtalar": D["tahtalar"],
        "serit": D["serit"],
        "oda": ODA[-ODA_EKRAN:],
        "oda_toplam": len(ODA),
        "oda_ayar": D.get("oda_ayar") or {"duraklatildi": False, "ajan_zincir": 0, "ajan_tur_sinir": ODA_AJAN_TUR_MAX},
        "oda_durum": oda_durum_genel(),
        "kota": kota_genel(),
        "cop_sayisi": len(D["cop"]),
        "sinir": {"sutun": SUTUN_KAP, "askida": ASKIDA_KAP, "kart_harf": KART_HARF,
                  "sutun_max": SUTUN_MAX, "yazi_harf": YAZI_HARF, "tarih_harf": TARIH_HARF,
                  "aciklama_harf": ACIKLAMA_HARF, "dosya_max": DOSYA_MAX, "oda_harf": ODA_HARF,
                  "oda_ek_max": ODA_EK_MAX, "oda_ek_gun": ODA_EK_GUN, "oda_uzun": ODA_UZUN_MAX},
    }


def degisti():
    D["surum"] += 1
    kirli.set()
    veri = json.dumps(genel(), ensure_ascii=False, separators=(",", ":"))
    for q in list(dinleyiciler):
        try:
            q.get_nowait()
        except queue.Empty:
            pass
        try:
            q.put_nowait(veri)
        except queue.Full:
            pass


def kaydedici():
    while True:
        kirli.wait()
        time.sleep(1)
        try:
            kaydet()
        except Exception as h:
            print(f"[kayit] hata (yeniden denenecek): {h}", file=sys.stderr, flush=True)
            kirli.set()
            time.sleep(5)


kayit_kilit = threading.Lock()


def kaydet():
    with kayit_kilit:
        with kilit:
            kirli.clear()
            veri = json.dumps(D, ensure_ascii=False)
        gecici = DOSYA + ".gecici"
        with open(gecici, "w", encoding="utf-8") as f:
            f.write(veri)
        os.replace(gecici, DOSYA)
        os.makedirs(GUNLUK, exist_ok=True)
        gun = os.path.join(GUNLUK, datetime.datetime.now(TZ).strftime("pano-%Y%m%d.json"))
        if not os.path.exists(gun):
            shutil.copyfile(DOSYA, gun)
            eskiler = sorted(f for f in os.listdir(GUNLUK) if f.startswith("pano-"))
            for f in eskiler[:-GUNLUK_TUT]:
                os.remove(os.path.join(GUNLUK, f))


def bekci():
    sayac = 0
    while True:
        time.sleep(30)
        sayac += 1
        with kilit:
            oda_durum_yayinla()
            if sayac % 10 == 0:
                a = serit_bayat_temizle()
                b = cop_kutusu_temizle()
                oda_ek_temizle()
                if a or b:
                    degisti()


def cop_kutusu_temizle():
    """Çöp kutusunda COP_GUN günü dolan dosya diskten silinir; kaydı gizli arşivde kalır."""
    t = D["tahtalar"].get("dosya")
    if not t:
        return False
    sinir = simdi() - COP_GUN * 86400
    eski = [d for d in t["dosyalar"] if d["sutun"] == "cop" and d.get("kutu_zaman", d["zaman"]) < sinir]
    for d in eski:
        t["dosyalar"].remove(d)
        diskten_sil(d)
        arsive_ekle({"tahta": "dosya", "dosya": d, "neden": "copte_suresi_doldu", "zaman": simdi()})
    return bool(eski)


# ---------- ajanlar için düz metin ----------

def saat(z):
    return datetime.datetime.fromtimestamp(z, TZ).strftime("%d.%m %H:%M")


def boyut_yazi(n):
    return f"{n / 1024 / 1024:.1f} MB" if n >= 1024 * 1024 else f"{max(1, round(n / 1024))} KB"


def tarih_ek(k):
    if not k.get("tarih"):
        return ""
    if k.get("tbas") and k.get("tbas") != k.get("tson"):
        return f" (tarih: {k['tarih']} = {k['tbas']}..{k['tson']})"
    if k.get("tson"):
        return f" (tarih: {k['tarih']} = {k['tson']})"
    return f" (tarih: {k['tarih']})"


def dosya_satiri(d):
    if baglanti_mi(d):
        return (f"- {d['aciklama'] or '(açıklama yok)'} | {d['ad']} | {d['kim']}, "
                f"{saat(d['zaman'])}, bağlantı | {d['url']}")
    return (f"- {d['aciklama'] or '(açıklama yok)'} | {d['ad']} | {d['kim']}, "
            f"{saat(d['zaman'])}, {boyut_yazi(d['boyut'])} | /api/dosya/{d['id']}")


def metin_ozet(idler=False):
    satir = [f"# Khipu ({datetime.datetime.now(TZ).strftime('%d.%m.%Y %H:%M')})",
             "Kartlardaki (tarih: ...) deadline ya da tarih aralığıdır. [x] = üstü çizili (yapıldı sayılır).",
             "Dosya indirmek: GET /api/dosya/<id>. Bağlantılar (Drive klasörü vb.) adresiyle yazılır, içerikleri Khipu'da değil."]
    for t_ad, t in D["tahtalar"].items():
        satir.append(f"\n## {t['ad']}")
        if t.get("tuval"):   # karalama tuvali: KARALAMA bölümü
            satir += tuval_metin(t)
            continue
        if t.get("odali"):
            ayar = D.get("oda_ayar") or {}
            if ayar.get("duraklatildi"):
                satir.append("(Oda duraklatıldı)")
            son = ODA[-5:]
            if not son:
                satir.append("(boş)")
            else:
                for m in son:
                    hedef = f" → @{m['kime']}" if m.get("kime") else ""
                    satir.append(f"- [{m['saat']}] {m['kim']}{hedef}: {kisa(m['metin'], 160)}")
            continue
        if t.get("dosyali"):
            for s in t["sutunlar"]:
                ds = [d for d in t["dosyalar"] if d["sutun"] == s["id"]]
                if not ds:
                    continue
                satir.append(f"### {s['ad']} ({len(ds)})")
                for d in ds:
                    satir.append(dosya_satiri(d) + (f" [id:{d['id']}]" if idler else ""))
            aj_d = [d for d in t["dosyalar"] if d["sutun"] == AJAN_SUTUN]
            if aj_d:
                satir.append(f"### Ajanlar ({len(aj_d)})")
                for d in aj_d:
                    satir.append(dosya_satiri(d) + (f" [id:{d['id']}]" if idler else ""))
            ar = [d for d in t["dosyalar"] if d["sutun"] == "arsiv"]
            if ar:
                satir.append(f"### Arşiv ({len(ar)})")
                for d in ar:
                    satir.append(dosya_satiri(d) + (f" [id:{d['id']}]" if idler else ""))
            if not any(d["sutun"] != "cop" for d in t["dosyalar"]):
                satir.append("(boş)")
            continue
        if t["kartli"]:
            gruplar = [(s["id"], s["ad"]) for s in t["sutunlar"]]
            if t_ad == "gorev":
                gruplar.append((AJAN_SUTUN, "Ajanlar"))
            gruplar += [(a, ALT_AD[a]) for a in ALT]
            for sid, ad in gruplar:
                ks = [k for k in t["kartlar"] if k["sutun"] == sid]
                if not ks and (sid in ALT or sid == AJAN_SUTUN):
                    continue
                satir.append(f"### {ad} ({len(ks)})")
                for k in ks:
                    kimden = f" (kimden: {k['sahip']})" if (sid in ALT and k.get("sahip")) else ""
                    ek = tarih_ek(k) + kimden + (f" (ajan: {k['kaynak']})" if k.get("kaynak") else "") + (f" [id:{k['id']}]" if idler else "")
                    satir.append(f"- {'[x] ' if k.get('cizili') else ''}{k['metin']}{ek}")
        yazilar = [c["metin"] for c in t["cizimler"] if c["tip"] == "yazi"]
        if t["cizimler"]:
            satir.append(f"Çizim: {len(t['cizimler'])} öğe" + (f"; üstündeki yazılar: {' | '.join(yazilar)}" if yazilar else ""))
    satir.append("\n## Ajan şeridi")
    for s in D["serit"]:
        satir.append(f"- [{saat(s['zaman'])}] {s['kim']}{' (uyarı)' if s['seviye'] == 'uyari' else ''}: {s['metin']}")
    if not D["serit"]:
        satir.append("(boş)")
    return "\n".join(satir) + "\n"


# ======================================================================
# ---------- KARALAMA: sonsuz tuval ----------
# Yapışkan not, şekil, yazı, bağ (ok), kalem çizgisi, çerçeve. İstemci: karalama.js.
# Bölüm kendi başına durur; dışarıdan kancalar: islem() başı (tuval_islem),
# metin_ozet() (tuval_metin), do_GET (/karalama.js), yüklemede tuval_gocur().
# Geri al kişi başınadır (tarayıcının "oturum" kimliği) ve ayrı yığında tutulur,
# böylece tuvaldeki sık taşımalar öbür sekmelerin geri al yığınını itmez.
# ======================================================================
TUVAL_TAHTA = ("karalama",)
NESNE_MAX = 1500
NESNE_TUR = ("not", "sekil", "yazi", "bag", "kalem", "cerceve", "gorsel")
KUTU_TUR = ("not", "sekil", "yazi", "cerceve", "gorsel")
TUVAL_GORSEL_DIZIN = os.path.join(VERI, "tuval_gorsel")
TUVAL_GORSEL_MAX = 15 * 1024 * 1024
TUVAL_GORSEL_TUR = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
NESNE_RENK = ("siyah", "kirmizi", "sari", "yesil", "mavi", "gri")
SEKIL_TUR = ("dikdortgen", "yuvarlak", "elips", "baklava")
SEKIL_AD = {"dikdortgen": "dikdörtgen", "yuvarlak": "yuvarlak köşe", "elips": "elips", "baklava": "baklava"}
RENK_AD = {"siyah": "siyah", "kirmizi": "kırmızı", "sari": "sarı", "yesil": "yeşil", "mavi": "mavi", "gri": "gri"}
NESNE_HARF = 600
BASLIK_HARF = 60
ETIKET_HARF = 80
TUVAL_SINIR = 20000       # konum sınırı (± dünya birimi)
KUTU_EN_COK = 8000        # en/boy sınırı
KALEM_NOKTA = 1500        # tek çizgide nokta
TOPLAM_NOKTA = 60000      # tuvaldeki tüm kalem noktaları
TOPLU_MAX = NESNE_MAX     # tek istekte en çok nesne (asıl sınır istek boyu: 1 MB)
GERI_MAX = 80             # tuval geri al yığını (tüm kişiler)
_NID = re.compile(r"[0-9a-z]{4,20}")


def _tuval(ad):
    t = D["tahtalar"].get(ad)
    return t if t and t.get("tuval") else None


def _sayi(v, alt, ust, ne="Konum"):
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise Hata(f"{ne} bozuk")
    if f != f or f in (float("inf"), float("-inf")):
        raise Hata(f"{ne} bozuk")
    return max(alt, min(ust, int(round(f))))


def _yazi(v, n, ne):
    s = str(v or "").replace("\r\n", "\n").replace("\r", "\n")
    s = "".join(c for c in s if c in "\n\t" or ord(c) >= 32)
    s = "\n".join(l.rstrip() for l in s.split("\n")).strip("\n")
    if len(s) > n:
        raise Hata(f"{ne} en çok {n} harf olabilir ({len(s)} yazıldı)")
    return s


def _uc(u, harita):
    """Bağ ucu: {"id": nesne} (nesneye bağlı) ya da {"x", "y"} (serbest nokta)."""
    if not isinstance(u, dict):
        raise Hata("Bağ ucu bozuk")
    if u.get("id") is not None:
        h = harita.get(u.get("id"))
        if not h or h["tur"] not in KUTU_TUR:
            raise Hata("Bağlanan nesne bulunamadı (başkası silmiş olabilir)")
        return {"id": h["id"]}
    return {"x": _sayi(u.get("x"), -TUVAL_SINIR, TUVAL_SINIR), "y": _sayi(u.get("y"), -TUVAL_SINIR, TUVAL_SINIR)}


def nesne_denetle(o, harita):
    """İstemciden gelen nesneyi doğrular, bilinen alanlarla yeniden kurar."""
    if not isinstance(o, dict):
        raise Hata("Nesne bozuk")
    tur = o.get("tur")
    if tur not in NESNE_TUR:
        raise Hata("Nesne türü bilinmiyor")
    nid = o.get("id")
    if not (isinstance(nid, str) and _NID.fullmatch(nid)):
        nid = yeni_id()
    varsayilan = {"not": "sari", "cerceve": "gri"}.get(tur, "siyah")
    n = {"id": nid, "tur": tur, "renk": o.get("renk") if o.get("renk") in NESNE_RENK else varsayilan}
    S = TUVAL_SINIR
    if tur == "bag":
        n["a"], n["b"] = _uc(o.get("a"), harita), _uc(o.get("b"), harita)
        if n["a"].get("id") and n["a"].get("id") == n["b"].get("id"):
            raise Hata("Bağın iki ucu aynı nesneye bağlanamaz")
        n["stil"] = "dirsek" if o.get("stil") == "dirsek" else "duz"
        n["uc"] = o.get("uc") is not False
        n["bas"] = o.get("bas") is True
        n["metin"] = _yazi(o.get("metin"), ETIKET_HARF, "Bağ yazısı")
        return n
    n["x"], n["y"] = _sayi(o.get("x"), -S, S), _sayi(o.get("y"), -S, S)
    if tur == "kalem":
        p = o.get("n")
        if not isinstance(p, list) or not 2 <= len(p) <= KALEM_NOKTA:
            raise Hata(f"Çizgi bozuk (en çok {KALEM_NOKTA} nokta)")
        noktalar = []
        for q in p:
            if not (isinstance(q, list) and len(q) == 2):
                raise Hata("Çizgi bozuk")
            noktalar.append([_sayi(q[0], -KUTU_EN_COK, KUTU_EN_COK), _sayi(q[1], -KUTU_EN_COK, KUTU_EN_COK)])
        n["n"] = noktalar
        return n
    n["w"] = _sayi(o.get("w", 160), 8, KUTU_EN_COK, "Boyut")
    n["h"] = _sayi(o.get("h", 160), 8, KUTU_EN_COK, "Boyut")
    if tur == "cerceve":
        n["metin"] = _yazi(o.get("metin"), BASLIK_HARF, "Çerçeve adı").replace("\n", " ")
    else:
        n["metin"] = _yazi(o.get("metin"), NESNE_HARF, "Yazı")
    if tur == "sekil":
        n["sekil"] = o.get("sekil") if o.get("sekil") in SEKIL_TUR else "dikdortgen"
    if tur == "yazi":
        n["boyut"] = _sayi(o.get("boyut", 24), 8, 240, "Yazı boyu")
        n["oto"] = o.get("oto") is not False   # en, yazıya göre kendiliğinden büyür
    if tur == "gorsel":
        gid = str(o.get("gorsel_id") or "").strip()
        if not re.fullmatch(r"[0-9a-f]{10}", gid):
            raise Hata("Görsel kimliği bozuk")
        n["gorsel_id"] = gid
        n["ad"] = _yazi(o.get("ad"), 120, "Görsel adı").replace("\n", " ")
    return n


def gorsel_incele(bayt):
    """Saf standart kitaplıkla PNG/JPEG/WEBP/GIF doğrulaması ve (uzantı, en, boy) çıkarımı."""
    if not bayt or len(bayt) < 12:
        raise Hata("Görsel dosyası boş veya bozuk")
    if len(bayt) > TUVAL_GORSEL_MAX:
        raise Hata(f"Görsel en çok {TUVAL_GORSEL_MAX // (1024 * 1024)} MB olabilir")
    if bayt[:8] == b"\x89PNG\r\n\x1a\n" and len(bayt) >= 24:
        w, h = struct.unpack(">II", bayt[16:24])
        return ".png", w, h
    if bayt[:6] in (b"GIF87a", b"GIF89a") and len(bayt) >= 10:
        w, h = struct.unpack("<HH", bayt[6:10])
        return ".gif", w, h
    if bayt[:4] == b"RIFF" and bayt[8:12] == b"WEBP" and len(bayt) >= 30:
        tip = bayt[12:16]
        if tip == b"VP8X" and len(bayt) >= 30:
            w = 1 + int.from_bytes(bayt[24:27], "little")
            h = 1 + int.from_bytes(bayt[27:30], "little")
            return ".webp", w, h
        if tip == b"VP8 " and len(bayt) >= 30:
            w, h = struct.unpack("<HH", bayt[26:30])
            return ".webp", w & 0x3FFF, h & 0x3FFF
        if tip == b"VP8L" and len(bayt) >= 25:
            b0, b1, b2, b3 = bayt[21:25]
            w = 1 + (((b1 & 0x3F) << 8) | b0)
            h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
            return ".webp", w, h
        return ".webp", 420, 300
    if bayt[:2] == b"\xff\xd8":
        i, n = 2, len(bayt)
        while i + 9 < n:
            if bayt[i] != 0xFF:
                i += 1
                continue
            while i < n and bayt[i] == 0xFF:
                i += 1
            if i >= n:
                break
            m = bayt[i]
            i += 1
            if m in (0xD8, 0xD9, 0x01) or 0xD0 <= m <= 0xD7:
                continue
            if i + 2 > n:
                break
            boy = struct.unpack(">H", bayt[i:i + 2])[0]
            if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF) and i + 7 <= n:
                h, w = struct.unpack(">HH", bayt[i + 3:i + 7])
                return ".jpg", w, h
            i += max(2, boy)
        return ".jpg", 420, 300
    raise Hata("Yalnız PNG, JPEG, WEBP veya GIF görseli karalamaya eklenebilir")


def tuval_gorsel_yol(gid):
    if not re.fullmatch(r"[0-9a-f]{10}", str(gid or "")):
        return None, None
    for uz, mime in TUVAL_GORSEL_TUR.items():
        p = os.path.join(TUVAL_GORSEL_DIZIN, gid + uz)
        if os.path.isfile(p):
            return p, mime
    return None, None


def _nokta_denetle(ns):
    if sum(len(n["n"]) for n in ns if n["tur"] == "kalem") > TOPLAM_NOKTA:
        raise Hata("Tuvalde çok fazla kalem çizgisi var, biraz sil")


def _oturum(v):
    return v if isinstance(v, str) and _NID.fullmatch(v) else None


def _geri_kaydet(ad, oturum, kayit):
    """kayit: [[ne, id, önceki hali, sıra], ...]; ne = ekle | degis | sil."""
    if not kayit:
        return
    y = D.setdefault("tuval_geri", [])
    y.append({"tahta": ad, "oturum": oturum, "kayit": kayit, "z": simdi()})
    del y[:-GERI_MAX]
    _geri_ozet()


def _geri_ozet():
    """Her tuvale kimin kaç geri alma hakkı olduğu (istemci "Geri al" düğmesi için)."""
    for ad, t in D["tahtalar"].items():
        if t.get("tuval"):
            t["geri_oturum"] = [g["oturum"] for g in D.get("tuval_geri", []) if g["tahta"] == ad]


def _merkez(n):
    if n["tur"] == "kalem":
        xs, ys = [p[0] for p in n["n"]], [p[1] for p in n["n"]]
        return {"x": n["x"] + (min(xs) + max(xs)) // 2, "y": n["y"] + (min(ys) + max(ys)) // 2}
    return {"x": n["x"] + n["w"] // 2, "y": n["y"] + n["h"] // 2}


def _baglari_onar(t, kalkan):
    """Ucu artık olmayan nesneye bakan bağ: ucu kalkan nesnenin yerinde serbest kalır."""
    ids = {n["id"] for n in t["nesneler"]}
    yeni = []
    for n in t["nesneler"]:
        if n["tur"] == "bag":
            for u in ("a", "b"):
                bag_id = n[u].get("id")
                if bag_id and bag_id not in ids:
                    if bag_id not in kalkan:
                        n = None
                        break
                    n = {**n, u: _merkez(kalkan[bag_id])}
            if n is None:
                continue
        yeni.append(n)
    t["nesneler"] = yeni


def _alan_geri(ns, simdiki, once):
    """Geri al: değişen alanlar eski değerine döner; geçersiz kalırsa (ör. bağın ucu silinmiş) dokunulmaz."""
    if "alan" not in once:
        return once
    geri = {**simdiki, **once["alan"]}
    for k in once["yok"]:
        geri.pop(k, None)
    try:
        n = nesne_denetle(geri, {x["id"]: x for x in ns})
    except Hata:
        return simdiki
    n["eklendi"], n["degisti"] = simdiki.get("eklendi", simdi()), simdi()
    return n


def tuval_islem(o):
    """Tuval işlemleri. İşlem bu bölümünse True döner (islem() başka bir şey yapmaz)."""
    import copy
    tip, ad = str(o.get("tip") or ""), o.get("tahta")
    t = _tuval(ad)
    if tip.startswith("cizim_") and t:
        raise Hata("Karalama yenilendi; sayfayı yenile")
    if tip == "geri_al" and t:
        oturum = _oturum(o.get("oturum"))
        y = D.setdefault("tuval_geri", [])
        for i in range(len(y) - 1, -1, -1):
            if y[i]["tahta"] == ad and y[i]["oturum"] in (None, oturum):
                break
        else:
            raise Hata("Karalamada geri alınacak bir şey yok")
        g = y.pop(i)
        ns, kalkan = t["nesneler"], {}
        for ne, nid, once, sira in g["kayit"]:
            yer = next((j for j, n in enumerate(ns) if n["id"] == nid), None)
            if ne == "ekle" and yer is not None:
                kalkan[nid] = ns.pop(yer)
            elif ne == "degis" and yer is not None:
                ns[yer] = _alan_geri(ns, ns[yer], once)
            elif ne == "sil" and yer is None:
                ns.insert(min(sira, len(ns)), once)
            elif ne == "sira" and yer is not None:
                ns.insert(min(sira, len(ns) - 1), ns.pop(yer))
        _baglari_onar(t, kalkan)
        _geri_ozet()
        return True
    if tip not in ("nesne_ekle", "nesne_guncelle", "nesne_sil", "nesne_one"):
        return False
    if not t:
        raise Hata("Bu tahtada tuval yok")
    oturum = _oturum(o.get("oturum"))
    ns = t["nesneler"]
    harita = {n["id"]: n for n in ns}

    if tip == "nesne_ekle":
        liste = o.get("nesneler") if "nesneler" in o else [o.get("nesne")]
        if not isinstance(liste, list) or not liste or len(liste) > TOPLU_MAX:
            raise Hata(f"Tek seferde en çok {TOPLU_MAX} nesne eklenir")
        if len(ns) + len(liste) > NESNE_MAX:
            raise Hata(f"Tuval doldu ({NESNE_MAX} nesne), biraz sil")
        yeni = []
        # önce kutular, sonra bağlar: bağ aynı istekte eklenen nesneye bağlanabilsin
        for g in sorted(liste, key=lambda g: isinstance(g, dict) and g.get("tur") == "bag"):
            n = nesne_denetle(g, harita)
            if n["id"] in harita:
                raise Hata("Bu nesne zaten var")
            n["eklendi"] = n["degisti"] = simdi()
            harita[n["id"]] = n
            yeni.append(n)
        _nokta_denetle(ns + yeni)
        ns.extend(yeni)
        _geri_kaydet(ad, oturum, [["ekle", n["id"], None, None] for n in yeni])
        turler = ", ".join(sorted({n["tur"] for n in yeni}))
        olay_yaz("karalama_ekle", ad, f"Karalamaya {len(yeni)} nesne eklendi ({turler})")

    elif tip == "nesne_guncelle":
        degisim = o.get("degisim")
        if not isinstance(degisim, list) or not degisim or len(degisim) > TOPLU_MAX:
            raise Hata("Değişiklik bozuk")
        kayit = []
        for d in degisim:
            if not isinstance(d, dict):
                raise Hata("Değişiklik bozuk")
            n = harita.get(d.get("id"))
            if not n:
                continue   # başkası silmiş: kalanlar yine uygulanır
            alanlar = {k: v for k, v in d.items() if k not in ("id", "tur", "eklendi", "degisti")}
            yeni = nesne_denetle({**n, **alanlar}, harita)
            yeni["eklendi"], yeni["degisti"] = n.get("eklendi", simdi()), simdi()
            # geri al yalnız bu işlemin değiştirdiği alanları eski haline döndürür (başkasının işini bozmaz)
            kayit.append(["degis", n["id"], {"alan": {k: copy.deepcopy(n[k]) for k in alanlar if k in n},
                                             "yok": [k for k in alanlar if k not in n]}, None])
            ns[ns.index(n)] = yeni
            harita[n["id"]] = yeni
        if not kayit:
            raise Hata("Nesne bulunamadı (başkası silmiş olabilir)")
        _nokta_denetle(ns)
        _geri_kaydet(ad, oturum, kayit)

    elif tip == "nesne_one":   # öne getir: çizim sırasında en üste
        idler = o.get("idler")
        if not isinstance(idler, list) or len(idler) > NESNE_MAX:
            raise Hata("Seçim bozuk")
        kume = {i for i in idler if isinstance(i, str)}
        kayit = [["sira", n["id"], None, i] for i, n in enumerate(ns) if n["id"] in kume]
        if not kayit:
            raise Hata("Nesne bulunamadı (başkası silmiş olabilir)")
        t["nesneler"] = [n for n in ns if n["id"] not in kume] + [n for n in ns if n["id"] in kume]
        _geri_kaydet(ad, oturum, kayit)

    else:   # nesne_sil: bağlı oklar da gider (geri alınca birlikte gelir)
        idler = o.get("idler")
        if not isinstance(idler, list) or len(idler) > NESNE_MAX:
            raise Hata("Silinecekler bozuk")
        sil = {i for i in idler if isinstance(i, str)}
        sil |= {n["id"] for n in ns if n["tur"] == "bag" and (n["a"].get("id") in sil or n["b"].get("id") in sil)}
        kayit = [["sil", n["id"], n, i] for i, n in enumerate(ns) if n["id"] in sil]
        if not kayit:
            raise Hata("Zaten silinmiş")
        t["nesneler"] = [n for n in ns if n["id"] not in sil]
        _geri_kaydet(ad, oturum, kayit)
        olay_yaz("karalama_sil", ad, f"Karalamadan {len(kayit)} nesne silindi")
    return True


def tuval_gocur():
    """Karalama tahtasını tuvale çevirir; eski serbest çizimler (kalem/ok/yazı) nesne olur."""
    def cevir(c):
        r = {"siyah": "siyah", "kirmizi": "kirmizi", "mavi": "mavi", "yesil": "yesil"}.get(c.get("renk"), "siyah")
        z = simdi()
        n = c.get("n") or []
        if c.get("tip") == "kalem" and len(n) >= 2:
            x0, y0 = min(p[0] for p in n), min(p[1] for p in n)
            return {"id": c.get("id") or yeni_id(), "tur": "kalem", "renk": r, "x": x0, "y": y0,
                    "n": [[p[0] - x0, p[1] - y0] for p in n][:KALEM_NOKTA], "eklendi": z, "degisti": z}
        if c.get("tip") == "ok" and len(n) == 2:
            return {"id": c.get("id") or yeni_id(), "tur": "bag", "renk": r, "a": {"x": n[0][0], "y": n[0][1]},
                    "b": {"x": n[1][0], "y": n[1][1]}, "stil": "duz", "uc": True, "bas": False, "metin": "",
                    "eklendi": z, "degisti": z}
        if c.get("tip") == "yazi" and n:
            m = str(c.get("metin") or "")[:NESNE_HARF]
            return {"id": c.get("id") or yeni_id(), "tur": "yazi", "renk": r, "x": n[0][0], "y": n[0][1] - 24,
                    "w": max(20, len(m) * 14), "h": 32, "metin": m, "boyut": 22, "oto": True, "eklendi": z, "degisti": z}
        return None

    for ad in TUVAL_TAHTA:
        t = D["tahtalar"].get(ad)
        if not t:
            continue
        t["tuval"] = True
        t.setdefault("nesneler", [])
        if t.get("cizimler"):
            t["nesneler"][:0] = [n for n in map(cevir, t["cizimler"]) if n]
            t["cizimler"] = []
        # eski geri al kayıtları (silinmiş çizimler) tuval yığınına taşınır: herkes geri alabilir
        eski = [g for g in D.get("cop", []) if g.get("tur") == "cizim" and g.get("tahta") == ad]
        if eski:
            D["cop"] = [g for g in D["cop"] if g not in eski]
            for g in eski:
                ns = [n for n in map(cevir, g["cizimler"]) if n]
                if ns:
                    D.setdefault("tuval_geri", []).append(
                        {"tahta": ad, "oturum": None, "kayit": [["sil", n["id"], n, 0] for n in ns], "z": simdi()})
    D.setdefault("tuval_geri", [])
    _geri_ozet()


def tuval_metin(t):
    """Ajanlar için: çerçeve çerçeve notlar ve şekiller, bağlar "A → B"."""
    ns = t.get("nesneler", [])
    if not ns:
        return ["(boş)"]
    harita = {n["id"]: n for n in ns}
    say = {k: sum(1 for n in ns if n["tur"] == k) for k in NESNE_TUR}

    def tek(m):
        return " / ".join(s.strip() for s in str(m or "").split("\n") if s.strip())

    def ad(n):
        m = tek(n.get("metin"))
        if m:
            return f"“{m if len(m) <= 60 else m[:59] + '…'}”"
        return {"not": "(boş not)", "sekil": f"(boş {SEKIL_AD.get(n.get('sekil'), 'şekil')})",
                "yazi": "(boş yazı)", "cerceve": "(adsız çerçeve)",
                "gorsel": n.get("ad") or "(görsel)"}.get(n["tur"], "?")

    def satir(n):
        m = tek(n.get("metin")) or "(boş)"
        if n["tur"] == "not":
            return f"- [not, {RENK_AD[n['renk']]}] {m}"
        if n["tur"] == "sekil":
            return f"- [{SEKIL_AD[n['sekil']]}] {m}"
        if n["tur"] == "gorsel":
            etiket = tek(n.get("metin")) or n.get("ad") or n.get("gorsel_id")
            return f"- [görsel] {etiket}"
        return f"- [yazı] {m}"

    def icinde(n, c):
        mx, my = n["x"] + n["w"] / 2, n["y"] + n["h"] / 2
        return c["x"] <= mx <= c["x"] + c["w"] and c["y"] <= my <= c["y"] + c["h"]

    sira = lambda n: (round(n["y"] / 40), n["x"])   # aşağı yukarı aynı satırdakiler soldan sağa
    kutular = [n for n in ns if n["tur"] in ("not", "sekil", "yazi", "gorsel")]
    cerceveler = sorted((n for n in ns if n["tur"] == "cerceve"), key=sira)
    gorsel_ek = f", {say['gorsel']} görsel" if say.get("gorsel") else ""
    out = [f"Tuval: {say['not']} not, {say['sekil']} şekil, {say['yazi']} yazı, {say['bag']} bağ, "
           f"{say['cerceve']} çerçeve, {say['kalem']} kalem çizgisi{gorsel_ek}"]
    yerlesen = set()
    for c in cerceveler:
        ic = [n for n in kutular if n["id"] not in yerlesen and icinde(n, c)]
        out.append(f"### Çerçeve: {tek(c.get('metin')) or '(adsız)'}" + ("" if ic else " (boş)"))
        for n in sorted(ic, key=sira):
            yerlesen.add(n["id"])
            out.append(satir(n))
    dis = sorted((n for n in kutular if n["id"] not in yerlesen), key=sira)
    if dis:
        out.append("### Çerçeve dışında" if cerceveler else "### Notlar ve şekiller")
        out += [satir(n) for n in dis]
    baglar = [n for n in ns if n["tur"] == "bag"]
    if baglar:
        out.append("### Bağlar")
        for b in baglar:
            uc = [ad(harita[b[u]["id"]]) if b[u].get("id") in harita else "(boş nokta)" for u in ("a", "b")]
            ok = "↔" if b.get("uc") and b.get("bas") else "→" if b.get("uc") else "←" if b.get("bas") else "—"
            out.append(f"- {uc[0]} {ok} {uc[1]}" + (f" ({tek(b.get('metin'))})" if b.get("metin") else ""))
    return out


tuval_gocur()
# ---------- KARALAMA sonu ----------
# ======================================================================


# ---------- HTTP ----------

class Isleyici(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "pano/1"
    timeout = 30

    def log_message(self, *a):
        pass

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError):
            pass   # karşı taraf bağlantıyı kapattı veya zaman aşımı: günlüğü Traceback ile doldurma

    def cevap(self, kod, govde, tur="application/json; charset=utf-8", ek_baslik=None):
        if isinstance(govde, (dict, list)):
            govde = json.dumps(govde, ensure_ascii=False)
        b = govde.encode("utf-8") if isinstance(govde, str) else govde
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if ek_baslik:
            for k, v in ek_baslik.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def _csrf_denetle(self):
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs == "cross-site":
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        if origin.lower() == "null":
            return False
        host_hdr = (self.headers.get("Host") or "").strip()
        if not host_hdr:
            return False
        try:
            op = urlparse(origin)
            hp = urlparse("http://" + host_hdr)
            if op.scheme not in ("http", "https") or not op.hostname or not hp.hostname:
                return False
            if op.hostname.lower() != hp.hostname.lower():
                return False
            varsayilan_port = 443 if op.scheme == "https" else 80
            o_port = op.port or varsayilan_port
            h_port = hp.port or varsayilan_port
            return o_port == h_port
        except ValueError:
            return False

    def _kota_yetki_denetle(self):
        """POST /api/kota için (izinli, kod, mesaj) döndürür."""
        if KOTA_JETON:
            gelen = ""
            auth = (self.headers.get("Authorization") or "").strip()
            if auth.lower().startswith("bearer "):
                gelen = auth[7:].strip()
            if not gelen:
                gelen = (self.headers.get("X-Kota-Jeton") or self.headers.get("X-Khipu-Kota-Token") or "").strip()
            if not gelen or not hmac.compare_digest(gelen, KOTA_JETON):
                return False, 401, "Yetkisiz kota isteği"
            return True, 200, ""
        if KOTA_ACIK:
            return True, 200, ""
        if not kota_ip_izinli(self.client_address[0]):
            return False, 403, "Kota yazma yalnız yerel ağ veya Tailscale üzerinden yapılabilir"
        return True, 200, ""

    def govde(self, max_boyut=MAX_GOVDE):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0:
            raise Hata("İstek bozuk (Content-Length)")
        if n > max_boyut:
            raise Hata("İstek çok büyük")
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise Hata("JSON bekleniyor")

    def _host_denetle(self):
        return host_izinli_mi(self.headers.get("Host"))

    def do_GET(self):
        if not self._host_denetle():
            self.close_connection = True
            return self.cevap(403, {"hata": "İzin verilmeyen Host başlığı"})
        yol = urlparse(self.path).path
        if yol in ("/", "/index.html"):
            with open(os.path.join(STATIK, "index.html"), "rb") as f:
                sayfa = f.read().replace(b"__EKIP__", html_kacis(EKIP).encode())
                return self.cevap(200, sayfa, "text/html; charset=utf-8", ek_baslik={"Content-Security-Policy": SAYFA_CSP})
        if yol == "/karalama.js":   # karalama tuvalinin istemcisi
            with open(os.path.join(STATIK, "karalama.js"), "rb") as f:
                return self.cevap(200, f.read(), "text/javascript; charset=utf-8")
        if yol == "/api/durum":
            with kilit:
                return self.cevap(200, genel())
        if yol == "/api/kota":
            q = parse_qs(urlparse(self.path).query)
            bicim = ((q.get("bicim") or ["json"])[0] or "json").lower()
            with kilit:
                if bicim == "metin":
                    return self.cevap(200, kota_metin(), "text/plain; charset=utf-8")
                return self.cevap(200, kota_genel())
        if yol == "/api/metin":
            q = parse_qs(urlparse(self.path).query)
            idler = (q.get("id") or [""])[0] in ("1", "true", "evet")
            with kilit:
                return self.cevap(200, metin_ozet(idler=idler), "text/plain; charset=utf-8")
        if yol == "/api/degisiklikler":
            q = parse_qs(urlparse(self.path).query)
            ilk = lambda a: (q.get(a) or [None])[0]
            son_saat = ilk("son_saat")
            baslangic = ilk("baslangic")
            tahta_f = ilk("tahta")
            try:
                limit = int(ilk("limit") or 50)
            except ValueError:
                limit = 50
            bicim = (ilk("bicim") or "json").lower()
            with kilit:
                if bicim == "metin":
                    return self.cevap(200, degisiklik_metin(son_saat, baslangic, tahta_f, limit), "text/plain; charset=utf-8")
                liste, toplam = degisiklik_al(son_saat, baslangic, tahta_f, limit)
                return self.cevap(200, {"toplam": toplam, "gosterilen": len(liste), "olaylar": liste})
        if yol == "/api/oda":
            q = parse_qs(urlparse(self.path).query)
            ilk = lambda a: (q.get(a) or [None])[0]
            try:
                limit = int(ilk("limit") or 20)
            except ValueError:
                limit = 20
            son_id, kime, etiket = ilk("son_id"), ilk("kime"), ilk("etiket")
            yalniz_etiket = (ilk("yalniz_etiket") or "").lower() in ("1", "true", "evet")
            ajan_okuyan = ilk("ajan")
            bicim = (ilk("bicim") or "json").lower()
            with kilit:
                if ajan_okuyan:
                    ajan_okudu_isaretle(ajan_okuyan)
                    oda_durum_yayinla()
                if bicim == "metin":
                    return self.cevap(200, oda_metin(limit=limit, son_id=son_id, kime=kime, etiket=etiket, yalniz_etiket=yalniz_etiket), "text/plain; charset=utf-8")
                liste, toplam = oda_al(limit=limit, son_id=son_id, kime=kime, etiket=etiket, yalniz_etiket=yalniz_etiket)
                return self.cevap(200, {"toplam": toplam, "gosterilen": len(liste), "ayar": D.get("oda_ayar"), "mesajlar": liste})
        if yol == "/api/oda/akis":
            return self.oda_akis()
        if yol == "/api/ajanlar":
            with kilit:
                return self.cevap(200, {"ajanlar": ajan_listesi(), "kisiler": oda_cevrimici(), "ayar": D.get("oda_ayar")})
        if yol == "/api/ajan-rehber":
            with kilit:
                ds = (D.get("tahtalar") or {}).get("dosya") or {}
                adaylar = [
                    d for d in ds.get("dosyalar", [])
                    if d.get("sutun") != "cop" and not baglanti_mi(d)
                    and str(d.get("ad") or "").lower() == "khipu-agent.md"
                ]
                adaylar.sort(key=lambda x: int(x.get("zaman") or 0), reverse=True)
                yol_r = dosya_yolu(adaylar[0]["id"]) if adaylar else os.path.join(STATIK, "docs", "KHIPU-AGENT.md")
            if yol_r and os.path.isfile(yol_r):
                with open(yol_r, "rb") as f:
                    return self.cevap(200, f.read(), "text/markdown; charset=utf-8")
            return self.cevap(404, {"hata": "KHIPU-AGENT.md bulunamadı"})
        if yol == "/api/kim":
            q = parse_qs(urlparse(self.path).query)
            detay = ((q.get("detay") or [""])[0] or "").lower() in ("1", "true", "evet")
            ip = self.client_address[0]
            with kilit:
                ip_goruldu(ip)
                if detay:
                    return self.cevap(200, ip_eslesme_ozet(ip))
                ad, tanindi = istemci_ad(ip)
                return self.cevap(200, {"ad": ad, "tanindi": tanindi})
        if yol == "/saglik":
            return self.cevap(200, {"ok": True, "surum": D["surum"]})
        if yol == "/api/akis":
            return self.akis()
        if yol.startswith("/api/oda/ek/"):
            return self.oda_ek_ver(yol.rsplit("/", 1)[1], "indir=1" in (urlparse(self.path).query or ""))
        if yol.startswith("/api/dosya/"):
            return self.dosya_ver(yol.rsplit("/", 1)[1], "indir=1" in (urlparse(self.path).query or ""))
        if yol.startswith("/api/tuval/gorsel/"):
            return self.tuval_gorsel_ver(yol.rsplit("/", 1)[1])
        self.cevap(404, {"hata": "yok"})

    def tuval_gorsel_ver(self, gid):
        yol, mime = tuval_gorsel_yol(gid)
        if not yol:
            return self.cevap(404, {"hata": "Görsel yok"})
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(os.path.getsize(yol)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        self.end_headers()
        with open(yol, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def tuval_gorsel_al(self):
        """POST /api/tuval/gorsel?ad=..&metin=..[&tahta=karalama&x=..&y=..&genislik=..&kim=..], gövde = görsel."""
        q = parse_qs(urlparse(self.path).query)
        ilk = lambda a: (q.get(a) or [""])[0]
        tahta_ad = ilk("tahta") or "karalama"
        ad = "".join(c for c in os.path.basename(ilk("ad").replace("\\", "/")) if ord(c) >= 32).strip()[:120] or "gorsel"
        kim = " ".join(ilk("kim").split())[:30] or "Ajan"
        metin = _yazi(ilk("metin"), NESNE_HARF, "Görsel açıklaması")
        n = int(self.headers.get("Content-Length") or -1)
        if n <= 0 or n > TUVAL_GORSEL_MAX:
            raise Hata(f"Görsel boyutu geçersiz (en çok {TUVAL_GORSEL_MAX // (1024 * 1024)} MB)")
        alan_denetle(n)
        with kilit:
            t_on = _tuval(tahta_ad)
            if not t_on:
                raise Hata("Tuval tahtası bulunamadı")
            if len(t_on["nesneler"]) >= NESNE_MAX:
                raise Hata(f"Tuvalde en çok {NESNE_MAX} nesne sığar")
        if ilk("x") != "" and ilk("y") != "":
            _sayi(ilk("x"), -TUVAL_SINIR, TUVAL_SINIR)
            _sayi(ilk("y"), -TUVAL_SINIR, TUVAL_SINIR)
        bayt = self.rfile.read(n)
        if len(bayt) != n:
            raise Hata("Görsel yüklemesi yarıda kesildi")
        uz, ow, oh = gorsel_incele(bayt)
        ow, oh = max(1, ow), max(1, oh)
        try:
            hedef_w = int(ilk("genislik") or 420)
        except ValueError:
            hedef_w = 420
        w = max(120, min(800, hedef_w))
        h = max(80, min(800, int(round(w * oh / ow))))
        if h == 800 and oh > ow:
            w = max(80, int(round(h * ow / oh)))
        gid = yeni_id()
        os.makedirs(TUVAL_GORSEL_DIZIN, exist_ok=True)
        gecici = os.path.join(TUVAL_GORSEL_DIZIN, gid + uz + ".part")
        hedef = os.path.join(TUVAL_GORSEL_DIZIN, gid + uz)
        try:
            with open(gecici, "wb") as f:
                f.write(bayt)
            os.replace(gecici, hedef)
        except BaseException:
            for p_sil in (gecici, hedef):
                try:
                    os.remove(p_sil)
                except OSError:
                    pass
            raise
        try:
            with kilit:
                t = _tuval(tahta_ad)
                if not t:
                    raise Hata("Tuval tahtası bulunamadı")
                ns = t["nesneler"]
                if len(ns) >= NESNE_MAX:
                    raise Hata(f"Tuvalde en çok {NESNE_MAX} nesne sığar")
                if ilk("x") != "" and ilk("y") != "":
                    x = _sayi(ilk("x"), -TUVAL_SINIR, TUVAL_SINIR)
                    y = _sayi(ilk("y"), -TUVAL_SINIR, TUVAL_SINIR)
                elif ns:
                    kutular = [u for u in ns if "x" in u and "y" in u]
                    if kutular:
                        x = _sayi(max(u["x"] + u.get("w", 240) for u in kutular) + 40, -TUVAL_SINIR, TUVAL_SINIR)
                        y = _sayi(min(u["y"] for u in kutular), -TUVAL_SINIR, TUVAL_SINIR)
                    else:
                        x, y = 80, 80
                else:
                    x, y = 80, 80
                nid = yeni_id()
                z = simdi()
                nesne = {
                    "id": nid, "tur": "gorsel", "renk": "gri", "x": x, "y": y, "w": w, "h": h,
                    "gorsel_id": gid, "ad": ad, "metin": metin, "eklendi": z, "degisti": z,
                }
                ns.append(nesne)
                _geri_kaydet(tahta_ad, None, [["ekle", nid, None, len(ns) - 1]])
                olay_yaz("karalama_gorsel", tahta_ad,
                         f"Karalamaya görsel eklendi: {metin or ad} ({w}×{h})", kim=kim, id=nid)
                degisti()
                surum = D["surum"]
        except BaseException:
            try:
                os.remove(hedef)
            except OSError:
                pass
            raise
        return self.cevap(201, {"ok": True, "surum": surum, "id": nid, "gorsel_id": gid, "w": w, "h": h, "x": x, "y": y})

    def dosya_ver(self, did, indir=False):
        if not re.fullmatch(r"[0-9a-f]{10}", did):
            return self.cevap(404, {"hata": "yok"})
        with kilit:
            try:
                d = dict(dosya_bul(did))
            except Hata:
                return self.cevap(404, {"hata": "Dosya yok"})
        if baglanti_mi(d):   # bağlantı: diskte dosya yok, adrese yönlendir (adres kayıtta denetlendi)
            try:
                hedef = url_denetle(d.get("url"))
            except Hata:
                return self.cevap(404, {"hata": "Bağlantı bozuk"})
            self.send_response(302)
            self.send_header("Location", quote(hedef, safe=":/?#[]@!$&'()*+,;=%~"))
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            return
        yol = dosya_yolu(did)
        if not os.path.exists(yol):
            return self.cevap(404, {"hata": "Dosya diskte yok"})
        tur = goruntulenir_tur(d["ad"])
        self.send_response(200)
        self.send_header("Content-Type", tur or "application/octet-stream")
        self.send_header("Content-Length", str(os.path.getsize(yol)))
        self.send_header("Content-Disposition", f"{'inline' if tur and not indir else 'attachment'}; filename*=UTF-8''{quote(d['ad'])}")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "sandbox")
        self.end_headers()
        with open(yol, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def oda_ek_ver(self, eid, indir=False):
        if not re.fullmatch(r"[0-9a-f]{10}", eid):
            return self.cevap(404, {"hata": "yok"})
        with kilit:
            e = oda_ek_bul(eid)
            e = dict(e) if e else None
        if not e:
            return self.cevap(404, {"hata": "Ek yok"})
        yol = oda_ek_yolu(eid)
        if e.get("silindi") or not os.path.exists(yol):
            return self.cevap(410, {"hata": f"Bu ekin süresi doldu ({ODA_EK_GUN} gün); dosya silindi, kaydı sohbette duruyor"})
        tur = goruntulenir_tur(e["ad"])
        self.send_response(200)
        self.send_header("Content-Type", tur or "application/octet-stream")
        self.send_header("Content-Length", str(os.path.getsize(yol)))
        self.send_header("Content-Disposition", f"{'inline' if tur and not indir else 'attachment'}; filename*=UTF-8''{quote(e['ad'])}")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "sandbox")
        self.send_header("Cache-Control", "private, max-age=3600")
        self.end_headers()
        with open(yol, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def oda_ek_al(self):
        """POST /api/oda/ek?ad=..&kim=.., gövde = dosya. Dönen id, oda_yaz'da 'ekler' ile mesaja bağlanır."""
        q = parse_qs(urlparse(self.path).query)
        ilk = lambda a: (q.get(a) or [""])[0]
        ad = "".join(c for c in os.path.basename(ilk("ad").replace("\\", "/")) if ord(c) >= 32).strip()[:150] or "dosya"
        kim = " ".join(ilk("kim").split())[:30] or "?"
        n = int(self.headers.get("Content-Length") or -1)
        if n <= 0:
            raise Hata("Dosya boş")
        if n > DOSYA_MAX:
            raise Hata(f"Dosya en çok {DOSYA_MAX // 1024 // 1024} MB olabilir")
        with kilit:
            oda_ek_yer_ac(n)
        os.makedirs(ODA_EK_DIZIN, exist_ok=True)
        eid = yeni_id()
        parca = oda_ek_yolu(eid) + ".part"
        try:
            with open(parca, "wb") as f:
                kalan = n
                while kalan:
                    p = self.rfile.read(min(1 << 20, kalan))
                    if not p:
                        raise Hata("Yükleme yarıda kesildi")
                    f.write(p)
                    kalan -= len(p)
            os.replace(parca, oda_ek_yolu(eid))
        except BaseException:
            try:
                os.remove(parca)
            except OSError:
                pass
            raise
        with kilit:
            ODA_EK_BEKLEYEN[eid] = {"ad": ad, "boyut": n, "z": time.time(), "kim": kim}
        return self.cevap(201, {"ok": True, "id": eid, "ad": ad, "boyut": n})

    def dosya_al(self):
        """POST /api/dosya?ad=..&kim=..&aciklama=..[&sutun=..], gövde = dosyanın kendisi."""
        q = parse_qs(urlparse(self.path).query)
        ilk = lambda a: (q.get(a) or [""])[0]
        ad = "".join(c for c in os.path.basename(ilk("ad").replace("\\", "/")) if ord(c) >= 32).strip()[:150] or "dosya"
        kim = " ".join(ilk("kim").split())[:30] or "?"
        aciklama = " ".join(ilk("aciklama").split())
        if len(aciklama) > ACIKLAMA_HARF:
            raise Hata(f"Açıklama en çok {ACIKLAMA_HARF} harf olabilir")
        n = int(self.headers.get("Content-Length") or -1)
        alan_denetle(n)
        t = D["tahtalar"]["dosya"]
        os.makedirs(DOSYA_DIZIN, exist_ok=True)
        did = yeni_id()
        parca_yol = dosya_yolu(did) + ".part"
        try:
            with open(parca_yol, "wb") as f:
                kalan = n
                while kalan:
                    p = self.rfile.read(min(1 << 20, kalan))
                    if not p:
                        raise Hata("Yükleme yarıda kesildi")
                    f.write(p)
                    kalan -= len(p)
            os.replace(parca_yol, dosya_yolu(did))
        except BaseException:
            try:
                os.remove(parca_yol)
            except OSError:
                pass
            raise
        with kilit:
            d = {"id": did, "ad": ad, "boyut": n, "aciklama": aciklama, "kim": kim,
                 "sutun": dosya_sutunu(t, ilk("sutun"), kim), "zaman": simdi()}
            t["dosyalar"].insert(0, d)
            olay_yaz("dosya_ekle", "dosya",
                     f"Dosya yüklendi ({sutun_adi(t, d['sutun'])}): {aciklama or ad} ({ad})",
                     kim=kim, id=did)
            degisti()
        return self.cevap(201, {"ok": True, "id": did})

    def akis(self):
        q = queue.Queue(maxsize=1)
        ca = getattr(self, "client_address", None)
        ip = ip_norm(ca[0] if ca else "")
        dolu = False
        with kilit:
            if len(dinleyiciler) >= SSE_MAX:
                dolu = True
            else:
                dinleyiciler.add(q)
                dinleyici_ip[q] = ip
                ip_goruldu(ip)
                ilk = json.dumps(genel(), ensure_ascii=False, separators=(",", ":"))
                oda_durum_yayinla(haric=q)
        if dolu:
            return self.cevap(503, {"hata": "Çok fazla canlı bağlantı"})
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                self.connection.settimeout(None)
            except OSError:
                pass
            self.wfile.write(f"retry: 2000\ndata: {ilk}\n\n".encode("utf-8"))
            self.wfile.flush()
            while True:
                try:
                    m = f"data: {q.get(timeout=20)}\n\n"
                except queue.Empty:
                    m = ": nabiz\n\n"
                self.wfile.write(m.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with kilit:
                dinleyiciler.discard(q)
                dinleyici_ip.pop(q, None)
                oda_durum_yayinla()

    def oda_akis(self):
        """Ajan köprüleri için hafif Oda mesaj akışı (SSE)."""
        q_params = parse_qs(urlparse(self.path).query)
        ajan_ad = ((q_params.get("ajan") or [""])[0] or "").strip()[:30]
        q = queue.Queue(maxsize=32)
        dolu = False
        with kilit:
            if len(oda_dinleyiciler) >= ODA_SSE_MAX:
                dolu = True
            else:
                oda_dinleyiciler.add(q)
                if ajan_ad:
                    ajan_durum_guncelle({"kim": ajan_ad, "durum": "hazir", "kaynak": "kopru"})
                    oda_durum_yayinla()
                son_id = ODA[-1]["id"] if ODA else ""
        if dolu:
            return self.cevap(503, {"hata": "Çok fazla oda dinleyicisi"})
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                self.connection.settimeout(None)
            except OSError:
                pass
            hazir_veri = json.dumps({"ok": True, "son_id": son_id}, ensure_ascii=False, separators=(",", ":"))
            self.wfile.write(f"retry: 2000\nevent: hazir\ndata: {hazir_veri}\n\n".encode("utf-8"))
            self.wfile.flush()
            while True:
                try:
                    veri = q.get(timeout=20)
                    satir = f"event: oda\ndata: {veri}\n\n"
                except queue.Empty:
                    satir = ": nabiz\n\n"
                self.wfile.write(satir.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with kilit:
                oda_dinleyiciler.discard(q)

    def do_POST(self):
        if not self._host_denetle():
            self.close_connection = True
            return self.cevap(403, {"hata": "İzin verilmeyen Host başlığı"})
        yol = urlparse(self.path).path
        if not self._csrf_denetle():
            self.close_connection = True
            return self.cevap(403, {"hata": "Çapraz kaynak POST isteği reddedildi"})
        if yol == "/api/kota":
            izinli, kod, mesaj = self._kota_yetki_denetle()
            if not izinli:
                self.close_connection = True
                return self.cevap(kod, {"hata": mesaj})
            ct = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ct != "application/json":
                self.close_connection = True
                return self.cevap(415, {"hata": "Content-Type application/json olmalı"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                self.close_connection = True
                return self.cevap(400, {"hata": "İstek bozuk (Content-Length)"})
            if n < 0:
                self.close_connection = True
                return self.cevap(400, {"hata": "İstek bozuk (Content-Length)"})
            if n > KOTA_MAX_GOVDE:
                self.close_connection = True
                return self.cevap(413, {"hata": "Kota gövdesi çok büyük (en çok 32 KB)"})
            try:
                ham = self.rfile.read(n)
                o = json.loads(ham or b"{}")
                with kilit:
                    sonuc = kota_guncelle(o)
                    yanit = {"ok": True, "hesap_sayisi": len(KOTA), "degisti": sonuc["degisti"], "kota": kota_genel()}
                kota_kaydet()
                return self.cevap(200, yanit)
            except Hata as h:
                return self.cevap(400, {"hata": str(h)})
            except ValueError:
                return self.cevap(400, {"hata": "JSON bekleniyor"})
        if yol == "/api/dosya":
            try:
                return self.dosya_al()
            except Hata as h:
                self.close_connection = True
                return self.cevap(400, {"hata": str(h)})
            except ValueError:
                self.close_connection = True
                return self.cevap(400, {"hata": "İstek bozuk"})
            except OSError:   # gönderen yükleme sırasında bağlantıyı kopardı
                self.close_connection = True
                return
        if yol == "/api/oda/ek":
            try:
                return self.oda_ek_al()
            except Hata as h:
                self.close_connection = True
                return self.cevap(400, {"hata": str(h)})
            except ValueError:
                self.close_connection = True
                return self.cevap(400, {"hata": "İstek bozuk"})
            except OSError:
                self.close_connection = True
                return
        if yol == "/api/tuval/gorsel":
            try:
                return self.tuval_gorsel_al()
            except Hata as h:
                self.close_connection = True
                return self.cevap(400, {"hata": str(h)})
            except ValueError:
                self.close_connection = True
                return self.cevap(400, {"hata": "İstek bozuk"})
            except OSError:
                self.close_connection = True
                return
        ct_genel = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ct_genel in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
            self.close_connection = True
            return self.cevap(415, {"hata": "JSON istekleri için Content-Type application/json olmalı"})
        try:
            o = self.govde()
            if not isinstance(o, dict):
                raise Hata("JSON nesnesi bekleniyor")
            ip = self.client_address[0]
            with kilit:
                if yol == "/api/islem":
                    veri = {**o, "_ip": ip} if o.get("tip") in ("oda_yaz", "ip_tanit") else {k: v for k, v in o.items() if k != "_ip"}
                    sonuc = islem(veri)
                    degisti()
                    ek = sonuc if isinstance(sonuc, dict) else ({"mesaj": sonuc} if sonuc else {})
                    return self.cevap(200, {"ok": True, "surum": D["surum"], **ek})
                if yol == "/api/ajan/durum":
                    kayit = ajan_durum_guncelle(o)
                    oda_durum_yayinla()
                    return self.cevap(200, {"ok": True, "ajan": kayit["ad"], "durum": kayit["durum"]})
                if yol == "/api/serit":
                    s = serit_ekle(o)
                    degisti()
                    return self.cevap(201, {"ok": True, "id": s["id"]})
                if yol == "/api/ajan/kart":
                    sonuc = islem({**o, "tip": "ajan_kart_ekle"})
                    degisti()
                    return self.cevap(201, {"ok": True, "surum": D["surum"], **sonuc})
                if yol == "/api/ajan/tasi":
                    sonuc = islem({**o, "tip": "ajan_kart_tasi"})
                    degisti()
                    return self.cevap(200, {"ok": True, "surum": D["surum"], **sonuc})
                if yol == "/api/oda":
                    sonuc = islem({**o, "tip": "oda_yaz", "_ip": ip})
                    degisti()
                    return self.cevap(201, {"ok": True, "surum": D["surum"], **sonuc})
            self.cevap(404, {"hata": "yok"})
        except Hata as h:
            hata = {"hata": str(h)}
            if getattr(h, "kod", None):
                hata["kod"] = h.kod
            self.cevap(400, hata)
        except (KeyError, TypeError, ValueError):
            self.cevap(400, {"hata": "İstek bozuk"})


def main():
    os.makedirs(VERI, exist_ok=True)
    threading.Thread(target=kaydedici, daemon=True).start()
    threading.Thread(target=bekci, daemon=True).start()
    kirli.set()  # ilk kayıt ya da biçim göçü hemen diske yazılsın
    def tg_baslat():   # Telegram yavaş ya da erişilemezse tahta/Oda açılışı beklemesin (getMe 90 sn'ye kadar sürebilir)
        try:
            import khipu_tg
            khipu_tg.baslat(sys.modules[__name__])
        except Exception as h:   # Telegram çökse de tahta çalışsın
            print(f"[telegram] başlatılamadı: {h}", flush=True)
    threading.Thread(target=tg_baslat, daemon=True).start()
    def kapan(*_):   # docker stop / Ctrl+C: son saniyedeki değişiklik kaybolmasın
        # Her zaman kaydet: arka planda yarım kalmış bir kayıt varsa (kirli bayrağı inmiş ama dosya
        # henüz yerine konmamış) kaydet() onun bitmesini bekler, sonra son hali yazar.
        kaydet()
        sys.exit(0)
    for sinyal in ("SIGTERM", "SIGINT", "SIGBREAK"):   # SIGBREAK: Windows'ta Ctrl+Break
        if hasattr(signal, sinyal):
            signal.signal(getattr(signal, sinyal), kapan)
    s = ThreadingHTTPServer((ADRES, PORT), Isleyici)
    s.daemon_threads = True
    print(f"pano dinliyor :{PORT}, veri {VERI}", flush=True)
    s.serve_forever()


if __name__ == "__main__":
    main()
