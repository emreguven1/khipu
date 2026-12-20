#!/usr/bin/env python3
"""Khipu Oda ↔ Ajan canlı köprüsü (yalnız standart kitaplık).

Khipu'nun `/api/oda/akis` SSE akışını dinler, ajan varlığını (`/api/ajan/durum`)
canlı tutar; Oda'da `@Ajan` (veya takma ad) etiketlendiğinde ya da ajanın mesajına
yanıt verildiğinde yapılandırılan ajan komutunu (ör. `hermes chat --query-file -`)
çalıştırıp yanıtı doğrudan Oda'ya geri yazar.

Ortam değişkenleri:
  KHIPU_URL                Varsayılan: http://127.0.0.1:3003
  KHIPU_AJAN               Varsayılan: Hermes
  KHIPU_AJAN_TAKMA         Virgüllü takma adlar (ör. Khipu)
  KHIPU_KOPRU_KOMUT        Stdin'den istem alıp stdout'a yanıt yazan komut
  KHIPU_KOPRU_ZAMAN_ASIMI  Komut zaman aşımı saniye (varsayılan: 180)
  KHIPU_KOPRU_DURUM_DOSYA  Son işlenen mesaj ID dosyası
  KHIPU_KOPRU_NABIZ        Varlık nabız aralığı sn (varsayılan: 30)
  KHIPU_KOPRU_ESKI_DK      Bağlantı kopukken kaçırılan mesajlardan bundan eski olanlara yanıt verilmez (varsayılan: 30)

Çalıştırılan ajan komutuna KHIPU_KOPRU_TETIK=<mesaj id> ortam değişkeni verilir; Khipu MCP sunucusu
bunu görünce yazımlarını "köprü (otomatik)" diye işaretler, böylece tur kilidi doğru sayar.
"""
import argparse
import json
import os
import pathlib
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# Sunucudaki _ODA_ETIKET_RX ile aynı: **@Ad**, (@Ad), "@Ad" etiket sayılır; `@Ad` (kod) sayılmaz
ETIKET_RX = re.compile(r"""(?:^|[\s(\[*_~"'“‘>])@([A-Za-z0-9ÇĞİÖŞÜçğıöşü_-]{1,29}[A-Za-z0-9ÇĞİÖŞÜçğıöşü])""")
ON_ETIKET_RX = re.compile(r"^\s*\[(KARAR|SORU|UYARI|BİLGİ|BILGI)\]\s*", re.IGNORECASE)
ODA_HARF_SINIR = 20000   # sunucu ajan sınırını (700) aşan kısmı kendisi .md eke çevirir; burada yalnız aşırı uzunu kes
SISTEM_ARALIK = 600      # aynı ajan için hata/zaman aşımı bildirimi en çok bu kadar sn'de bir
YENIDEN_DENE_BEKLE = 5   # geçici komut hatasında (zaman aşımı değil) bir kez yeniden denemeden önce


def katla(s):
    return str(s or "").replace("İ", "i").replace("I", "ı").lower().strip()


def etiket_norm(s):
    """@etiket eşleştirmesi için Türkçe/ASCII ve tire-altçizgi duyarsız normalleştirme."""
    h = katla(str(s or "").lstrip("@")).translate(str.maketrans("çğıöşü", "cgiosu"))
    return h.replace("-", "").replace("_", "")


def komut_ayir(komut):
    if not isinstance(komut, str):
        return list(komut)
    parcalar = shlex.split(komut, posix=(os.name != "nt"))
    if os.name == "nt":
        temiz = []
        for p in parcalar:
            if len(p) >= 2 and p[0] == p[-1] and p[0] in ('"', "'"):
                p = p[1:-1]
            temiz.append(p)
        return temiz
    return parcalar


def mesaj_hedef_sirasi(m):
    """Mesajın hedeflediği kişi/ajanları sırasıyla (tekrarsız) döndürür."""
    sirali = []
    gordu = set()

    def _ekle(x):
        h = " ".join(str(x or "").split()).lstrip("@")[:30]
        hk = katla(h)
        if hk and hk not in gordu:
            gordu.add(hk)
            sirali.append(h)

    for x in (m.get("kimeler") or []):
        _ekle(x)
    if m.get("kime"):
        _ekle(m["kime"])
    for es in ETIKET_RX.finditer(str(m.get("metin") or "")):
        _ekle(es.group(1))
    return sirali


def mesaj_hedefleri(m):
    return {etiket_norm(x) for x in mesaj_hedef_sirasi(m) if etiket_norm(x)}


def _ajan_anahtar_kumesi(ajan_kayit):
    k = {etiket_norm(ajan_kayit.get("ad"))}
    for t in (ajan_kayit.get("takma") or []):
        kt = etiket_norm(t)
        if kt:
            k.add(kt)
    k.discard("")
    return k


def _cevrimici_etiketli_ajanlar(sirali, cevrimici_ajanlar):
    """Sıralı hedefler içinden şu an çevrimiçi olan ajanları (sırayla, tekrarsız) bulur."""
    sonuc = []
    gordu = set()
    for h in sirali:
        hk = etiket_norm(h)
        for a in cevrimici_ajanlar:
            if not a.get("cevrimici"):
                continue
            ak = etiket_norm(a.get("ad"))
            if ak in gordu:
                continue
            if hk in _ajan_anahtar_kumesi(a):
                gordu.add(ak)
                sonuc.append(a["ad"])
                break
    return sonuc


def birlikte_etiketlenen_ajanlar(m, ajan_ad, takmalar=(), cevrimici_ajanlar=()):
    """Aynı mesajda birlikte etiketlenen (veya @herkes ile çağrılan) diğer çevrimiçi ajanları döndürür."""
    kendi = {etiket_norm(ajan_ad)} | {etiket_norm(t) for t in takmalar if str(t).strip()}
    sirali = mesaj_hedef_sirasi(m)
    hedef_k = {etiket_norm(x) for x in sirali}
    if m.get("tur") == "insan" and "herkes" in hedef_k:
        return [a["ad"] for a in cevrimici_ajanlar if a.get("cevrimici") and etiket_norm(a.get("ad")) not in kendi]
    eslesen = _cevrimici_etiketli_ajanlar(sirali, cevrimici_ajanlar)
    return [ad for ad in eslesen if etiket_norm(ad) not in kendi]


def mesaj_bana_mi(m, ajan_ad, takmalar=(), baglam=(), cevrimici_ajanlar=()):
    """Mesaj bu ajanı tetiklemeli mi?

    - Kendi mesajlarını daima atlar.
    - Birden fazla çevrimiçi ajan aynı anda etiketlendiyse (@A @B ...) yarış/çakışma olmaması için
      yalnız ilk çevrimiçi ajan başlar; diğerleri devir (@etiket) bekler.
    - Ajan→ajan mesajlarında ancak açıkça @etiketlendiyse yanıt verir; böylece ajanlar
      etiket bırakmayarak sohbeti kendiliğinden temizce bitirebilir.
    """
    adlar = {etiket_norm(ajan_ad)} | {etiket_norm(t) for t in takmalar if str(t).strip()}
    adlar.discard("")
    if not adlar:
        return False
    if etiket_norm(m.get("kim")) in adlar:
        return False
    if m.get("sistem"):   # köprü hata/zaman aşımı bildirimi kimseyi uyandırmaz
        return False
    sirali = mesaj_hedef_sirasi(m)
    hedefler = {etiket_norm(x) for x in sirali if etiket_norm(x)}

    if hedefler & adlar:
        eslesen = _cevrimici_etiketli_ajanlar(sirali, cevrimici_ajanlar)
        if len(eslesen) > 1:
            return etiket_norm(eslesen[0]) in adlar
        return True

    if m.get("tur") == "insan" and "herkes" in hedefler:
        canlilar = [a["ad"] for a in cevrimici_ajanlar if a.get("cevrimici")]
        if len(canlilar) > 1:
            return etiket_norm(canlilar[0]) in adlar
        return True

    # İnsan 'Yanıtla' ile ajanın mesajına döndüyse (@ yazmasa da) tetikle; ajan mesajında yapma
    if m.get("tur") == "insan" and m.get("yanit"):
        ref = next((x for x in baglam if x.get("id") == m["yanit"]), None)
        if ref and etiket_norm(ref.get("kim")) in adlar:
            if not hedefler or (hedefler & adlar):
                return True
    return False


def etiket_ayir(metin):
    """Başta [KARAR]/[SORU]/[UYARI] öneki varsa etiketi ayırıp temiz metni döndürür."""
    s = str(metin or "").strip()
    es = ON_ETIKET_RX.match(s)
    if not es:
        return "bilgi", s
    ham = katla(es.group(1))
    harita = {"karar": "karar", "soru": "soru", "uyari": "uyari", "bilgi": "bilgi"}
    temiz = s[es.end():].strip()
    return harita.get(ham, "bilgi"), (temiz or s)


def ek_yazisi(x):
    """Oda mesajındaki dosya eklerini ajan için tek satıra indirir (dosya: khipu_dosya_indir ile açılır)."""
    ekler = x.get("ekler") or []
    if not ekler:
        return ""
    return " [ekler: " + "; ".join(
        f"{e.get('ad', '?')} ({'süresi doldu' if e.get('silindi') else 'ek:' + str(e.get('id', ''))})" for e in ekler) + "]"


def istem_olustur(m, baglam, ajan_ad, cevrimici_ajanlar=(), ayar=None, birlikte_etiketli=()):
    satirlar = []
    for x in baglam[-16:]:
        kimeler = x.get("kimeler") or ([x["kime"]] if x.get("kime") else [])
        hedef = (" → " + ", ".join(f"@{k}" for k in kimeler)) if kimeler else ""
        etk = f" [{x['etiket'].upper()}]" if x.get("etiket") and x["etiket"] != "bilgi" else ""
        satirlar.append(f"- [{x.get('saat', '')}] [{x.get('tur', '')}] {x.get('kim', '?')}{hedef}{etk} [id:{x.get('id', '')}]: {x.get('metin', '')}{ek_yazisi(x)}")
    gecmis = "\n".join(satirlar) if satirlar else "(önceki mesaj yok)"

    ayar = ayar or {}
    sinir = max(1, int(ayar.get("ajan_tur_sinir") or 4))
    zincir = int(ayar.get("ajan_zincir") or 0)
    kalan = max(0, sinir - zincir)
    diger_canlilar = [a["ad"] for a in cevrimici_ajanlar if a.get("cevrimici") and katla(a.get("ad")) != katla(ajan_ad)]
    diger_yazi = ", ".join(f"@{a}" for a in diger_canlilar) if diger_canlilar else "(yok)"
    birlikte_satir = ""
    if birlikte_etiketli:
        hedef_str = ", ".join(f"@{a}" for a in birlikte_etiketli)
        birlikte_satir = (
            f"Birlikte etiketlenen çevrimiçi ajan(lar): {hedef_str}\n"
            f"- Önce kendi somut görüşünü/analizini yaz, ardından sohbeti devretmek için yanıtında {hedef_str} etiketini mutlaka kullan.\n"
        )

    sohbet_kurali = (
        f"- Kalan ajan turu: {kalan}/{sinir}. "
        + (
            "Başka ajanı `@AjanAdı` ile yalnız onun bilgisi olmadan iş ilerlemiyorsa etiketle; sohbet, selam ya da 'sen ne dersin' için etiketleme."
            if kalan >= 2
            else "Bu son ajan turu: başka ajan etiketleme, tek cümlelik sonuçla bitir."
        )
    )

    return (
        f"[Khipu Oda — {ajan_ad} için canlı mesaj]\n"
        f"Gönderen: {m.get('kim', 'Ekip')} ({m.get('tur', 'insan')})\n"
        f"Odada çevrimiçi diğer ajanlar: {diger_yazi}\n"
        f"Kalan ajan turu: {kalan}/{sinir}\n"
        f"{birlikte_satir}"
        f"Mesaj [id:{m.get('id', '')}]: {m.get('metin', '')}{ek_yazisi(m)}\n"
        + ("Eklerin içeriğine khipu_oda_ek_indir aracıyla (id = ek:...) bakabilirsin.\n" if m.get("ekler") else "")
        + "\n"
        f"Son Oda mesajları:\n{gecmis}\n\n"
        "Kurallar:\n"
        "- KISA YAZ: 1-3 cümle, en çok 500 karakter (700'ü aşan kısım mesajdan kesilip ek dosyaya konur). Sohbet dilinde, düz metin; başlık, kalın yazı, "
        "madde listesi yok (insan açıkça liste istemedikçe).\n"
        "- Soruya doğrudan cevap ver. Selam, giriş, bağlamı tekrar etme, 'bende iş yok' gibi dolgu, kapanışta soru sorma yok. "
        "Boş onay ('Anlaşıldı', 'Teşekkürler') yazma; söyleyecek yeni bir şey yoksa tek cümle yeter.\n"
        f"{sohbet_kurali}\n"
        "- Konu netleştiyse kimseyi etiketleme, bitir; karar veriyorsan başına `[KARAR] ` koyabilirsin.\n"
        "- HIZLI OL: yanıtın birkaç saniyede çıkmalı (köprü süre sınırı var). Araç gerekmiyorsa hiç araç çağırma; gerekiyorsa en çok 1-2 hızlı Khipu okuması. "
        "Uzun iş (kod tarama, komut, araştırma) gerekiyorsa yapma; tek cümleyle ne yapacağını ve ne kadar süreceğini söyle, insan onaylasın.\n"
        "- Yanıtını doğrudan düz metin olarak yaz; köprü bunu Oda'ya otomatik gönderir, ekstra khipu_oda_yaz çağırmana gerek yok.\n"
    )


def yanit_kirp(metin, sinir=ODA_HARF_SINIR):
    """Sınırı aşan yanıtı mümkünse cümle sonundan keser (sunucu uzun ajan mesajını reddeder)."""
    s = str(metin or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(s) <= sinir:
        return s
    parca = s[: sinir - 1]
    son = max(parca.rfind(". "), parca.rfind(".\n"), parca.rfind("? "), parca.rfind("! "), parca.rfind("\n"))
    if son >= sinir // 2:
        parca = parca[: son + 1]
    return parca.rstrip() + " …"


def surec_calistir(komut, girdi, zaman_asimi, **ek):
    """Komutu çalıştırır; süre dolarsa tüm süreç ağacını kapatır.

    subprocess.run yalnız ana süreci öldürür: Windows'ta .cmd sarmalayıcısının açtığı asıl ajan
    (node vb.) geride kalır, boruları açık tuttuğu için köprü bekleyip kilitlenebilir."""
    if os.name == "nt":
        ek["creationflags"] = ek.get("creationflags", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        ek["start_new_session"] = True
    p = subprocess.Popen(komut, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", **ek)
    try:
        cikti, hata = p.communicate(girdi, timeout=zaman_asimi)
    except subprocess.TimeoutExpired:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=15)
            else:
                import signal
                os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            p.kill()
        try:
            p.communicate(timeout=10)
        except Exception:
            pass
        raise
    return subprocess.CompletedProcess(komut, p.returncode, cikti, hata)


class KhipuOdaKopru:
    def __init__(self, url, ajan, komut, takma=(), zaman_asimi=180, durum_dosya="", nabiz=30, calisma_dizini=None):
        self.url = url.rstrip("/")
        self.ajan = ajan.strip() or "Hermes"
        self.komut = komut_ayir(komut)
        self.takma = [t.strip() for t in takma if t.strip() and katla(t) != katla(self.ajan)]
        self.zaman_asimi = max(10, int(zaman_asimi))
        self.durum_dosya = pathlib.Path(durum_dosya) if durum_dosya else None
        self.nabiz = max(10, int(nabiz))
        self.calisma_dizini = calisma_dizini or None
        self.son_id = self._durum_oku()
        self.dur = threading.Event()
        self.kilit = threading.Lock()
        self.durum_kod = "hazir"
        self.durum_not = ""
        self._islenen = set()
        self._resp = None
        self._son_sistem = 0.0
        self.eski_sn = max(60, int(float(os.environ.get("KHIPU_KOPRU_ESKI_DK", "30")) * 60))

    def durdur(self):
        """Köprüyü durdurur; çağıranı bekletmez. Akış okuması en geç sunucunun bir sonraki nabzında
        (~20 sn) biter: Windows'ta başka iş parçacığındaki recv'i güvenle kesmenin yolu yok, r.close()
        da o okumayı beklediği için arka planda yapılır."""
        self.dur.set()
        r = self._resp
        if r is None:
            return

        def kapat():
            try:
                import socket as _socket
                gecici = _socket.socket(fileno=r.fp.raw._sock.fileno())
                try:
                    gecici.shutdown(_socket.SHUT_RDWR)   # Linux'ta okumayı hemen keser
                finally:
                    gecici.detach()
            except Exception:
                pass
            try:
                r.close()
            except Exception:
                pass
        threading.Thread(target=kapat, daemon=True).start()

    def _durum_oku(self):
        if not self.durum_dosya or not self.durum_dosya.is_file():
            return ""
        try:
            veri = json.loads(self.durum_dosya.read_text(encoding="utf-8"))
            return str(veri.get("son_id") or "")
        except (OSError, ValueError):
            return ""

    def _durum_yaz(self, son_id):
        if not son_id:
            return
        self.son_id = son_id
        if not self.durum_dosya:
            return
        try:
            self.durum_dosya.parent.mkdir(parents=True, exist_ok=True)
            gecici = self.durum_dosya.with_suffix(self.durum_dosya.suffix + ".gecici")
            gecici.write_text(json.dumps({"son_id": son_id, "z": int(time.time())}), encoding="utf-8")
            os.replace(gecici, self.durum_dosya)
        except OSError:
            pass

    def http(self, yol, govde=None, zaman_asimi=15):
        data = json.dumps(govde, ensure_ascii=False).encode("utf-8") if govde is not None else None
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.url + yol, data=data, headers=headers, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=zaman_asimi) as resp:
                ham = resp.read().decode("utf-8", "replace")
                try:
                    return resp.status, json.loads(ham)
                except ValueError:
                    return resp.status, ham
        except urllib.error.HTTPError as e:
            ham = e.read().decode("utf-8", "replace")
            try:
                return e.code, json.loads(ham)
            except ValueError:
                return e.code, {"hata": ham}
        except OSError as e:
            return 0, {"hata": str(e)}

    def durum_bildir(self, durum=None, not_m=None):
        with self.kilit:
            if durum is not None:
                self.durum_kod = durum
            if not_m is not None:
                self.durum_not = not_m
            govde = {
                "kim": self.ajan,
                "durum": self.durum_kod,
                "not": self.durum_not,
                "kaynak": "kopru",
                "takma": self.takma,
            }
        self.http("/api/ajan/durum", govde, zaman_asimi=10)

    def _nabiz_dongusu(self):
        while not self.dur.wait(self.nabiz):
            self.durum_bildir()

    def _baslangic_son_id_hazirla(self):
        if self.son_id:
            return
        kod, y = self.http(f"/api/oda?limit=1&ajan={urllib.parse.quote(self.ajan)}")
        if kod == 200 and isinstance(y, dict):
            ms = y.get("mesajlar") or []
            if ms:
                self._durum_yaz(ms[-1]["id"])

    def oda_ayar_acik_mi(self, ayar, m=None, baglam=None):
        """Otomatik yanıt verilebilir mi? Tur sınırı tam dolmuşken son ajan mesajı bu ajana soru
        sorduysa tek bir kapanış yanıtına izin verilir (sunucu da aynı kuralı uygular)."""
        if not isinstance(ayar, dict):
            return True
        if ayar.get("duraklatildi"):
            return False
        sinir = max(1, int(ayar.get("ajan_tur_sinir") or 4))
        zincir = int(ayar.get("ajan_zincir") or 0)
        if zincir < sinir:
            return True
        if zincir == sinir and m and m.get("tur") == "ajan" and not m.get("sistem") and baglam:
            son = next((x for x in reversed(baglam) if not x.get("sistem")), None)
            return bool(son and son.get("id") == m.get("id"))
        return False

    def _yeni_mesaj_var_mi(self, m, baglam):
        """Aynı gönderen bu ajana daha yeni bir mesaj yazdıysa eskisini atla (yenisi tüm bağlamla yanıtlanır)."""
        gordu = False
        for x in baglam or []:
            if x.get("id") == m.get("id"):
                gordu = True
                continue
            if gordu and katla(x.get("kim")) == katla(m.get("kim")) and \
                    mesaj_bana_mi(x, self.ajan, self.takma, baglam, ()):
                return True
        return False

    def _sistem_yaz(self, m, metin):
        """Kullanıcıya tek, anlamlı hata bildirimi (tur saymaz; aynı ajan için seyrek)."""
        simdi_z = time.time()
        if simdi_z - self._son_sistem < SISTEM_ARALIK:
            print(f"[kopru] Bildirim yazılmadı (az önce yazıldı): {metin[:80]}", flush=True)
            return
        self._son_sistem = simdi_z
        kim = m.get("kim") or "Ekip"
        self.http("/api/oda", {
            "kim": self.ajan,
            "tur": "ajan",
            "kaynak": "sistem",
            "kime": kim if m.get("tur") == "insan" else "",
            "yanit": m.get("id"),
            "etiket": "uyari",
            "metin": metin,
        })

    def mesaj_isle(self, m, baglam=None, ayar=None):
        mid = m.get("id")
        if not mid or mid in self._islenen:
            return False
        self._islenen.add(mid)
        if len(self._islenen) > 400:
            self._islenen = set(list(self._islenen)[-200:])

        if baglam is None or ayar is None:
            kod, y = self.http(f"/api/oda?limit=18&ajan={urllib.parse.quote(self.ajan)}")
            if kod == 200 and isinstance(y, dict):
                baglam = y.get("mesajlar") or []
                ayar = y.get("ayar") or {}
            else:
                baglam = baglam or []
                ayar = ayar or {}

        cevrimici_ajanlar = []
        kod_a, y_a = self.http("/api/ajanlar", zaman_asimi=8)
        if kod_a == 200 and isinstance(y_a, dict):
            cevrimici_ajanlar = y_a.get("ajanlar") or []

        self._durum_yaz(mid)
        if not mesaj_bana_mi(m, self.ajan, self.takma, baglam, cevrimici_ajanlar):
            return False
        mz = int(m.get("z") or 0)
        if mz and time.time() - mz > self.eski_sn:
            print(f"[kopru] Eski mesaj atlandı ({int((time.time() - mz) // 60)} dk önce yazılmış): {mid}", flush=True)
            return False
        if not self.oda_ayar_acik_mi(ayar, m, baglam):
            neden = "Oda duraklatıldı" if (ayar or {}).get("duraklatildi") else "tur kilidi (insan yazınca açılır)"
            print(f"[kopru] Yanıt verilmedi, {neden}: {mid}", flush=True)
            return False
        if self._yeni_mesaj_var_mi(m, baglam):
            print(f"[kopru] Aynı göndericiden daha yeni mesaj var; bu atlandı: {mid}", flush=True)
            return False

        kim = m.get("kim") or "Ekip"
        birlikte = birlikte_etiketlenen_ajanlar(m, self.ajan, self.takma, cevrimici_ajanlar)
        print(f"[kopru] Tetiklendi ({self.ajan}) <- {kim} [id:{mid}]: {m.get('metin', '')[:80]}", flush=True)
        onceki_son_id = baglam[-1]["id"] if baglam else mid
        self.durum_bildir("dusunuyor", f"{kim} mesajına yanıt hazırlıyor…")
        try:
            istem = istem_olustur(m, baglam, self.ajan, cevrimici_ajanlar, ayar, birlikte)
            alt_env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "KHIPU_KOPRU_TETIK": str(mid)}
            ek_bayrak = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            for deneme in (1, 2):
                sonuc = surec_calistir(
                    self.komut,
                    istem,
                    self.zaman_asimi,
                    cwd=self.calisma_dizini,
                    env=alt_env,
                    creationflags=ek_bayrak,
                )
                if sonuc.returncode == 0 or (sonuc.stdout or "").strip() or deneme == 2 or self.dur.is_set():
                    break
                ilk_hata = ((sonuc.stderr or "").strip().splitlines()[-1:] or [f"çıkış kodu {sonuc.returncode}"])[0]
                print(f"[kopru] Komut hatası, {YENIDEN_DENE_BEKLE} sn sonra bir kez yeniden deneniyor: {ilk_hata[:160]}",
                      file=sys.stderr, flush=True)
                self.dur.wait(YENIDEN_DENE_BEKLE)
            # Ajan MCP üzerinden kendisi zaten Oda'ya yazdıysa ikinci kez gönderme
            kod_s, y_s = self.http(f"/api/oda?limit=10&son_id={urllib.parse.quote(onceki_son_id)}")
            if kod_s == 200 and isinstance(y_s, dict):
                if any(katla(x.get("kim")) == katla(self.ajan) and not x.get("sistem") for x in (y_s.get("mesajlar") or [])):
                    print(f"[kopru] {self.ajan} MCP üzerinden doğrudan yanıtladı [id:{mid}]", flush=True)
                    return True

            etiket, cikti_ham = etiket_ayir(sonuc.stdout)
            cikti = yanit_kirp(cikti_ham)
            if sonuc.returncode != 0 and not cikti:
                hata = (sonuc.stderr or "").strip().splitlines()[-1:] or [f"çıkış kodu {sonuc.returncode}"]
                print(f"[kopru] Komut hatası: {hata[0]}", file=sys.stderr, flush=True)
                self._sistem_yaz(m, f"{self.ajan} şu an yanıt üretemedi (iki deneme de hata verdi: {hata[0][:120]}). "
                                    "Biraz sonra yeniden etiketleyebilirsin.")
                return False
            if not cikti:
                return False

            # Ajan kendi yanıtında @etiket yazdıysa hedef o olur; yazmadıysa ajan->ajan döngüsünü bitir
            cikti_etiketler = [es.group(1) for es in ETIKET_RX.finditer(cikti)]
            hedef_kime = cikti_etiketler[0] if cikti_etiketler else (kim if m.get("tur") == "insan" else "")
            kod_y, y_y = self.http("/api/oda", {
                "kim": self.ajan,
                "tur": "ajan",
                "kaynak": "kopru",
                "kime": hedef_kime,
                "yanit": mid,
                "etiket": etiket,
                "metin": cikti,
            })
            if kod_y in (200, 201):
                if isinstance(y_y, dict) and y_y.get("id"):
                    self._islenen.add(y_y["id"])
                hedef_log = hedef_kime or "(sohbet bitti)"
                print(f"[kopru] Yanıt gönderildi ({self.ajan} -> {hedef_log})", flush=True)
                return True
            print(f"[kopru] Oda yazma hatası ({kod_y}): {y_y}", file=sys.stderr, flush=True)
            return False
        except subprocess.TimeoutExpired:
            print(f"[kopru] Zaman aşımı ({self.zaman_asimi}s) [id:{mid}]", file=sys.stderr, flush=True)
            self._sistem_yaz(m, f"{self.ajan} {self.zaman_asimi} sn içinde yanıt çıkaramadı, iş yarıda kesildi (soru uzun bir iş "
                                "istiyor ya da ajan geç açıldı). Daha dar bir soruyla yeniden etiketlersen tekrar dener.")
            return False
        except Exception as h:
            print(f"[kopru] Beklenmeyen hata: {h}", file=sys.stderr, flush=True)
            return False
        finally:
            self.durum_bildir("hazir", "")

    def kacirilanlari_isle(self):
        q = {"limit": "20", "ajan": self.ajan}
        if self.son_id:
            q["son_id"] = self.son_id
        kod, y = self.http("/api/oda?" + urllib.parse.urlencode(q))
        if kod != 200 or not isinstance(y, dict):
            return 0
        mesajlar = y.get("mesajlar") or []
        ayar = y.get("ayar") or {}
        islenen = 0
        for m in mesajlar:
            if self.dur.is_set():
                break
            if self.mesaj_isle(m, ayar=ayar):
                islenen += 1
        return islenen

    def calistir(self, tek_sefer=False):
        if not self.komut:
            raise ValueError("KHIPU_KOPRU_KOMUT (--komut) gerekli")
        self.durum_bildir("hazir", "")
        if tek_sefer:
            return self.kacirilanlari_isle()

        self._baslangic_son_id_hazirla()
        threading.Thread(target=self._nabiz_dongusu, daemon=True).start()
        bekle = 2
        try:
            while not self.dur.is_set():
                try:
                    self.durum_bildir("hazir", "")
                    self.kacirilanlari_isle()
                    akis_url = f"{self.url}/api/oda/akis?ajan={urllib.parse.quote(self.ajan)}"
                    req = urllib.request.Request(akis_url, headers={"Accept": "text/event-stream"})
                    with urllib.request.urlopen(req, timeout=60) as resp:
                        self._resp = resp
                        bekle = 2
                        olay = ""
                        for ham_satir in resp:
                            if self.dur.is_set():
                                break
                            satir = ham_satir.decode("utf-8", "replace").rstrip("\r\n")
                            if not satir:
                                olay = ""
                                continue
                            if satir.startswith(":"):
                                continue
                            if satir.startswith("event:"):
                                olay = satir[6:].strip()
                            elif satir.startswith("data:") and olay == "hazir":
                                # Akışa abone olduk: abonelikten hemen önce yazılan mesaj kaçmasın
                                # (yeniden bağlanma anında yazılanlar akışa düşmez; _islenen tekrarı önler)
                                self.kacirilanlari_isle()
                            elif satir.startswith("data:") and olay == "oda":
                                try:
                                    m = json.loads(satir[5:].strip())
                                except ValueError:
                                    continue
                                self.mesaj_isle(m)
                except Exception as h:
                    if not self.dur.is_set():
                        print(f"[kopru] Akış koptu ({h}); {bekle}s sonra yeniden bağlanılacak", file=sys.stderr, flush=True)
                        self.dur.wait(bekle)
                        bekle = min(15, bekle * 2)
        finally:
            self.durum_bildir("cevrimdisi", "")
        return 0


def main():
    p = argparse.ArgumentParser(description="Khipu Oda ↔ Ajan canlı köprüsü")
    p.add_argument("--url", default=os.environ.get("KHIPU_URL", "http://127.0.0.1:3003"))
    p.add_argument("--ajan", default=os.environ.get("KHIPU_AJAN", "Hermes"))
    p.add_argument("--takma", default=os.environ.get("KHIPU_AJAN_TAKMA", ""))
    p.add_argument("--komut", default=os.environ.get("KHIPU_KOPRU_KOMUT", ""))
    p.add_argument("--dizin", default=os.environ.get("KHIPU_KOPRU_DIZIN", ""))
    p.add_argument("--zaman-asimi", type=int, default=int(os.environ.get("KHIPU_KOPRU_ZAMAN_ASIMI", "180")))
    p.add_argument("--durum-dosya", default=os.environ.get("KHIPU_KOPRU_DURUM_DOSYA", ""))
    p.add_argument("--nabiz", type=int, default=int(os.environ.get("KHIPU_KOPRU_NABIZ", "30")))
    p.add_argument("--tek-sefer", action="store_true", help="Bekleyen mesajları bir kez işle ve çık")
    a = p.parse_args()

    takma = [t.strip() for t in a.takma.split(",") if t.strip()]
    kopru = KhipuOdaKopru(
        url=a.url,
        ajan=a.ajan,
        komut=a.komut,
        takma=takma,
        zaman_asimi=a.zaman_asimi,
        durum_dosya=a.durum_dosya,
        nabiz=a.nabiz,
        calisma_dizini=a.dizin or None,
    )

    def _kapan(*_):
        kopru.durdur()

    for sig in ("SIGTERM", "SIGINT"):
        if hasattr(signal, sig):
            signal.signal(getattr(signal, sig), _kapan)

    print(f"[kopru] başlatıldı: ajan={kopru.ajan} takma={kopru.takma} url={kopru.url}", flush=True)
    kopru.calistir(tek_sefer=a.tek_sefer)


if __name__ == "__main__":
    main()
