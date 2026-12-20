#!/usr/bin/env python3
"""Khipu MCP sunucusu (yalnız standart kitaplık, stdio JSON-RPC 2.0).

Ajanlara (ör. Hermes) kabuk/terminal yetkisi vermeden Khipu tahtasını okuma,
değişiklik günlüğünü sorgulama, doğrudan kart ekleme/taşıma, şeride not bırakma,
dosya yükleme/indirme ve bağlantı kaydetme araçları sunar.

Ortam değişkenleri:
  KHIPU_URL        Varsayılan: http://127.0.0.1:3003
  KHIPU_AJAN       Varsayılan: Hermes
  KHIPU_MEDIA_DIR  Varsayılan: ~/.hermes/cache/documents (Telegram MEDIA: gönderimi için)
  KORDON_URL       İsteğe bağlı: salt-okunur Kordon izleme sunucusu (ör. http://100.x.y.z:3002)
  KHIPU_KOPRU_TETIK  Oda köprüsü ajanı çalıştırırken koyar; varsa Oda yazımları "köprü (otomatik)"
                     sayılır, yoksa insanın doğrudan isteği sayılır (tur kilidine takılmaz)
"""
import json
import os
import pathlib
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

KHIPU_URL = os.environ.get("KHIPU_URL", "http://127.0.0.1:3003").rstrip("/")
KORDON_URL = os.environ.get("KORDON_URL", "").rstrip("/")
AJAN_AD = os.environ.get("KHIPU_AJAN", "Hermes").strip() or "Hermes"
HERMES_HOME = pathlib.Path(os.environ.get("HERMES_HOME", str(pathlib.Path.home() / ".hermes"))).resolve()
MEDIA_DIR = pathlib.Path(os.environ.get("KHIPU_MEDIA_DIR", str(HERMES_HOME / "cache" / "documents"))).resolve()
IZINLI_EK_DIZINLER = (
    MEDIA_DIR,
    (HERMES_HOME / "cache" / "documents").resolve(),
    (HERMES_HOME / "cache" / "images").resolve(),
    (HERMES_HOME / "cache" / "vision").resolve(),
    (HERMES_HOME / "cache" / "screenshots").resolve(),
    (HERMES_HOME / "cache" / "audio").resolve(),
    (HERMES_HOME / "attachments").resolve(),
    (HERMES_HOME / "image_cache").resolve(),
    (HERMES_HOME / "document_cache").resolve(),
)
METIN_UZANTI = set((
    ".txt .md .csv .tsv .json .jsonl .log .yml .yaml .toml .ini .cfg .conf .env .xml .sql .diff .patch "
    ".py .js .mjs .ts .tsx .jsx .vue .html .htm .css .scss .java .kt .go .rs .c .h .cpp .hpp .cs .rb .php "
    ".sh .bash .ps1 .bat .lua .r .dart .swift .proto .graphql .tf .ipynb"
).split())
PROTOKOL = "2024-11-05"
_SON_NABIZ = 0.0
KOPRU_TETIK = os.environ.get("KHIPU_KOPRU_TETIK", "").strip()


def ajan_nabiz_bildir(zorla=False):
    """MCP sunucusu aktifken Khipu Oda'ya ajan varlık sinyali gönderir (engelleyici değil)."""
    global _SON_NABIZ
    if KOPRU_TETIK:   # köprü çalıştırıyor: varlığı köprü bildirir ("düşünüyor" durumunu bozma)
        return
    simdi = time.monotonic()
    if not zorla and (simdi - _SON_NABIZ) < 30.0:
        return
    _SON_NABIZ = simdi

    def _yolla():
        try:
            http_istek("/api/ajan/durum", {"kim": AJAN_AD, "durum": "hazir", "kaynak": "mcp"})
        except Exception:
            pass

    threading.Thread(target=_yolla, daemon=True).start()

ARACLAR = [
    {
        "name": "khipu_oku",
        "description": (
            "Khipu ortak tahtasının tamamını düz metin olarak okur: "
            "Kim ne yapıyor kartları, Ortak hedefler ve tarihler, Dosyalar/bağlantılar, "
            "Karalama şemaları ve Ajan şeridi. Kart ve dosya kimliklerini [id:...] biçiminde içerir."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "idler": {
                    "type": "boolean",
                    "description": "Kart/dosya kimliklerini [id:...] olarak dahil et (varsayılan: true).",
                    "default": True,
                }
            },
        },
    },
    {
        "name": "khipu_degisiklikler",
        "description": (
            "Khipu'da yapılan tüm değişikliklerin arka plan günlüğünü okur (kart ekleme/taşıma/düzenleme/"
            "çizme/silme, dosya yükleme/taşıma, sütun ve karalama değişiklikleri). "
            "'Toplantı sonrası bir şey değişti mi?', 'bugün ne oldu?' soruları için kullan."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "son_saat": {
                    "type": "number",
                    "description": "Son kaç saatteki değişiklikler (ör. 2, 12, 24).",
                },
                "baslangic": {
                    "type": "string",
                    "description": "ISO başlangıç tarihi veya saati (ör. '2026-12-14' veya '2026-12-14T15:00').",
                },
                "tahta": {
                    "type": "string",
                    "enum": ["gorev", "hedef", "dosya", "karalama", "serit", "oda"],
                    "description": "İsteğe bağlı tahta filtresi.",
                },
                "limit": {
                    "type": "integer",
                    "default": 50,
                    "description": "En çok kaç kayıt döndürülsün (1-300).",
                },
            },
        },
    },
    {
        "name": "khipu_kart_ekle",
        "description": (
            "Khipu tahtasına doğrudan kart ekler. 'sutun' verilmezse kart ayrı 'Ajanlar' havuzuna "
            "eklenir (tahta sütunu değildir; ekibin Askıda/Bitti/Vazgeçtik kutularına eklenmez) "
            "VE aynı anda Ajan şeridine de kısa not düşülür. "
            "Tarih metin içinde yazılabilir (ör. 'Rapor teslimi 25 ocak', 'yarın')."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "metin": {
                    "type": "string",
                    "description": "Kart metni (en çok 90 harf). Tarih varsa metnin içine yazılabilir.",
                },
                "sutun": {
                    "type": "string",
                    "description": "Hedef sütun adı (ör. kişi adı, 'Ortak', 'Ajanlar', 'Hedefler', 'Aklımızda'). Boş bırakılırsa ayrı Ajanlar havuzu + Ajan şeridi kullanılır. Görev tahtasında ajan kartları ekibin Askıda/Bitti/Vazgeçtik kutularına eklenmez.",
                },
                "tahta": {
                    "type": "string",
                    "enum": ["gorev", "hedef"],
                    "description": "Hedef tahta: 'gorev' (Kim ne yapıyor, varsayılan) ya da 'hedef' (Ortak hedefler).",
                    "default": "gorev",
                },
                "tarih": {
                    "type": "string",
                    "description": "İsteğe bağlı ayrı tarih yazısı (ör. '19 ocak', '25.12').",
                },
                "renk": {
                    "type": "string",
                    "enum": ["mavi", "sari", "yesil", "pembe"],
                    "description": "Kart rengi (ajan kartları için varsayılan: mavi).",
                    "default": "mavi",
                },
                "seviye": {
                    "type": "string",
                    "enum": ["bilgi", "uyari"],
                    "description": "Şeride düşecek notun seviyesi.",
                    "default": "bilgi",
                },
                "serit": {
                    "type": "boolean",
                    "description": "Sütun verilmiş olsa bile Ajan şeridine de not bırak.",
                },
            },
            "required": ["metin"],
        },
    },
    {
        "name": "khipu_kart_tasi",
        "description": (
            "Khipu'daki bir kartı başka bir sütuna veya alt kutuya ('Askıda', 'Bitti', 'Vazgeçtik') taşır. "
            "Kartı 'id' ile ya da metin parçası ('ara') ile bulur. 'sutun' verilmezse kartı ayrı "
            "'Ajanlar' havuzuna alır ve Ajan şeridine not düşer. Ajanlar havuzundaki bir görev 'Bitti'ye "
            "taşınırsa ekibin Bitti kutusuna geçmez, havuz içinde üstü çizilir; Askıda/Vazgeçtik kutularına taşınmaz."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {
                    "type": "string",
                    "description": "Kart kimliği (khipu_oku çıktısındaki [id:...] değeri).",
                },
                "ara": {
                    "type": "string",
                    "description": "Kart kimliği bilinmiyorsa kart metninden benzersiz bir parça.",
                },
                "sutun": {
                    "type": "string",
                    "description": "Hedef sütun adı veya ID (ör. kişi adı, 'Ortak', 'Ajanlar', 'Askıda', 'Bitti', 'Vazgeçtik'). Boş bırakılırsa Ajanlar havuzu + şerit. Ajanlar havuzundaki kartlar Askıda/Vazgeçtik'e taşınmaz; 'Bitti' üstünü çizer.",
                },
                "tahta": {
                    "type": "string",
                    "enum": ["gorev", "hedef"],
                    "description": "Tahta adı (varsayılan: gorev).",
                    "default": "gorev",
                },
                "serit": {
                    "type": "boolean",
                    "description": "Taşıma işlemini Ajan şeridine de yaz.",
                },
            },
        },
    },
    {
        "name": "khipu_serit_yaz",
        "description": (
            "Khipu'daki sağ Ajan şeridine kısa bilgi veya uyarı notu bırakır "
            "(en çok 200 harf, 72 saat görünür). Tahtaya kart eklemez."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "metin": {
                    "type": "string",
                    "description": "Kısa not metni (en çok 200 harf).",
                },
                "seviye": {
                    "type": "string",
                    "enum": ["bilgi", "uyari"],
                    "description": "Not seviyesi (varsayılan: bilgi).",
                    "default": "bilgi",
                },
            },
            "required": ["metin"],
        },
    },
    {
        "name": "khipu_baglanti_ekle",
        "description": (
            "Dosyalar sekmesine bir web veya Drive bağlantısı kaydeder (yalnız adres saklanır). "
            "Sütun verilmezse ayrı 'Ajan Dosyaları' ('ajanlar') havuzuna düşer."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "http:// veya https:// ile başlayan bağlantı adresi.",
                },
                "aciklama": {
                    "type": "string",
                    "description": "Kısa açıklama (en çok 70 harf).",
                },
                "sutun": {
                    "type": "string",
                    "description": "İsteğe bağlı hedef sütun adı (ör. kişi adı ya da 'Ortak'). Boşsa Ajan Dosyaları ('ajanlar' havuzu).",
                },
            },
            "required": ["url"],
        },
    },
    {
        "name": "khipu_dosya_yukle",
        "description": (
            "Metin/markdown/csv/json içerikli bir dosyayı Khipu Dosyalar sekmesine yükler "
            "(varsayılan: ayrı 'Ajan Dosyaları' / 'ajanlar' havuzu). 'telegrama_gonder: true' verilirse Telegram'a ek olarak "
            "gönderebilmek için yerel kopya ve MEDIA: satırı da döndürür."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ad": {"type": "string", "description": "Dosya adı (ör. 'toplanti_ozeti.md', 'rapor.txt')."},
                "icerik": {"type": "string", "description": "Dosyanın UTF-8 metin içeriği."},
                "aciklama": {"type": "string", "description": "Kısa açıklama (en çok 70 harf)."},
                "sutun": {"type": "string", "description": "İsteğe bağlı hedef sütun adı (ör. kişi adı veya 'Ortak'). Boşsa Ajan Dosyaları ('ajanlar' havuzu)."},
                "telegrama_gonder": {
                    "type": "boolean",
                    "default": False,
                    "description": "True ise yanıtında kullanman için MEDIA:<yol> döndürür (Telegram sohbetine dosya eki olarak gider).",
                },
            },
            "required": ["ad", "icerik"],
        },
    },
    {
        "name": "khipu_dosya_indir",
        "description": (
            "Khipu Dosyalar sekmesindeki bir dosyayı kimliğiyle ([id:...]) indirir. "
            "Metin dosyalarının içeriğini gösterir ve Telegram'a dosya olarak atabilmen için "
            "MEDIA:<yol> satırı döndürür (PDF, görsel, rapor dahil)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Dosya kimliği (khipu_oku çıktısındaki [id:...] değeri)."},
            },
            "required": ["id"],
        },
    },
    {
        "name": "khipu_ek_yukle",
        "description": (
            "Telegram üzerinden kullanıcı tarafından gönderilip Hermes önbelleğine inmiş bir eki "
            "(PDF, görsel, belge vb.) doğrudan Khipu Dosyalar sekmesine yükler "
            "(sütun verilmezse ayrı 'Ajan Dosyaları' / 'ajanlar' havuzuna düşer)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "yol": {"type": "string", "description": "Hermes önbelleğindeki yerel ek dosya yolu."},
                "ad": {"type": "string", "description": "İsteğe bağlı Khipu'da görünecek dosya adı."},
                "aciklama": {"type": "string", "description": "Kısa açıklama (en çok 70 harf)."},
                "sutun": {"type": "string", "description": "Hedef sütun adı (ör. kişi adı veya 'Ortak'). Boşsa Ajan Dosyaları ('ajanlar' havuzu)."},
            },
            "required": ["yol"],
        },
    },
    {
        "name": "khipu_karalama_gorsel",
        "description": (
            "Telegram üzerinden gönderilip Hermes önbelleğine inmiş bir görseli (PNG, JPEG, WEBP, GIF) "
            "doğrudan Khipu 'Karalama' sonsuz tuvaline taşınır/boyutlanır görsel nesnesi olarak yerleştirir. "
            "Kullanıcı 'bunu karalamaya gönder / tuvale koy' dediğinde kullan."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "yol": {"type": "string", "description": "Hermes önbelleğindeki yerel görsel yolu."},
                "metin": {"type": "string", "description": "İsteğe bağlı görselin altında görünecek kısa başlık/açıklama."},
                "ad": {"type": "string", "description": "İsteğe bağlı görsel adı."},
                "genislik": {
                    "type": "integer",
                    "default": 420,
                    "description": "Tuvaldeki hedef genişlik (120-800 px, varsayılan: 420; boy orantılı hesaplanır).",
                },
            },
            "required": ["yol"],
        },
    },
    {
        "name": "khipu_oda_oku",
        "description": (
            "Khipu 'Oda' sekmesindeki ekip ve ajan mesajlarını okur (kota dostu kısa metin biçimi). "
            "Sadece yeni mesajları görmek için önceki okumadaki son [id:...] değerini 'son_id' olarak ver; "
            "kendine yöneltilen mesajları süzmek için 'kime' kullan."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "son_id": {
                    "type": "string",
                    "description": "İsteğe bağlı imleç: yalnızca bu mesaj kimliğinden sonraki yeni mesajları getirir.",
                },
                "kime": {
                    "type": "string",
                    "description": "İsteğe bağlı hedef filtresi (ör. kendi ajan adın veya 'Hermes').",
                },
                "etiket": {
                    "type": "string",
                    "enum": ["bilgi", "soru", "karar", "uyari"],
                    "description": "İsteğe bağlı etiket filtresi.",
                },
                "limit": {
                    "type": "integer",
                    "default": 15,
                    "description": "En çok kaç mesaj getirilsin (1-50, varsayılan: 15).",
                },
            },
        },
    },
    {
        "name": "khipu_oda_yaz",
        "description": (
            "Khipu 'Oda' sekmesine ajan olarak kısa bir mesaj yazar: 1-3 cümle, en çok 500 harf hedefle; başlık ve madde listesi kullanma. "
            "700 harfi aşan metin reddedilmez: sunucu baştan bir kesiti mesajda bırakır, tamamını 'mesajin-tamami.md' ekine koyar. "
            "Kullanıcının doğrudan isteğiyle yazdığın mesaj tur kilidine takılmaz (insan mesajı gibi yeni tur açar, hedef ajan yanıt verebilir); "
            "köprünün otomatik yanıtlarında tur sınırı (varsayılan 4), tekrar engeli ve duraklatma uygulanır. "
            "Sadece gerçekten katkı sağlayacak bilgi/soru/karar/uyarı olduğunda yaz; gereksiz "
            "teşekkür/onay döngüsü başlatma. Geçici dosya paylaşmak için 'ek_metinler' ya da 'ek_yollari' kullan (en çok 10 ek; ek varsa metin boş olabilir)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "metin": {
                    "type": "string",
                    "description": "Kısa mesaj metni (1-3 cümle). 700 harfi aşarsa tamamı otomatik .md eke konur.",
                },
                "kime": {
                    "type": "string",
                    "description": "İsteğe bağlı hedef kişi ya da ajan adı (ör. 'Hermes', 'Kişi 1-Ajan').",
                },
                "yanit": {
                    "type": "string",
                    "description": "İsteğe bağlı yanıtlanan mesajın [id:...] kimliği.",
                },
                "ek_metinler": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"ad": {"type": "string"}, "icerik": {"type": "string"}},
                        "required": ["ad", "icerik"],
                    },
                    "description": (
                        "İsteğe bağlı: mesaja geçici ek olarak konacak metin dosyaları (ör. {'ad': 'hata.log', 'icerik': '...'}). "
                        "Oda ekleri Dosyalar sekmesine girmez, birkaç gün sonra silinir; kalıcı dosya için khipu_dosya_yukle kullan."
                    ),
                },
                "ek_yollari": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "İsteğe bağlı: izinli ek dizinlerindeki yerel dosya yolları (her tür: zip, pdf, görsel, kod…).",
                },
                "etiket": {
                    "type": "string",
                    "enum": ["bilgi", "soru", "karar", "uyari"],
                    "default": "bilgi",
                    "description": "Mesaj türü (varsayılan: bilgi).",
                },
            },
            "required": ["metin"],
        },
    },
    {
        "name": "khipu_oda_ek_indir",
        "description": (
            "Oda mesajındaki geçici bir eki ([ek:...] kimliğiyle) indirir; metin/kod dosyalarının içeriğini gösterir, "
            "yerel kopyanın yolunu (MEDIA:) döndürür. Süresi dolan ekler silinmiştir."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string", "description": "Ek kimliği (khipu_oda_oku çıktısındaki [ek:...] değeri)."}},
            "required": ["id"],
        },
    },
]

if KORDON_URL:
    ARACLAR.append({
        "name": "khipu_sistem_ozet",
        "description": (
            "Kordon izleme sunucusundan salt-okunur canlı altyapı durumunu okur "
            "(sunucular, disk, servis/yedek/veri kalitesi alarmları, siteler ve GitHub repo PR/CI özeti). "
            "Kabuk/SSH çalıştırmadan canlı sistem sorularını yanıtlamak için kullan."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "bolum": {
                    "type": "string",
                    "enum": ["ozet", "alarmlar", "sunucular", "repolar", "siteler"],
                    "default": "ozet",
                    "description": "Okunacak bölüm: 'ozet' (genel + aktif alarmlar), 'alarmlar', 'sunucular', 'repolar' veya 'siteler'.",
                }
            },
        },
    })


def http_istek(yol, govde=None, ham_bayt=None, baslik_ek=None):
    url = KHIPU_URL + yol
    if ham_bayt is not None:
        veri = ham_bayt
        baslik = {"Content-Type": "application/octet-stream", **(baslik_ek or {})}
        metod = "POST"
    elif govde is not None:
        veri = json.dumps(govde, ensure_ascii=False).encode("utf-8")
        baslik = {"Content-Type": "application/json; charset=utf-8", **(baslik_ek or {})}
        metod = "POST"
    else:
        veri = None
        baslik = dict(baslik_ek or {})
        metod = "GET"
    req = urllib.request.Request(url, data=veri, headers=baslik, method=metod)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            ham = r.read()
            tur = r.headers.get("Content-Type", "")
            hdr = dict(r.headers)
            if "json" in tur:
                return r.status, json.loads(ham.decode("utf-8", "replace")), hdr
            if "text/" in tur:
                return r.status, ham.decode("utf-8", "replace"), hdr
            return r.status, ham, hdr
    except urllib.error.HTTPError as e:
        ham = e.read().decode("utf-8", "replace")
        try:
            j = json.loads(ham)
            return e.code, j.get("hata") or ham, {}
        except ValueError:
            return e.code, ham, {}
    except Exception as e:
        return 0, f"Khipu bağlantı hatası: {e}", {}


def dosya_sutun_id_bul(ad):
    ham = str(ad or "").strip()
    if not ham:
        return "ajanlar"
    hedef = ham.replace("İ", "i").replace("I", "ı").lower()
    if hedef in ("ajanlar", "ajan", "ajan dosyaları", "ajan dosyalari"):
        return "ajanlar"
    kod, durum, _ = http_istek("/api/durum")
    if kod != 200 or not isinstance(durum, dict):
        return "ajanlar"
    for s in durum.get("tahtalar", {}).get("dosya", {}).get("sutunlar", []):
        if s["id"] == ham or s["ad"].replace("İ", "i").replace("I", "ı").lower().strip() == hedef:
            return s["id"]
    return "ajanlar"


def guvenli_dosya_adi(ad):
    ad = os.path.basename(str(ad or "dosya.txt").replace("\\", "/")).strip()
    ad = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", ad)
    return ad[:120] or "dosya.txt"


def izinli_ek_yolu(yol):
    p = pathlib.Path(str(yol or "")).expanduser().resolve()
    if not p.is_file():
        return None
    for kok in IZINLI_EK_DIZINLER:
        try:
            p.relative_to(kok)
            return p
        except ValueError:
            continue
    return None


def arac_calistir(ad, arg):
    arg = arg or {}
    if ad == "khipu_oku":
        idler = arg.get("idler", True) is not False
        kod, icerik, _ = http_istek("/api/metin?id=1" if idler else "/api/metin")
        return kod == 200, icerik if isinstance(icerik, str) else json.dumps(icerik, ensure_ascii=False)

    if ad == "khipu_degisiklikler":
        q = {"bicim": "metin"}
        for k in ("son_saat", "baslangic", "tahta", "limit"):
            if arg.get(k) is not None and arg.get(k) != "":
                q[k] = str(arg[k])
        kod, icerik, _ = http_istek("/api/degisiklikler?" + urllib.parse.urlencode(q))
        return kod == 200, icerik if isinstance(icerik, str) else json.dumps(icerik, ensure_ascii=False)

    if ad == "khipu_kart_ekle":
        govde = {"kim": AJAN_AD, "metin": arg.get("metin", ""), "tahta": arg.get("tahta") or "gorev"}
        for k in ("sutun", "tarih", "renk", "seviye", "serit"):
            if arg.get(k) is not None and arg.get(k) != "":
                govde[k] = arg[k]
        kod, y, _ = http_istek("/api/ajan/kart", govde)
        if kod in (200, 201) and isinstance(y, dict):
            ek = " + Ajan şeridine not düştü" if y.get("serit_id") else ""
            return True, f"Kart eklendi [id:{y.get('id')}] → {y.get('sutun_ad')}{ek}."
        return False, str(y)

    if ad == "khipu_kart_tasi":
        govde = {"kim": AJAN_AD, "tahta": arg.get("tahta") or "gorev"}
        for k in ("id", "ara", "sutun", "serit"):
            if arg.get(k) is not None and arg.get(k) != "":
                govde[k] = arg[k]
        kod, y, _ = http_istek("/api/ajan/tasi", govde)
        if kod == 200 and isinstance(y, dict):
            ek = " + Ajan şeridine not düştü" if y.get("serit_id") else ""
            if y.get("cizili"):
                return True, f"Ajan görevi tamamlandı (üstü çizildi) [id:{y.get('id')}] — {y.get('sutun_ad')} havuzunda{ek}."
            return True, f"Kart taşındı [id:{y.get('id')}]: {y.get('onceki')} → {y.get('sutun_ad')}{ek}."
        return False, str(y)

    if ad == "khipu_serit_yaz":
        govde = {"kim": AJAN_AD, "metin": arg.get("metin", ""), "seviye": arg.get("seviye") or "bilgi"}
        kod, y, _ = http_istek("/api/serit", govde)
        if kod in (200, 201) and isinstance(y, dict):
            return True, f"Ajan şeridine yazıldı [id:{y.get('id')}]."
        return False, str(y)

    if ad == "khipu_baglanti_ekle":
        sutun_id = dosya_sutun_id_bul(arg.get("sutun"))
        govde = {
            "tip": "baglanti_ekle",
            "url": arg.get("url", ""),
            "kim": AJAN_AD,
            "aciklama": arg.get("aciklama") or "",
        }
        if sutun_id:
            govde["sutun"] = sutun_id
        kod, y, _ = http_istek("/api/islem", govde)
        if kod == 200 and isinstance(y, dict):
            return True, f"Bağlantı kaydedildi [id:{y.get('id')}]: {y.get('ad')}."
        return False, str(y)

    if ad == "khipu_dosya_yukle":
        dosya_ad = guvenli_dosya_adi(arg.get("ad"))
        bayt = str(arg.get("icerik") or "").encode("utf-8")
        if not bayt:
            return False, "Dosya içeriği boş olamaz."
        aciklama = str(arg.get("aciklama") or "")[:70]
        sutun_id = dosya_sutun_id_bul(arg.get("sutun"))
        q = {"ad": dosya_ad, "kim": AJAN_AD, "aciklama": aciklama}
        if sutun_id:
            q["sutun"] = sutun_id
        kod, y, _ = http_istek("/api/dosya?" + urllib.parse.urlencode(q), ham_bayt=bayt)
        if kod in (200, 201) and isinstance(y, dict):
            msg = f"Dosya Khipu'ya yüklendi [id:{y.get('id')}]: {dosya_ad} ({len(bayt)} bayt)."
            if arg.get("telegrama_gonder"):
                MEDIA_DIR.mkdir(parents=True, exist_ok=True)
                yerel = MEDIA_DIR / dosya_ad
                yerel.write_bytes(bayt)
                msg += f"\nTelegram sohbetine dosya eki olarak göndermek için yanıtının sonuna şu satırı aynen ekle:\nMEDIA:{yerel}"
            return True, msg
        return False, str(y)

    if ad == "khipu_oda_ek_indir":
        eid = str(arg.get("id") or "").strip()
        if not re.fullmatch(r"[0-9a-f]{10}", eid):
            return False, "Geçersiz ek kimliği (10 haneli hex bekleniyor)."
        kod, veri, hdr = http_istek(f"/api/oda/ek/{eid}?indir=1")
        if kod != 200:
            return False, f"Ek indirilemedi ({kod}): {veri}"
        cd = next((v for k, v in (hdr or {}).items() if k.lower() == "content-disposition"), "")
        m_ad = re.search(r"filename\*=UTF-8''([^;]+)", cd)
        dosya_ad = guvenli_dosya_adi(urllib.parse.unquote(m_ad.group(1)) if m_ad else f"ek_{eid}")
        bayt = veri.encode("utf-8") if isinstance(veri, str) else veri
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        yerel = MEDIA_DIR / dosya_ad
        yerel.write_bytes(bayt)
        satirlar = [f"Ek indirildi: {dosya_ad} ({len(bayt)} bayt)\nMEDIA:{yerel}"]
        if pathlib.Path(dosya_ad).suffix.lower() in METIN_UZANTI:
            onizleme = bayt.decode("utf-8", "replace")
            if len(onizleme) > 12000:
                onizleme = onizleme[:12000] + "\n...(kırpıldı)"
            satirlar.append(f"\n--- İçerik ---\n{onizleme}")
        return True, "\n".join(satirlar)

    if ad == "khipu_dosya_indir":
        did = str(arg.get("id") or "").strip()
        if not re.fullmatch(r"[0-9a-f]{10}", did):
            return False, "Geçersiz dosya kimliği (10 haneli hex bekleniyor)."
        kod, durum, _ = http_istek("/api/durum")
        if kod != 200 or not isinstance(durum, dict):
            return False, "Khipu durumu okunamadı."
        kayit = next((d for d in durum.get("tahtalar", {}).get("dosya", {}).get("dosyalar", []) if d["id"] == did), None)
        if not kayit:
            return False, f"Dosya bulunamadı: {did}"
        if kayit.get("tur") == "baglanti":
            return True, f"Bu kayıt bir bağlantıdır (indirilebilir dosya değil): {kayit.get('ad')} → {kayit.get('url')}"
        kod, veri, _ = http_istek(f"/api/dosya/{did}?indir=1")
        if kod != 200:
            return False, f"Dosya indirilemedi ({kod}): {veri}"
        bayt = veri.encode("utf-8") if isinstance(veri, str) else veri
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        dosya_ad = guvenli_dosya_adi(kayit.get("ad"))
        yerel = MEDIA_DIR / dosya_ad
        yerel.write_bytes(bayt)
        satirlar = [
            f"Dosya indirildi: {dosya_ad} ({len(bayt)} bayt) — Açıklama: {kayit.get('aciklama') or '(yok)'}",
            f"Telegram'a dosya eki olarak göndermek için yanıtının sonuna şu satırı ekle:\nMEDIA:{yerel}",
        ]
        if pathlib.Path(dosya_ad).suffix.lower() in METIN_UZANTI:
            onizleme = bayt.decode("utf-8", "replace")
            if len(onizleme) > 12000:
                onizleme = onizleme[:12000] + "\n...(kırpıldı)"
            satirlar.append(f"\n--- İçerik ---\n{onizleme}")
        return True, "\n".join(satirlar)

    if ad == "khipu_ek_yukle":
        p = izinli_ek_yolu(arg.get("yol"))
        if not p:
            return False, "Dosya bulunamadı veya izinli Hermes ek önbellek dizinleri dışında."
        bayt = p.read_bytes()
        if not bayt:
            return False, "Ek dosyası boş."
        dosya_ad = guvenli_dosya_adi(arg.get("ad") or p.name)
        aciklama = str(arg.get("aciklama") or "")[:70]
        sutun_id = dosya_sutun_id_bul(arg.get("sutun"))
        q = {"ad": dosya_ad, "kim": AJAN_AD, "aciklama": aciklama}
        if sutun_id:
            q["sutun"] = sutun_id
        kod, y, _ = http_istek("/api/dosya?" + urllib.parse.urlencode(q), ham_bayt=bayt)
        if kod in (200, 201) and isinstance(y, dict):
            return True, f"Telegram eki Khipu'ya yüklendi [id:{y.get('id')}]: {dosya_ad} ({len(bayt)} bayt)."
        return False, str(y)

    if ad == "khipu_karalama_gorsel":
        p = izinli_ek_yolu(arg.get("yol"))
        if not p:
            return False, "Görsel bulunamadı veya izinli Hermes medya/önbellek dizinleri dışında."
        bayt = p.read_bytes()
        if not bayt:
            return False, "Görsel dosyası boş."
        dosya_ad = guvenli_dosya_adi(arg.get("ad") or p.name)
        q = {"ad": dosya_ad, "kim": AJAN_AD, "tahta": "karalama"}
        if arg.get("metin"):
            q["metin"] = str(arg.get("metin"))[:200]
        if arg.get("genislik"):
            q["genislik"] = str(arg.get("genislik"))
        kod, y, _ = http_istek("/api/tuval/gorsel?" + urllib.parse.urlencode(q), ham_bayt=bayt)
        if kod in (200, 201) and isinstance(y, dict):
            return True, (
                f"Görsel Karalama tuvaline eklendi [id:{y.get('id')}, görsel:{y.get('gorsel_id')}]: "
                f"{dosya_ad} ({y.get('w')}×{y.get('h')})."
            )
        return False, str(y)

    if ad == "khipu_oda_oku":
        ajan_nabiz_bildir()
        q = {"bicim": "metin", "limit": str(arg.get("limit") or 15), "ajan": AJAN_AD}
        for k in ("son_id", "kime", "etiket"):
            if arg.get(k) is not None and str(arg.get(k)).strip() != "":
                q[k] = str(arg[k]).strip()
        kod, icerik, _ = http_istek("/api/oda?" + urllib.parse.urlencode(q))
        return kod == 200, icerik if isinstance(icerik, str) else json.dumps(icerik, ensure_ascii=False)

    if ad == "khipu_oda_yaz":
        ajan_nabiz_bildir()
        govde = {
            "kim": AJAN_AD,
            "tur": "ajan",
            "kaynak": "kopru" if KOPRU_TETIK else "mcp",
            "metin": arg.get("metin", ""),
            "etiket": arg.get("etiket") or "bilgi",
        }
        for k in ("kime", "yanit"):
            if arg.get(k) is not None and str(arg.get(k)).strip() != "":
                govde[k] = str(arg[k]).strip()
        yuklenecek = []
        for x in arg.get("ek_metinler") or []:
            if isinstance(x, dict) and str(x.get("icerik") or ""):
                yuklenecek.append((guvenli_dosya_adi(x.get("ad") or "not.txt"), str(x["icerik"]).encode("utf-8")))
        for yol in arg.get("ek_yollari") or []:
            ep = izinli_ek_yolu(yol)
            if not ep:
                return False, f"Ek yolu bulunamadı ya da izinli dizinler dışında: {yol}"
            yuklenecek.append((guvenli_dosya_adi(ep.name), ep.read_bytes()))
        if len(yuklenecek) > 10:
            return False, "Bir mesaja en çok 10 ek konur."
        ek_idler = []
        for dosya_ad, bayt in yuklenecek:
            if not bayt:
                return False, f"Ek boş: {dosya_ad}"
            q = urllib.parse.urlencode({"ad": dosya_ad, "kim": AJAN_AD})
            kod, y, _ = http_istek("/api/oda/ek?" + q, ham_bayt=bayt)
            if kod not in (200, 201) or not isinstance(y, dict):
                return False, f"Ek yüklenemedi ({dosya_ad}): {y}"
            ek_idler.append(y["id"])
        if ek_idler:
            govde["ekler"] = ek_idler
        kod, y, _ = http_istek("/api/oda", govde)
        if kod in (200, 201) and isinstance(y, dict):
            kalan = y.get("kalan_tur")
            ek = f" (kalan ajan turu: {kalan})" if kalan is not None else ""
            ek_say = f", {len(ek_idler)} ek" if ek_idler else ""
            uzun = " Metin uzundu: tamamı mesajin-tamami.md ekinde, mesajda kesit var." if y.get("uzun_ek") else ""
            return True, f"Oda'ya yazıldı [id:{y.get('id')}]{ek_say}{ek}.{uzun}"
        hata = str(y)
        if "Tur kilidi" in hata or "duraklatıldı" in hata:
            hata += " Zorlama, yeniden deneme: kullanıcıya bildir (Oda'ya bir insan yazınca ya da '▶ Devam ettir' ile açılır)."
        return False, hata

    if ad == "khipu_sistem_ozet":
        if not KORDON_URL:
            return False, "KORDON_URL tanımlı değil."
        bolum = str(arg.get("bolum") or "ozet").strip().lower()
        if bolum not in ("ozet", "alarmlar", "sunucular", "repolar", "siteler"):
            bolum = "ozet"

        def _kordon_get(yol):
            req = urllib.request.Request(KORDON_URL + yol, headers={"Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
            except urllib.error.HTTPError as e:
                return e.code, {"hata": e.read().decode("utf-8", "replace")}
            except Exception as e:
                return 0, {"hata": str(e)}

        if bolum == "ozet":
            k1, oz = _kordon_get("/api/ozet")
            k2, al = _kordon_get("/api/alarmlar")
            if k1 != 200 or not isinstance(oz, dict):
                return False, f"Kordon okunamadı ({k1}): {oz}"
            satirlar = [
                f"# Sistem Özeti ({oz.get('guncelleme', '?')}) — genel: {oz.get('genel', '?')}",
                f"- Sunucular: {(oz.get('sunucular') or {}).get('metin', '?')} (sorunlu: {', '.join((oz.get('sunucular') or {}).get('sorunlu') or []) or 'yok'})",
                f"- Siteler: {(oz.get('siteler') or {}).get('metin', '?')}",
                f"- Alarmlar: {(oz.get('alarmlar') or {}).get('metin', '?')}",
                f"- Repolar: {(oz.get('repolar') or {}).get('toplam', '?')} (son: {(oz.get('repolar') or {}).get('son', '?')}, {(oz.get('repolar') or {}).get('son_ne_zaman', '')})",
            ]
            if k2 == 200 and isinstance(al, dict):
                aktif = al.get("alarmlar") or []
                if aktif:
                    satirlar.append("\nAktif Alarmlar:")
                    for a in aktif[:15]:
                        satirlar.append(f"- [{a.get('seviye', '?')}] {a.get('metin', a.get('anahtar', '?'))}")
            return True, "\n".join(satirlar)
        kod, veri = _kordon_get(f"/api/{bolum}")
        if kod != 200:
            return False, f"Kordon /{bolum} okunamadı ({kod}): {veri}"
        metin = json.dumps(veri, ensure_ascii=False, indent=2)
        if len(metin) > 12000:
            metin = metin[:12000] + "\n...(kırpıldı)"
        return True, metin

    return False, f"Bilinmeyen araç: {ad}"


def yaz(mesaj):
    sys.stdout.write(json.dumps(mesaj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for satir in sys.stdin:
        satir = satir.strip()
        if not satir:
            continue
        try:
            istek = json.loads(satir)
        except ValueError:
            continue
        mid = istek.get("id")
        metod = istek.get("method")
        params = istek.get("params") or {}

        if metod == "notifications/initialized" or mid is None:
            continue
        if metod == "initialize":
            ajan_nabiz_bildir(zorla=True)
            yaz({
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "protocolVersion": params.get("protocolVersion") or PROTOKOL,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "khipu-mcp", "version": "1.2.0"},
                },
            })
        elif metod == "ping":
            yaz({"jsonrpc": "2.0", "id": mid, "result": {}})
        elif metod == "tools/list":
            yaz({"jsonrpc": "2.0", "id": mid, "result": {"tools": ARACLAR}})
        elif metod == "tools/call":
            ok, metin = arac_calistir(params.get("name"), params.get("arguments"))
            yaz({
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "content": [{"type": "text", "text": metin}],
                    "isError": not ok,
                },
            })
        else:
            yaz({
                "jsonrpc": "2.0",
                "id": mid,
                "error": {"code": -32601, "message": f"Method not found: {metod}"},
            })


if __name__ == "__main__":
    main()
