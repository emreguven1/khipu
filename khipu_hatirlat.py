#!/usr/bin/env python3
"""Khipu günlük tarih hatırlatıcısı (0 LLM token, yalnız standart kitaplık).

Khipu `/api/durum` JSON'unu okuyup gecikmiş veya yaklaşan (varsayılan <= 3 gün)
aktif kartları süzerek Telegram'a temiz bir özet yollar; bugün/gecikmiş iş varsa
Khipu Ajan şeridine de tek satır uyarı bırakır. Acil iş yoksa sessiz kalır.

Ortam değişkenleri:
  KHIPU_URL             Varsayılan: http://127.0.0.1:3003
  KHIPU_ADRES           Mesajda gösterilecek tahta bağlantısı (varsayılan: KHIPU_URL)
  KHIPU_ESIK_GUN        Kaç gün kala hatırlat (varsayılan: 3)
  KHIPU_DURUM_DOSYA     Tekrar önleme durum dosyası (varsayılan: ~/.hermes/state/khipu_hatirlat.json)
  TELEGRAM_BOT_TOKEN    Bot jetonu (yoksa ~/.hermes/.env içinden okunur)
  TELEGRAM_CHAT_ID      Hedef sohbet/grup ID
  TELEGRAM_TOPIC_ID     İsteğe bağlı forum konu (topic) ID
  KHIPU_SERIT_YAZ       "1" (varsayılan) ise gecikmiş/bugün işleri şeride de yazar
"""
import argparse
import datetime
import html
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

TZ = datetime.timezone(datetime.timedelta(hours=3))
KAPALI_SUTUNLAR = {"bitti", "vazgectik"}


def env_dosyadan_oku(anahtar, env_yolu=None):
    """Önce ortam değişkenine, yoksa ~/.hermes/.env dosyasına bakar."""
    val = os.environ.get(anahtar, "").strip()
    if val:
        return val
    yol = pathlib.Path(env_yolu) if env_yolu else (pathlib.Path.home() / ".hermes" / ".env")
    if not yol.is_file():
        return ""
    for satir in yol.read_text(encoding="utf-8", errors="replace").splitlines():
        s = satir.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        if k.strip() == anahtar:
            return v.strip().strip('"').strip("'")
    return ""


def sutun_haritasi(tahta):
    harita = {"askida": "Askıda", "bitti": "Bitti", "vazgectik": "Vazgeçtik"}
    for s in tahta.get("sutunlar", []):
        harita[s["id"]] = s["ad"]
    return harita


def yaklasan_kartlar(durum, bugun=None, esik_gun=3):
    """Aktif kartlardan gecikmiş (kalan < 0) veya kalan <= esik_gun olanları sıralı döndürür."""
    bugun = bugun or datetime.datetime.now(TZ).date()
    sonuc = []
    for tahta_key in ("hedef", "gorev"):
        t = (durum.get("tahtalar") or {}).get(tahta_key)
        if not t or not t.get("kartli"):
            continue
        sutunlar = sutun_haritasi(t)
        for k in t.get("kartlar", []):
            if k.get("cizili") or k.get("sutun") in KAPALI_SUTUNLAR:
                continue
            tson = k.get("tson")
            if not tson:
                continue
            try:
                bitis = datetime.date.fromisoformat(tson[:10])
            except ValueError:
                continue
            kalan = (bitis - bugun).days
            if kalan <= esik_gun:
                sonuc.append({
                    "id": k["id"],
                    "tahta": t.get("ad") or tahta_key,
                    "tahta_key": tahta_key,
                    "sutun": sutunlar.get(k.get("sutun"), "?"),
                    "metin": k.get("metin", ""),
                    "tarih": k.get("tarih") or tson,
                    "tson": tson[:10],
                    "kalan": kalan,
                })
    sonuc.sort(key=lambda x: (x["kalan"], x["tahta_key"], x["sutun"], x["metin"].lower()))
    return sonuc


def etiket_kalan(kalan):
    if kalan < 0:
        return f"{abs(kalan)} gün geçti"
    if kalan == 0:
        return "BUGÜN"
    if kalan == 1:
        return "yarın"
    return f"{kalan} gün kaldı"


def mesaj_bicimle(kartlar, bugun=None, khipu_adres=""):
    """Telegram HTML biçiminde kısa, telefondan okunaklı özet üretir. Kart yoksa None döner."""
    if not kartlar:
        return None
    bugun = bugun or datetime.datetime.now(TZ).date()
    geciken = [k for k in kartlar if k["kalan"] < 0]
    bugunku = [k for k in kartlar if k["kalan"] == 0]
    yaklasan = [k for k in kartlar if k["kalan"] > 0]

    satirlar = [f"<b>Khipu Tarih Hatırlatması</b> ({bugun.strftime('%d.%m.%Y')})"]

    def blok(baslik, liste):
        if not liste:
            return
        satirlar.append(f"\n<b>{baslik}</b>")
        for k in liste:
            m = html.escape(k["metin"])
            s = html.escape(k["sutun"])
            t = html.escape(k["tarih"])
            e = etiket_kalan(k["kalan"])
            satirlar.append(f"• <b>{m}</b> — {t} ({e}) <i>[{s}]</i>")

    blok("🔴 Geciken", geciken)
    blok("🟠 Bugün son gün", bugunku)
    blok("🟡 Yaklaşan", yaklasan)

    if khipu_adres:
        satirlar.append(f'\n<a href="{html.escape(khipu_adres, quote=True)}">Khipu\'yu aç</a>')
    return "\n".join(satirlar)


def serit_ozet(kartlar):
    """Gecikmiş veya bugün son günü olan kartlar için <= 200 harf Ajan şeridi özeti."""
    acil = [k for k in kartlar if k["kalan"] <= 0]
    if not acil:
        return None, None
    seviye = "uyari" if any(k["kalan"] < 0 for k in acil) else "bilgi"
    parcalar = [f"{k['metin']} ({etiket_kalan(k['kalan'])})" for k in acil[:3]]
    ek = f" +{len(acil) - 3}" if len(acil) > 3 else ""
    metin = ("Tarih uyarısı: " + ", ".join(parcalar) + ek)[:200]
    return metin, seviye


def durum_oku(yol):
    p = pathlib.Path(yol)
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def durum_yaz(yol, veri):
    p = pathlib.Path(yol)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def yeni_kartlari_suz(kartlar, durum, bugun_iso):
    """Bugün daha önce aynı (id, tson) için hatırlatma atıldıysa tekrar etme."""
    if durum.get("tarih") != bugun_iso:
        return list(kartlar)
    gonderilen = set(durum.get("anahtarlar", []))
    return [k for k in kartlar if f"{k['id']}:{k['tson']}" not in gonderilen]


_BOT_TOKEN_RX = re.compile(r"/bot[^/\s]+/")


def url_maskele(metin):
    """Telegram bot jetonunu URL veya hata metninden maskeler."""
    return _BOT_TOKEN_RX.sub("/bot<gizli>/", str(metin))


def http_json(url, govde=None, deneme=3):
    veri = json.dumps(govde, ensure_ascii=False).encode("utf-8") if govde is not None else None
    baslik = {"Content-Type": "application/json; charset=utf-8"} if veri is not None else {}
    son_hata = None
    for i in range(deneme):
        req = urllib.request.Request(url, data=veri, headers=baslik, method="POST" if veri is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            son_hata = e
            if i + 1 < deneme:
                time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"HTTP isteği başarısız ({url_maskele(url)}): {url_maskele(son_hata)}")


def telegram_gonder(token, chat_id, metin, topic_id=None, gonder_fn=None):
    govde = {
        "chat_id": chat_id,
        "text": metin,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if topic_id is not None and str(topic_id).strip() != "":
        govde["message_thread_id"] = int(topic_id)
    if gonder_fn is not None:
        return gonder_fn(govde)
    res = http_json(f"https://api.telegram.org/bot{token}/sendMessage", govde, deneme=3)
    if not res.get("ok"):
        raise RuntimeError(f"Telegram hatası: {res}")
    return res


def calistir(
    *,
    khipu_url,
    khipu_adres,
    token,
    chat_id,
    topic_id=None,
    esik_gun=3,
    durum_dosya=None,
    bugun=None,
    dry_run=False,
    zorla=False,
    serit_yaz=True,
    http_fn=http_json,
    tg_fn=None,
):
    bugun = bugun or datetime.datetime.now(TZ).date()
    bugun_iso = bugun.isoformat()
    durum_verisi = http_fn(khipu_url.rstrip("/") + "/api/durum")
    kartlar = yaklasan_kartlar(durum_verisi, bugun=bugun, esik_gun=esik_gun)

    kayit = durum_oku(durum_dosya) if (durum_dosya and not zorla) else {}
    gonderilecek = kartlar if zorla else yeni_kartlari_suz(kartlar, kayit, bugun_iso)
    if not gonderilecek:
        return {"durum": "sessiz", "toplam_acil": len(kartlar), "gonderilen": 0}

    mesaj = mesaj_bicimle(gonderilecek, bugun=bugun, khipu_adres=khipu_adres)
    serit_not, seviye = serit_ozet(gonderilecek)

    if dry_run:
        return {
            "durum": "dry_run",
            "gonderilen": len(gonderilecek),
            "mesaj": mesaj,
            "serit_not": serit_not,
            "serit_seviye": seviye,
        }

    if not token or not chat_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID gerekli")
    telegram_gonder(token, chat_id, mesaj, topic_id=topic_id, gonder_fn=tg_fn)

    if serit_yaz and serit_not:
        try:
            http_fn(khipu_url.rstrip("/") + "/api/serit", {"kim": "Hatırlatıcı", "metin": serit_not, "seviye": seviye})
        except Exception:
            pass

    if durum_dosya:
        eski = set(kayit.get("anahtarlar", [])) if kayit.get("tarih") == bugun_iso else set()
        eski.update(f"{k['id']}:{k['tson']}" for k in gonderilecek)
        durum_yaz(durum_dosya, {"tarih": bugun_iso, "anahtarlar": sorted(eski)})

    return {"durum": "gonderildi", "gonderilen": len(gonderilecek), "serit_not": serit_not}


def main():
    p = argparse.ArgumentParser(description="Khipu günlük sıfır-token tarih hatırlatıcısı")
    p.add_argument("--dry-run", action="store_true", help="Telegram'a göndermeden çıktıyı yazdır")
    p.add_argument("--zorla", action="store_true", help="Bugün gönderilmiş olsa bile tekrar gönder")
    p.add_argument("--esik", type=int, default=int(os.environ.get("KHIPU_ESIK_GUN", "3")), help="Kaç gün kala hatırlat")
    p.add_argument("--chat-id", default="", help="Hedef chat ID (ortam değişkenini ezer)")
    p.add_argument("--topic-id", default=None, help="Hedef forum konu ID")
    args = p.parse_args()

    khipu_url = os.environ.get("KHIPU_URL", "http://127.0.0.1:3003")
    khipu_adres = os.environ.get("KHIPU_ADRES", khipu_url)
    token = env_dosyadan_oku("TELEGRAM_BOT_TOKEN")
    chat_id = args.chat_id or os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    topic_id = args.topic_id if args.topic_id is not None else os.environ.get("TELEGRAM_TOPIC_ID", "").strip() or None
    durum_dosya = os.environ.get(
        "KHIPU_DURUM_DOSYA",
        str(pathlib.Path.home() / ".hermes" / "state" / "khipu_hatirlat.json"),
    )
    serit_yaz = os.environ.get("KHIPU_SERIT_YAZ", "1").strip() not in ("0", "false", "hayir")

    res = calistir(
        khipu_url=khipu_url,
        khipu_adres=khipu_adres,
        token=token,
        chat_id=chat_id,
        topic_id=topic_id,
        esik_gun=args.esik,
        durum_dosya=durum_dosya,
        dry_run=args.dry_run,
        zorla=args.zorla,
        serit_yaz=serit_yaz,
    )
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
