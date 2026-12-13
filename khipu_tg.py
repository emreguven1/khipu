"""Khipu Telegram köprüsü (13.12.2026).

- Not konusu: yeni ya da değişen tarih (deadline / önemli tarih) bildirimi,
  3 gün kala ve günü gelince sabah hatırlatma.
- Dosya konusu: /khipu [kısa açıklama] ile dosya yükleme (dosyanın altına yazılır
  ya da dosyaya yanıt olarak). Dosya gönderenin sütununa gider.
- Kurulum: konunun içinde bir kez /khipu_burasi (ikisi aynı konu) ya da /khipu_burasi not | dosya.

Yalnız standart kitaplık. Jeton /gizli/telegram_token, ayarlar /veri/telegram.json.
Yalnız TELEGRAM_CHAT_ID grubundan gelen komutlara yanıt verir.
"""
import datetime
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

A = None            # app modülü (durum, kilit, yardımcılar)
TOKEN = None
CHAT = None
BOT_ADI = ""
AYAR_YOLU = None
ayar = {"konu": {}, "kisiler": {}, "hatirlatilan": {}, "offset": 0}
ayar_kilit = threading.Lock()

HATIRLAT_GUN = 3
SABAH, AKSAM = 9, 22
TG_INDIRME_MAX = 20 * 1024 * 1024   # Telegram bot API sınırı
ADRES = os.environ.get("KHIPU_ADRES", "http://localhost:3003")
KAPALI = ("bitti", "vazgectik")
YARDIM = ("<b>Khipu komutları</b>\n"
          "/khipu <i>kısa açıklama</i> — dosyanın altına yaz ya da dosyaya yanıt ver: Khipu'ya yükler\n"
          "/khipu_yaklasan — önümüzdeki 14 günün tarihleri\n"
          "/khipu_ben <i>Ad</i> — dosyaların hangi sütuna gideceği\n"
          "/khipu_burasi — bu konuyu Khipu'ya bağla (bir kez; yalnız biri için: not | dosya)")


def kayit(m):
    print(f"[telegram] {m}", flush=True)


# ---------- ayar ----------

def ayar_yukle():
    global ayar
    try:
        with open(AYAR_YOLU, encoding="utf-8") as f:
            ayar.update(json.load(f))
    except (OSError, ValueError):
        pass


def ayar_kaydet():
    with ayar_kilit:
        veri = json.dumps(ayar, ensure_ascii=False, indent=1)
    gecici = AYAR_YOLU + ".gecici"
    with open(gecici, "w", encoding="utf-8") as f:
        f.write(veri)
    os.replace(gecici, AYAR_YOLU)


# ---------- Telegram API ----------

def yinele(is_, kez=3):
    """Kısa bağlantı kopmalarında (connection reset, zaman aşımı) birkaç kez daha dener."""
    for i in range(kez):
        try:
            return is_()
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError):
            if i == kez - 1:
                raise
            time.sleep(2 + 3 * i)


def api(metod, veri=None, sure=30):
    r = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{metod}",
                               data=json.dumps(veri or {}).encode(), headers={"Content-Type": "application/json"})

    def oku():
        with urllib.request.urlopen(r, timeout=sure) as c:
            return json.loads(c.read())
    try:
        j = oku() if metod == "getUpdates" else yinele(oku)
    except urllib.error.HTTPError as h:   # adreste jeton var: yalnız açıklamayı yaz
        try:
            j = json.loads(h.read())
        except ValueError:
            j = {"description": f"HTTP {h.code}"}
    if not j.get("ok"):
        raise RuntimeError(f"{metod}: {j.get('description')}")
    return j["result"]


def gonder(metin, konu=None, yanit=None):
    """konu: 'not' / 'dosya' ya da gelen mesaj (aynı konuya yanıt)."""
    p = {"chat_id": CHAT, "text": metin, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if isinstance(konu, dict):
        if konu.get("is_topic_message"):
            p["message_thread_id"] = konu["message_thread_id"]
        p["reply_parameters"] = {"message_id": konu["message_id"], "allow_sending_without_reply": True}
    elif konu:
        with ayar_kilit:
            tid = ayar["konu"].get(konu)
        if not tid:
            kayit(f"'{konu}' konusu bağlı değil, mesaj atlandı")
            return False
        p["message_thread_id"] = tid
    api("sendMessage", p)
    return True


def e(s):
    return html.escape(str(s or ""), quote=False)


# ---------- tarih yardımcıları ----------

def bugun():
    return datetime.datetime.now(A.TZ).date()


def kalan_yazi(gun):
    f = (gun - bugun()).days
    return "bugün" if f == 0 else "yarın" if f == 1 else f"{f} gün var" if f > 0 else f"{-f} gün geçti"


def tarihli_kartlar():
    """(tahta adı, sütun adı, kart, hedef günü) — açık, tarihli kartlar. A.kilit içinde çağır."""
    for ad, t in A.D["tahtalar"].items():
        if not t.get("kartli"):
            continue
        for k in t["kartlar"]:
            if not k.get("tson") or k["sutun"] in KAPALI or k.get("cizili"):
                continue
            gun = datetime.date.fromisoformat(k.get("tbas") or k["tson"])
            yield ad, A.sutun_adi(t, k["sutun"]) or "?", k, gun


def satir(tahta_ad, sutun, k, gun):
    yer = "Hedef" if tahta_ad == "hedef" else "Görev"
    return f"• <b>{e(k['metin'])}</b> — {e(k['tarih'])} <i>({kalan_yazi(gun)}, {yer} / {e(sutun)})</i>"


# ---------- iş parçacıkları ----------

def haberci():
    """Yeni / değişen tarihler: 30 sn sessizlikten sonra (düzenleme bitsin) Not konusuna."""
    while True:
        time.sleep(10)
        try:
            simdi = time.time()
            satirlar = {"yeni": [], "degisti": []}
            with A.kilit:
                hazir = [kid for kid, v in A.TG_BEKLEYEN.items() if simdi - v["z"] >= 30]
                kartlar = {k["id"]: (ad, s, k, g) for ad, s, k, g in tarihli_kartlar()}
                for kid in hazir:
                    v = A.TG_BEKLEYEN.pop(kid)
                    if kid in kartlar:
                        satirlar[v["tur"]].append(satir(*kartlar[kid]))
            parca = []
            if satirlar["yeni"]:
                parca.append("📌 <b>Yeni tarih</b>\n" + "\n".join(satirlar["yeni"]))
            if satirlar["degisti"]:
                parca.append("✏️ <b>Tarih değişti</b>\n" + "\n".join(satirlar["degisti"]))
            if parca:
                gonder("\n\n".join(parca), "not")
        except Exception as h:
            kayit(f"haberci: {h}")


def hatirlatici():
    """Sabah 09:00'dan sonra: 3 gün kala ve günü gelen tarihler (her biri bir kez)."""
    while True:
        try:
            saat = datetime.datetime.now(A.TZ).hour
            if SABAH <= saat < AKSAM:
                uc, bu, isaret = [], [], []
                with A.kilit:
                    acik = list(tarihli_kartlar())
                with ayar_kilit:
                    gonderilen = ayar.setdefault("hatirlatilan", {})
                    for ad, s, k, gun in acik:
                        fark = (gun - bugun()).days
                        anahtar = f"{HATIRLAT_GUN}:{gun}" if fark == HATIRLAT_GUN else f"0:{gun}" if fark == 0 else None
                        if anahtar and anahtar not in gonderilen.get(k["id"], []):
                            (uc if fark else bu).append(satir(ad, s, k, gun))
                            isaret.append((k["id"], anahtar))
                    canli = {k["id"] for _, _, k, _ in acik}
                    for kid in list(gonderilen):
                        if kid not in canli:
                            del gonderilen[kid]
                parca = []
                if bu:
                    parca.append("🔔 <b>Bugün</b>\n" + "\n".join(bu))
                if uc:
                    parca.append(f"⏰ <b>{HATIRLAT_GUN} gün kaldı</b>\n" + "\n".join(uc))
                if parca and gonder("\n\n".join(parca), "not"):
                    with ayar_kilit:
                        for kid, anahtar in isaret:
                            ayar["hatirlatilan"].setdefault(kid, []).append(anahtar)
                    ayar_kaydet()
        except Exception as h:
            kayit(f"hatirlatici: {h}")
        time.sleep(300)


def dinleyici():
    while True:
        try:
            with ayar_kilit:
                offset = ayar.get("offset", 0)
            guncel = api("getUpdates", {"offset": offset, "timeout": 50, "allowed_updates": ["message"]}, sure=70)
            for u in guncel:
                with ayar_kilit:
                    ayar["offset"] = u["update_id"] + 1
                m = u.get("message")
                if m:
                    try:
                        isle(m)
                    except Exception as h:
                        kayit(f"komut: {h}")
                        ag = isinstance(h, (urllib.error.URLError, OSError)) and not isinstance(h, urllib.error.HTTPError)
                        try:
                            gonder("⚠️ Telegram bağlantısı koptu, kaydedilemedi. Bir daha dener misin?" if ag else f"⚠️ {e(h)}", m)
                        except Exception:
                            pass
            if guncel:
                ayar_kaydet()
        except Exception as h:
            kayit(f"dinleyici: {h}")
            time.sleep(15)


# ---------- komutlar ----------

KOMUT = re.compile(r"^/([a-z_]+)(?:@(\w+))?(?:\s+(.*))?$", re.S | re.I)


def isle(m):
    if str(m["chat"]["id"]) != CHAT:
        return
    km = KOMUT.match((m.get("text") or m.get("caption") or "").strip())
    if not km:
        return
    komut, kime, arg = km.group(1).lower(), km.group(2), " ".join((km.group(3) or "").split())
    if kime and kime.lower() != BOT_ADI.lower():
        return
    if komut == "khipu":
        return dosya_yukle(m, arg)
    if komut == "khipu_burasi":
        return konu_bagla(m, arg.lower())
    if komut == "khipu_ben":
        return kisi_bagla(m, arg)
    if komut == "khipu_yaklasan":
        return yaklasan(m)
    if komut in ("khipu_yardim", "start", "help"):
        return gonder(YARDIM, m)


def ekli_dosya(m):
    """(file_id, ad, boyut) ya da None."""
    if not m:
        return None
    damga = datetime.datetime.fromtimestamp(m.get("date", time.time()), A.TZ).strftime("%Y%m%d_%H%M")
    for tur, uzanti in (("document", ""), ("video", ".mp4"), ("audio", ".mp3"), ("voice", ".ogg"), ("animation", ".mp4")):
        d = m.get(tur)
        if d:
            return d["file_id"], d.get("file_name") or f"{tur}_{damga}{uzanti}", d.get("file_size") or 0
    if m.get("photo"):
        p = max(m["photo"], key=lambda p: p.get("file_size") or p["width"] * p["height"])
        return p["file_id"], f"foto_{damga}.jpg", p.get("file_size") or 0
    return None


def kisi(gonderen):
    """Telegram kişisi -> (kim, dosya sütunu id). Eşleşme yoksa Ortak."""
    t = A.D["tahtalar"]["dosya"]
    sutunlar = {A.katla(s["ad"]): s for s in t["sutunlar"]}
    with ayar_kilit:
        bagli = ayar["kisiler"].get(str(gonderen["id"]))
    for aday in (bagli, gonderen.get("first_name"), gonderen.get("username")):
        s = sutunlar.get(A.katla(aday)) if aday else None
        if s:
            return s["ad"], s["id"]
    ortak = sutunlar.get("ortak") or t["sutunlar"][0]
    return gonderen.get("first_name") or "Telegram", ortak["id"]


def dosya_yukle(m, aciklama):
    hedef = ekli_dosya(m) and m or ekli_dosya(m.get("reply_to_message")) and m["reply_to_message"]
    if not hedef:
        return gonder("Dosyayı gönderirken altına <code>/khipu kısa açıklama</code> yaz "
                      "ya da gönderilmiş bir dosyaya bu komutla yanıt ver.", m)
    fid, ad, boyut = ekli_dosya(hedef)
    if boyut > TG_INDIRME_MAX:
        return gonder(f"Telegram botları 20 MB üstünü indiremiyor. Bunu tarayıcıdan yükle: {ADRES}/#dosya", m)
    yol = api("getFile", {"file_id": fid})["file_path"]

    def indir():
        with urllib.request.urlopen(f"https://api.telegram.org/file/bot{TOKEN}/{yol}", timeout=180) as c:
            return c.read(TG_INDIRME_MAX + 1)
    bayt = yinele(indir)
    if aciklama and len(aciklama) > A.ACIKLAMA_HARF:
        aciklama = aciklama[:A.ACIKLAMA_HARF - 1] + "…"
    with A.kilit:
        kim, sutun = kisi(m["from"])
    d = A.dosya_kaydet_bayt(ad, bayt, kim, aciklama, sutun, {"kaynak": "telegram"})
    with A.kilit:
        sutun_ad = A.sutun_adi(A.D["tahtalar"]["dosya"], d["sutun"])
    ek = "" if aciklama else "\n<i>Açıklama yok: Khipu'da açıklamaya çift tıklayıp yaz.</i>"
    gonder(f"✅ Khipu'ya kaydedildi → <b>{e(sutun_ad)}</b>\n{e(aciklama)}\n<code>{e(ad)}</code>{ek}", m)


def konu_bagla(m, hangi):
    if hangi not in ("", "not", "dosya"):
        return gonder("Kullanım: <code>/khipu_burasi</code> (bildirim + dosya bu konuda) "
                      "ya da yalnız biri için <code>/khipu_burasi not</code> / <code>/khipu_burasi dosya</code>", m)
    if not m.get("is_topic_message"):
        return gonder("Bunu bağlamak istediğin konunun (topic) içinde yaz.", m)
    with ayar_kilit:
        for k in ((hangi,) if hangi else ("not", "dosya")):
            ayar["konu"][k] = m["message_thread_id"]
    ayar_kaydet()
    ne = {"not": "tarih bildirimleri ve hatırlatmalar", "dosya": "dosya yüklemeleri"}.get(
        hangi, "tarih bildirimleri, hatırlatmalar ve dosya yüklemeleri")
    gonder(f"Tamam: Khipu {ne} bu konuda.", m)


def kisi_bagla(m, ad):
    with A.kilit:
        adlar = {A.katla(s["ad"]): s["ad"] for s in A.D["tahtalar"]["dosya"]["sutunlar"]}
    if A.katla(ad) not in adlar:
        return gonder("Kullanım: <code>/khipu_ben Ad</code> — seçenekler: " + ", ".join(adlar.values()), m)
    with ayar_kilit:
        ayar["kisiler"][str(m["from"]["id"])] = adlar[A.katla(ad)]
    ayar_kaydet()
    gonder(f"Tamam: dosyaların <b>{e(adlar[A.katla(ad)])}</b> sütununa gidecek.", m)


def yaklasan(m):
    with A.kilit:
        acik = sorted(tarihli_kartlar(), key=lambda x: x[3])
    sinir = bugun() + datetime.timedelta(days=14)
    gecen = [satir(*x) for x in acik if x[3] < bugun()]
    gelen = [satir(*x) for x in acik if bugun() <= x[3] <= sinir]
    parca = []
    if gecen:
        parca.append("🔴 <b>Tarihi geçmiş, açık</b>\n" + "\n".join(gecen))
    parca.append("🗓 <b>Önümüzdeki 14 gün</b>\n" + ("\n".join(gelen) if gelen else "Yok."))
    gonder("\n\n".join(parca), m)


# ---------- başlat ----------

def baslat(app):
    global A, TOKEN, CHAT, AYAR_YOLU, BOT_ADI
    A = app
    try:
        with open(os.environ.get("KHIPU_TG_JETON", "/gizli/telegram_token"), encoding="utf-8") as f:
            TOKEN = f.read().strip()
    except OSError:
        TOKEN = None
    CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not TOKEN or not CHAT:
        kayit("kapalı (jeton ya da TELEGRAM_CHAT_ID yok)")
        return
    AYAR_YOLU = os.path.join(A.VERI, "telegram.json")
    ayar_yukle()
    try:
        BOT_ADI = api("getMe")["username"]
        api("setMyCommands", {"commands": [
            {"command": "khipu", "description": "Dosyayı Khipu'ya yükle (+ kısa açıklama)"},
            {"command": "khipu_yaklasan", "description": "Önümüzdeki 14 günün tarihleri"},
            {"command": "khipu_ben", "description": "Dosyalarım hangi sütuna gitsin"},
            {"command": "khipu_burasi", "description": "Khipu mesajları bu konuya gelsin"}]})
    except Exception as h:
        kayit(f"başlangıç: {h}")
    A.TG_AKTIF = True
    for is_ in (dinleyici, haberci, hatirlatici):
        threading.Thread(target=is_, daemon=True).start()
    kayit(f"açık: @{BOT_ADI}, konular {ayar['konu']}")
