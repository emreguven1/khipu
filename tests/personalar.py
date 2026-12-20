#!/usr/bin/env python3
"""Khipu persona testleri: sentetik kullanıcılar gerçek arayüzü Playwright ile kullanır.

Her persona kendi geçici sunucusunu (boş veri dizini, boş port) açar, işini yapar,
konsol hatalarını, başarısız istekleri, üst üste binen düğmeleri ve taşan içeriği toplar.

    python tests/personalar.py                 # hepsi
    python tests/personalar.py -p klavye,kaos  # yalnız bunlar
    python tests/personalar.py --goster        # tarayıcıyı görerek

Gerekenler: Python 3.10+, `pip install playwright`, `python -m playwright install chromium`.
Ekran görüntüleri ve sunucu günlüğü --cikti dizinine yazılır (varsayılan: geçici dizin).
"""
import argparse
import atexit
import datetime
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KISILER = "Ali,Ayşe,Can"


# ---------------------------------------------------------------- sunucu

def bos_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Sunucu:
    acik = set()   # yarıda kesilen çalıştırmada açık sunucu kalmasın

    def __init__(self, cikti, ad, ek_env=None):
        self.port = bos_port()
        self.veri = tempfile.mkdtemp(prefix=f"khipu-{ad}-")
        self.gunluk_yolu = os.path.join(cikti, f"sunucu-{ad}.log")
        self.gunluk = open(self.gunluk_yolu, "a", encoding="utf-8")
        self.p = None
        self.ek_env = dict(ek_env or {})
        self.url = f"http://127.0.0.1:{self.port}/"

    def baslat(self):
        env = dict(os.environ, PANO_VERI=self.veri, PANO_PORT=str(self.port), PANO_ADRES="127.0.0.1",
                   PYTHONUTF8="1", KHIPU_KISILER=KISILER, KHIPU_EKIP="DENEME", TELEGRAM_CHAT_ID="", **self.ek_env)
        ek = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
        self.p = subprocess.Popen([sys.executable, "-u", os.path.join(KOK, "app.py")], cwd=KOK, env=env,
                                  stdout=self.gunluk, stderr=subprocess.STDOUT, **ek)
        Sunucu.acik.add(self.p)
        son = time.time() + 15
        while time.time() < son:
            try:
                self.api("saglik")
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("sunucu açılmadı")

    def durdur(self):
        """Nazikçe durdurur (docker stop gibi); kapanmazsa öldürür."""
        if self.p:
            import signal
            try:
                self.p.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGTERM)
                self.p.wait(5)
            except (subprocess.TimeoutExpired, OSError):
                self.p.kill()
                self.p.wait(5)
            Sunucu.acik.discard(self.p)
            self.p = None

    def kapat(self):
        self.durdur()
        self.gunluk.close()
        shutil.rmtree(self.veri, ignore_errors=True)

    def hatalar(self):
        """Sunucu günlüğündeki her Traceback'in son satırı (hata adı ve mesajı)."""
        with open(self.gunluk_yolu, encoding="utf-8", errors="replace") as f:
            satirlar = f.read().splitlines()
        sonuc = []
        for i, sat in enumerate(satirlar):
            if sat.startswith("Traceback"):
                j = i + 1
                while j < len(satirlar) and (satirlar[j].startswith(" ") or not satirlar[j].strip()):
                    j += 1
                if j < len(satirlar):
                    sonuc.append(satirlar[j])
        return sonuc

    def api(self, yol, govde=None, ham=None, yontem=None, basliklar=None, sure=5):
        veri = ham if ham is not None else (json.dumps(govde).encode() if govde is not None else None)
        r = urllib.request.Request(self.url + yol, data=veri, method=yontem or ("POST" if veri is not None else "GET"),
                                   headers=basliklar or ({"Content-Type": "application/json"} if govde is not None else {}))
        try:
            with urllib.request.urlopen(r, timeout=sure) as c:
                b = c.read()
                kod, tur, hdr = c.status, c.headers.get("Content-Type", ""), dict(c.headers)
        except urllib.error.HTTPError as h:
            b, kod, tur, hdr = h.read(), h.code, h.headers.get("Content-Type", ""), dict(h.headers)
        icerik = json.loads(b) if "json" in tur else (b.decode("utf-8", "replace") if "text" in tur else b)
        return kod, icerik, hdr

    def islem(self, **o):
        return self.api("api/islem", o)

    def durum(self):
        return self.api("api/durum")[1]

    def sutun_id(self, tahta, ad):
        return next(s["id"] for s in self.durum()["tahtalar"][tahta]["sutunlar"] if s["ad"] == ad)


# ---------------------------------------------------------------- sayfada denetimler

DUZEN_JS = r"""
() => {
  const sonuc = {ortusme: [], kesik: [], tasma: [], kucukYazi: [], kucukHedef: []};
  const ad = e => (e.className && e.className.baseVal === undefined ? "." + String(e.className).trim().split(/\s+/).join(".") : e.tagName)
    + (e.textContent ? " '" + e.textContent.trim().slice(0, 24) + "'" : "");
  const gorunur = e => { const s = getComputedStyle(e); return s.visibility !== "hidden" && s.display !== "none" && e.getClientRects().length; };
  // elemanın görünen dikdörtgeni: kaydırma/kesme yapan atalarla kesişim
  const gorunen = e => {
    let r = e.getBoundingClientRect(), x1 = r.left, y1 = r.top, x2 = r.right, y2 = r.bottom;
    for (let a = e.parentElement; a; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.overflow !== "visible" || s.overflowX !== "visible" || s.overflowY !== "visible") {
        const q = a.getBoundingClientRect();
        x1 = Math.max(x1, q.left); y1 = Math.max(y1, q.top); x2 = Math.min(x2, q.right); y2 = Math.min(y2, q.bottom);
      }
    }
    x1 = Math.max(x1, 0); y1 = Math.max(y1, 0); x2 = Math.min(x2, innerWidth); y2 = Math.min(y2, innerHeight);
    return x2 > x1 + 1 && y2 > y1 + 1 ? {x1, y1, x2, y2} : null;
  };
  // 1) tıklanabilir şeyin üstünü başka bir şey kapatıyor mu
  for (const e of document.querySelectorAll("header button, .arac-bar button, #kota-pop button, #ajan-pop button, #tahta button, #tahta a, #tahta input, #oda-ekran button, aside button")) {
    if (!gorunur(e)) continue;
    const g = gorunen(e); if (!g) continue;
    const x = (g.x1 + g.x2) / 2, y = (g.y1 + g.y2) / 2;
    const ust = document.elementFromPoint(x, y);
    if (ust && ust !== e && !e.contains(ust) && !ust.contains(e) && !ust.closest("#bildirim"))
      sonuc.ortusme.push(ad(e) + " <- " + ad(ust));
  }
  // 2) kesilen içerik: overflow hidden olup içi taşan liste / kutu
  for (const e of document.querySelectorAll("#tahta .liste, #tahta .dliste, #tahta .dcipler, #serit")) {
    const s = getComputedStyle(e);
    if (e.scrollHeight > e.clientHeight + 2 && !["auto", "scroll"].includes(s.overflowY) && e.children.length)
      sonuc.kesik.push(ad(e).slice(0, 40) + ` (${e.scrollHeight}>${e.clientHeight})`);
  }
  // 3) kart üst alandan alttaki kutulara ya da yazma kutusuna taşıyor mu
  for (const k of document.querySelectorAll("#tahta .ust .kart")) {
    const g = gorunen(k); if (!g) continue;
    const sut = k.closest(".sutun"), ekle = sut && sut.querySelector(".ekle-satir"), alt = document.querySelector("#tahta .alt");
    for (const hedef of [ekle, alt]) {
      if (!hedef) continue;
      const q = hedef.getBoundingClientRect();
      if (g.y2 > q.top + 2 && g.y1 < q.bottom && g.x2 > q.left && g.x1 < q.right) { sonuc.tasma.push(ad(k) + " -> " + ad(hedef).slice(0, 20)); break; }
    }
  }
  // 4) okunmayacak kadar küçük yazı / dokunulamayacak kadar küçük hedef
  for (const e of document.querySelectorAll("#tahta .kart .m, #tahta .dosya .acik, #tahta .baslik .ad")) {
    if (!gorunur(e) || !gorunen(e)) continue;
    const h = parseFloat(getComputedStyle(e).fontSize) * (e.getBoundingClientRect().height / e.offsetHeight || 1);
    if (h < 9) sonuc.kucukYazi.push(ad(e).slice(0, 30) + " " + h.toFixed(1) + "px");
  }
  for (const e of document.querySelectorAll("#tahta button, #oda-ekran button, header button, .arac-bar button, #kota-pop button, #ajan-pop button")) {
    if (!gorunur(e) || !gorunen(e)) continue;
    const r = e.getBoundingClientRect();
    if (Math.min(r.width, r.height) < 19.5) sonuc.kucukHedef.push(ad(e).slice(0, 24) + ` ${r.width.toFixed(0)}x${r.height.toFixed(0)}`);
  }
  sonuc.yatayTasma = document.documentElement.scrollWidth > innerWidth + 1;
  return sonuc;
}
"""


class Persona:
    ad = "?"
    baslik = "?"
    sunucu_env = {}

    def __init__(self, pw, tarayici, cikti, goster):
        self.pw, self.tarayici, self.cikti, self.goster = pw, tarayici, cikti, goster
        self.basarisiz, self.ux, self.notlar = [], [], []
        self.sunucu = Sunucu(cikti, self.ad, ek_env=self.sunucu_env)
        self.sayfalar = []
        self.yanitlar = []      # prompt/confirm sırası: (tür, değer)
        self.dialoglar = []

    # --- kayıt
    def kontrol(self, kosul, mesaj):
        if not kosul:
            self.basarisiz.append(mesaj)
        return kosul

    def gozlem(self, mesaj):
        if mesaj not in self.ux:
            self.ux.append(mesaj)

    def foto(self, sayfa, ad):
        # Ekran görüntüsü belge içindir, işlev testi değil. Playwright web yazı tiplerinin (Google Fonts)
        # yüklenmesini bekler; ağ yavaşsa 5 sn varsayılan süre dolup persona yanlışlıkla "kaldı" oluyordu.
        try:
            sayfa.screenshot(path=os.path.join(self.cikti, f"{self.ad}-{ad}.png"), timeout=20000, animations="disabled")
        except Exception as h:   # noqa: BLE001
            self.gozlem(f"ekran görüntüsü alınamadı ({ad}): {str(h).splitlines()[0][:120]}")

    # --- tarayıcı
    def sayfa(self, **ayar):
        ayar.setdefault("viewport", {"width": 1440, "height": 900})
        ctx = self.tarayici.new_context(accept_downloads=True, locale="tr-TR", **ayar)
        s = ctx.new_page()
        s.set_default_timeout(5000)
        ad = f"s{len(self.sayfalar) + 1}"
        s.on("console", lambda m: m.type == "error" and "status of 400" not in m.text and "net::ERR" not in m.text
             and "fonts.g" not in m.text and self.basarisiz.append(f"[{ad}] konsol hatası: {m.text[:200]}"))
        s.on("pageerror", lambda h: self.basarisiz.append(f"[{ad}] sayfa hatası: {h}"))
        s.on("response", lambda r: r.status >= 500 and self.basarisiz.append(f"[{ad}] {r.status} {r.url}"))
        s.on("requestfailed", lambda r: self._istek_hatasi(ad, r))
        s.on("dialog", self._dialog)
        s.goto(self.sunucu.url, wait_until="domcontentloaded", timeout=15000)
        s.wait_for_selector("#baglanti.canli", state="attached")
        s.wait_for_selector("#tahta .baslik, #tahta svg")
        self.sayfalar.append(s)
        return s

    def _istek_hatasi(self, ad, r):
        if "api/akis" in r.url or "fonts.g" in r.url or self.sunucu.p is None:
            return
        if r.failure and "ERR_ABORTED" in r.failure and "?indir=1" in r.url:
            return   # indirme isteği tarayıcıda "iptal" görünür; indirme ayrıca denetlenir
        self.basarisiz.append(f"[{ad}] istek düştü: {r.url} {r.failure}")

    def _dialog(self, d):
        self.dialoglar.append((d.type, d.message))
        if d.type == "alert":
            self.basarisiz.append(f"beklenmeyen alert: {d.message!r}")
            return d.dismiss()
        if self.yanitlar:
            tur, deger = self.yanitlar.pop(0)
            if deger is None:
                return d.dismiss()
            return d.accept(deger) if d.type == "prompt" else d.accept()
        return d.dismiss()

    def duzen(self, sayfa, nerede, beklenen_ortusme=()):
        """Üst üste binme, kesilen içerik, taşma, küçük yazı."""
        r = sayfa.evaluate(DUZEN_JS)
        for o in r["ortusme"]:
            if not any(b in o for b in beklenen_ortusme):
                self.basarisiz.append(f"{nerede}: düğme kapanmış: {o}")
        for k in r["kesik"]:
            self.basarisiz.append(f"{nerede}: içerik kesiliyor, görülemiyor: {k}")
        for k in r["tasma"]:
            self.basarisiz.append(f"{nerede}: kart başka alana taşıyor: {k}")
        if r["kucukYazi"]:
            self.gozlem(f"{nerede}: yazı çok küçük ({len(r['kucukYazi'])} öğe, ör. {r['kucukYazi'][0]})")
        if r["kucukHedef"] and sayfa.evaluate("matchMedia('(hover: none)').matches"):
            self.gozlem(f"{nerede}: dokunma hedefi küçük ({len(r['kucukHedef'])} öğe, ör. {r['kucukHedef'][0]})")
        if r["yatayTasma"]:
            self.gozlem(f"{nerede}: sayfa yana taşıyor")
        return r

    def bildirim(self, sayfa, icerir, sure=4000):
        """Bildirimde bu yazı (ya da '|' ile ayrılmış seçeneklerden biri) göründü mü."""
        try:
            sayfa.wait_for_function("t => { const b = document.querySelector('#bildirim'), m = b.textContent.toLocaleLowerCase('tr');"
                                    " return b.classList.contains('goster') && t.split('|').some(x => m.includes(x)) }",
                                    arg=icerir.lower(), timeout=sure)
            return True
        except Exception:
            return False

    def bekle(self, kosul, sure=4.0, aralik=0.1):
        son = time.time() + sure
        while time.time() < son:
            try:
                if kosul():
                    return True
            except Exception:
                pass
            time.sleep(aralik)
        return False

    # --- kart yardımcıları
    def kartlar(self, tahta="gorev"):
        return self.sunucu.durum()["tahtalar"][tahta]["kartlar"]

    def kart_bul(self, metin, tahta="gorev"):
        return next((k for k in self.kartlar(tahta) if metin in k["metin"]), None)

    def sutun_kutusu(self, sayfa, i):
        return sayfa.locator("#tahta .ust .sutun").nth(i)

    def yaz(self, sayfa, sutun_no, metin):
        self.sutun_kutusu(sayfa, sutun_no).locator(".ekle").click()
        sayfa.keyboard.type(metin)
        sayfa.keyboard.press("Enter")

    def kutu(self, loc):
        """bounding_box; tahta canlı yeniden çizilirken eleman bir an kopabilir, yeniden dener."""
        for _ in range(30):
            try:
                b = loc.bounding_box(timeout=2000)
                if b:
                    return b
            except Exception:
                pass
            time.sleep(0.1)
        raise RuntimeError(f"eleman bulunamadı: {loc}")

    def insan_tik(self, sayfa, loc, basili=0.12):
        """İnsan gibi tıklama: basma ile bırakma arasında ~120 ms geçer."""
        k = self.kutu(loc)
        sayfa.mouse.move(k["x"] + k["width"] / 2, k["y"] + k["height"] / 2)
        sayfa.mouse.down()
        time.sleep(basili)
        sayfa.mouse.up()

    def gorunur_yap(self, loc):
        for _ in range(20):
            try:
                return loc.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                time.sleep(0.1)
        loc.scroll_into_view_if_needed()

    def surukle(self, sayfa, kaynak, hedef, adim=12, hedef_konum=None):
        a = self.kutu(kaynak)
        b = self.kutu(hedef)
        sayfa.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
        sayfa.mouse.down()
        hx, hy = (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2) if not hedef_konum else (b["x"] + hedef_konum[0], b["y"] + hedef_konum[1])
        sayfa.mouse.move(hx, hy, steps=adim)
        sayfa.mouse.up()

    # --- çalıştır
    def calistir(self):
        t0 = time.time()
        try:
            self.sunucu.baslat()
            self.senaryo()
        except Exception as h:
            self.basarisiz.append(f"persona yarıda kaldı: {type(h).__name__}: {str(h).splitlines()[0][:300]}")
            self.notlar.append("".join(traceback.format_list(
                [c for c in traceback.extract_tb(sys.exc_info()[2]) if c.filename == __file__])).rstrip())
            for s in self.sayfalar:
                try:
                    self.foto(s, "hata")
                except Exception:
                    pass
        finally:
            for b in self.sunucu.hatalar():
                self.basarisiz.append("sunucu hatası: " + b[:200])
            for s in self.sayfalar:
                try:
                    s.context.close()
                except Exception:
                    pass
            self.sunucu.kapat()
        self.sure = time.time() - t0

    def senaryo(self):
        raise NotImplementedError


# ---------------------------------------------------------------- (a) ilk kez gelen fare kullanıcısı

class IlkKez(Persona):
    ad = "ilk-kez"
    baslik = "İlk kez gelen, her şeye tıklayan fare kullanıcısı"

    def senaryo(self):
        s = self.sayfa()
        self.foto(s, "01-bos")
        self.duzen(s, "boş tahta")
        for i, ad in enumerate(["Ortak hedefler", "Dosyalar", "Karalama", "Kim ne yapıyor"]):
            s.locator("#sekmeler .sekme", has_text=ad).click()
            self.kontrol(s.locator("#sekmeler .sekme.on", has_text=ad).count() == 1, f"sekme açılmadı: {ad}")
            self.duzen(s, f"sekme {ad}")
            self.foto(s, f"02-sekme-{i}")

        # sütunun boş yerine tıkla, yaz, Enter
        for i, m in enumerate(["Sunum taslağı", "Bütçe tablosu", "Müşteri araması", "Ofis düzeni"]):
            self.sutun_kutusu(s, i).click(position={"x": 80, "y": 250})
            self.kontrol(s.evaluate("() => document.activeElement.classList.contains('ekle')"), "sütunun boş yerine tıklayınca yazma kutusu açılmadı")
            s.keyboard.type(m)
            s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: len(self.kartlar()) == 4), "4 kart eklenemedi")
        self.kontrol(self.bekle(lambda: s.locator("#tahta .kart").count() == 4), "kartlar ekranda yok")

        # tek tık = üstünü çiz, tekrar tık = geri
        k = s.locator("#tahta .kart", has_text="Sunum taslağı")
        k.click()
        self.kontrol(self.bekle(lambda: self.kart_bul("Sunum")["cizili"]), "tık üstünü çizmedi")
        s.locator("#tahta .kart.cizili", has_text="Sunum taslağı").wait_for()
        k.click()
        self.kontrol(self.bekle(lambda: not self.kart_bul("Sunum")["cizili"]), "ikinci tık çizgiyi kaldırmadı")

        # çift tık = düzenle
        s.locator("#tahta .kart", has_text="Bütçe tablosu").dblclick()
        inp = s.locator("#tahta .kart input")
        self.kontrol(inp.count() == 1, "çift tık düzenleme açmadı")
        inp.fill("Bütçe tablosu v2")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: self.kart_bul("Bütçe tablosu v2")), "düzenleme kaydolmadı")
        self.kontrol(not self.kart_bul("Sunum")["cizili"], "çift tık kartı çizdi (tek tık da sayıldı)")

        # sağ tık = renk
        s.locator("#tahta .kart", has_text="Müşteri").click(button="right")
        self.kontrol(self.bekle(lambda: self.kart_bul("Müşteri")["renk"] == "yesil"), "sağ tık rengi değiştirmedi")

        # sürükle: başka sütuna, sonra Askıda / Bitti / Vazgeçtik
        self.surukle(s, s.locator("#tahta .kart", has_text="Ofis düzeni"), self.sutun_kutusu(s, 0))
        ali = self.sunucu.sutun_id("gorev", "Ali")
        self.kontrol(self.bekle(lambda: self.kart_bul("Ofis")["sutun"] == ali), "kart Ali sütununa taşınmadı")
        for bolge, metin, sahip in (("askida", "Ofis düzeni", "Ali"), ("bitti", "Sunum taslağı", "Ali"), ("vazgectik", "Müşteri", "Can")):
            s.locator("#tahta .kart", has_text=metin).wait_for()
            self.surukle(s, s.locator("#tahta .kart", has_text=metin), s.locator(f"#tahta .b-{bolge}"))
            self.kontrol(self.bekle(lambda: self.kart_bul(metin)["sutun"] == bolge), f"kart {bolge} kutusuna gitmedi")
            self.kontrol(self.bekle(lambda: s.locator(f"#tahta .b-{bolge} .kart", has_text=metin).locator(".sahip", has_text=f"· {sahip}").count() == 1),
                         f"{bolge} kutusunda · {sahip} görünmüyor")
        self.foto(s, "03-kartlar")

        # × sil, Geri al düğmesi geri getirir ve ne geldiğini söyler
        s.locator("#tahta .kart", has_text="Bütçe").locator(".x").click()
        self.kontrol(self.bekle(lambda: not self.kart_bul("Bütçe")), "× kartı silmedi")
        s.locator("#geri").click()
        self.kontrol(self.bekle(lambda: self.kart_bul("Bütçe")), "Geri al kartı getirmedi")
        if not self.bildirim(s, "Bütçe"):
            self.basarisiz.append("Geri al ne geri geldiğini söylemiyor")

        # yeni sütun ekle, sonra onu sil (bilinen hata: + sütun düğmesi ×'in üstündeydi)
        self.yanitlar.append(("prompt", "Deneme"))
        s.locator("button", has_text="+ sütun").first.click()
        self.kontrol(self.bekle(lambda: any(x["ad"] == "Deneme" for x in self.sunucu.durum()["tahtalar"]["gorev"]["sutunlar"])), "sütun eklenmedi")
        s.locator("#tahta .baslik .ad", has_text="Deneme").wait_for()
        self.duzen(s, "sütun eklendikten sonra")
        bas = s.locator("#tahta .sutun", has_text="Deneme").locator(".baslik")
        bas.hover()
        sil = bas.locator(".sil")
        self.kontrol(sil.count() == 1 and sil.is_visible(), "boş sütunda × görünmüyor")
        self.yanitlar.append(("confirm", True))
        try:
            sil.click(timeout=2000)
        except Exception as h:
            self.basarisiz.append(f"yeni sütunun × düğmesine tıklanamıyor: {str(h).splitlines()[0][:120]}")
        self.kontrol(self.bekle(lambda: not any(x["ad"] == "Deneme" for x in self.sunucu.durum()["tahtalar"]["gorev"]["sutunlar"])),
                     "eklenen sütun silinemedi (bilinen hata)")

        # dolu sütunu silmeye çalış: anlaşılır mesaj
        bas = s.locator("#tahta .sutun", has_text="Bütçe").locator(".baslik")
        bas.hover()
        if bas.locator(".sil").count():
            bas.locator(".sil").click()
            self.kontrol(self.bildirim(s, "kart|taşı"), "dolu sütun silinirken anlaşılır mesaj yok")
        else:
            self.gozlem("dolu sütunda × hiç yok: neden silinemediği anlaşılmıyor")

        # sütun adını değiştir (çift tık)
        self.yanitlar.append(("prompt", "Ali Veli"))
        s.locator("#tahta .baslik .ad", has_text="Ali").dblclick()
        self.kontrol(self.bekle(lambda: any(x["ad"] == "Ali Veli" for x in self.sunucu.durum()["tahtalar"]["gorev"]["sutunlar"])), "sütun adı değişmedi")

        # eski çizim araçları (Kalem, Ok, Yazı, Silgi) kartlı sekmelerde fareyle çalışmaya devam ediyor
        s.keyboard.press("Escape")   # başlığa tıklamak yazma kutusunu açar; önce çık
        cizim = lambda: self.sunucu.durum()["tahtalar"]["gorev"]["cizimler"]
        tb = s.locator("#tahta").bounding_box()
        for arac in ("Kalem", "Ok"):
            s.locator(f"#araclar .arac[title^='{arac}']").click()
            self.kontrol(s.locator(f"#araclar .arac.on[title^='{arac}']").count() == 1, f"{arac} düğmesi seçilmedi")
            s.mouse.move(tb["x"] + 300, tb["y"] + 150)
            s.mouse.down()
            s.mouse.move(tb["x"] + 500, tb["y"] + 210, steps=8)
            s.mouse.up()
        s.locator("#araclar .arac[title^='Yazı']").click()
        s.mouse.click(tb["x"] + 600, tb["y"] + 300)
        s.keyboard.type("not")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: len(cizim()) == 3), "kartlı sekmede kalem, ok ve yazı kaydolmadı")
        s.locator("#araclar .arac[title^='Silgi']").click()
        s.mouse.move(tb["x"] + 400, tb["y"] + 120)   # kalem çizgisinin üstünden geç
        s.mouse.down()
        s.mouse.move(tb["x"] + 400, tb["y"] + 240, steps=12)
        s.mouse.up()
        self.kontrol(self.bekle(lambda: len(cizim()) < 3), "Silgi çizgiyi silmedi")
        self.foto(s, "04-cizim")

        # karalama: kendi araç çubuğu olan sonsuz tuval; eski araçlar orada gizli
        s.locator("#araclar .arac[title^='Kart']").click()
        s.keyboard.press("4")
        self.kontrol(s.locator("#sekmeler .sekme.on", has_text="Karalama").count() == 1, "Esc + 4 Karalama'yı açmadı")
        self.kontrol(s.locator("#tuval.on").count() == 1, "Karalama'da tuval açılmadı")
        self.kontrol(not s.locator("#cizim-araclari").is_visible(), "Karalama'da eski çizim araçları da görünüyor")
        s.locator(".tv-arac .tv-d[title^='Yapışkan not']").click()
        kb = self.kutu(s.locator("#tuval"))
        s.mouse.click(kb["x"] + kb["width"] / 2, kb["y"] + kb["height"] / 2)
        s.locator(".tv-ed").wait_for()
        s.keyboard.type("İlk not")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: any(n["metin"] == "İlk not" for n in self.sunucu.durum()["tahtalar"]["karalama"]["nesneler"])),
                     "karalamada yapışkan not kaydolmadı")
        self.foto(s, "05-karalama")
        s.keyboard.press("1")
        self.kontrol(s.locator("#cizim-araclari").is_visible(), "Karalama'dan dönünce eski çizim araçları görünmüyor")
        self.kontrol(s.locator("#araclar .arac.on[title^='Kart']").count() == 1, "Karalama'ya gidip gelince seçili araç değişti")
        s.keyboard.press("1")
        self.duzen(s, "son hal")
        self.foto(s, "06-son")


# ---------------------------------------------------------------- (b) yalnız klavye

class Klavye(Persona):
    ad = "klavye"
    baslik = "Yalnız klavye kullanan"

    def odakta(self, s):
        return s.evaluate("() => { const e = document.activeElement; return e ? (e.className || e.tagName) + '|' + (e.dataset.id || e.dataset.sutun || '') : '' }")

    def senaryo(self):
        s = self.sayfa()
        s.locator("body").click(position={"x": 5, "y": 300})   # sayfaya odak; sonrası yalnız klavye
        for tus, tahta in (("2", "Ortak hedefler"), ("3", "Dosyalar"), ("4", "Karalama"), ("1", "Kim ne yapıyor")):
            s.keyboard.press(tus)
            self.kontrol(s.locator("#sekmeler .sekme.on", has_text=tahta).count() == 1, f"{tus} tuşu {tahta} sekmesini açmadı")

        s.keyboard.press("n")
        self.kontrol("ekle" in self.odakta(s), "N yeni not kutusuna götürmedi")
        s.keyboard.type("Klavye notu bir")
        s.keyboard.press("Enter")
        s.keyboard.type("Klavye notu iki")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: len(self.kartlar()) == 2), "Enter ile kart eklenmedi")
        s.keyboard.press("Tab")
        s.keyboard.type("Klavye notu üç")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: len(self.kartlar()) == 3), "Tab ile sonraki sütuna geçip yazılamadı")

        s.keyboard.press("Escape")
        self.kontrol("ekle" not in self.odakta(s), "Esc yazma kutusundan çıkarmadı")
        s.keyboard.press("2")
        self.kontrol(s.locator("#sekmeler .sekme.on", has_text="Ortak hedefler").count() == 1, "Esc sonrası kısayol çalışmıyor")
        s.keyboard.press("1")

        # Tab ile karta ulaş
        bulundu = False
        for _ in range(40):
            s.keyboard.press("Tab")
            if self.odakta(s).startswith("kart"):
                bulundu = True
                break
        if not self.kontrol(bulundu, "Tab ile karta ulaşılamıyor (kart klavyeyle seçilemiyor)"):
            return
        stil = s.evaluate("() => { const c = getComputedStyle(document.activeElement); return c.outlineStyle + ' ' + c.outlineWidth }")
        self.kontrol(not stil.startswith("none"), f"odaktaki kart görünmüyor (outline {stil})")
        kid = self.odakta(s).split("|")[1]
        k = lambda: next((x for x in self.kartlar() if x["id"] == kid), None)

        s.keyboard.press("Space")
        self.kontrol(self.bekle(lambda: k()["cizili"]), "Boşluk kartın üstünü çizmedi")
        self.kontrol(self.bekle(lambda: self.odakta(s).endswith(kid)), "işlemden sonra odak karttan düştü")
        s.keyboard.press("Space")
        self.bekle(lambda: not k()["cizili"])

        s.keyboard.press("Enter")
        self.kontrol(s.locator("#tahta .kart input").count() == 1, "Enter düzenleme açmadı")
        s.keyboard.press("Control+a")
        s.keyboard.type("Klavyeyle düzenlendi")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: k()["metin"] == "Klavyeyle düzenlendi"), "klavyeyle düzenleme kaydolmadı")
        self.kontrol(self.bekle(lambda: self.odakta(s).endswith(kid)), "düzenlemeden sonra odak karta dönmedi")

        once = k()["sutun"]
        s.keyboard.press("ArrowRight")
        self.kontrol(self.bekle(lambda: k()["sutun"] != once), "→ kartı yan sütuna taşımadı")
        s.keyboard.press("ArrowLeft")
        self.kontrol(self.bekle(lambda: k()["sutun"] == once), "← kartı geri taşımadı")

        s.keyboard.press("r")
        self.kontrol(self.bekle(lambda: k()["renk"] != "sari"), "R rengi değiştirmedi")

        s.keyboard.press("Delete")
        self.kontrol(self.bekle(lambda: k() is None), "Delete kartı silmedi")
        s.keyboard.press("Control+z")
        self.kontrol(self.bekle(lambda: k() is not None), "Ctrl+Z kartı geri getirmedi")

        # kartlı sekmede eski çizim araçları: K L O Y S
        eski = lambda: s.locator("#araclar .arac.on").get_attribute("title") or ""
        for tus, arac in (("l", "Kalem"), ("o", "Ok"), ("y", "Yazı"), ("s", "Silgi"), ("k", "Kart")):
            s.keyboard.press(tus)
            self.kontrol(arac in eski(), f"{tus.upper()} {arac} aracını seçmedi (kartlı sekme)")
        # karalama tuvalinin kendi araçları: V H N R Y O L S F
        tuval = lambda: s.locator(".tv-arac .tv-d.on").get_attribute("title") or ""
        s.keyboard.press("4")
        for tus, arac in (("l", "Kalem"), ("o", "Bağ"), ("y", "Yazı"), ("s", "Silgi"), ("n", "Yapışkan not"),
                          ("r", "Şekil"), ("f", "Çerçeve"), ("h", "El"), ("v", "Seç")):
            s.keyboard.press(tus)
            self.kontrol(self.bekle(lambda: tuval().startswith(arac), 2), f"{tus.upper()} {arac} aracını seçmedi (karalama)")
        self.kontrol(s.locator("#sekmeler .sekme.on", has_text="Karalama").count() == 1, "karalama kısayolu sekmeyi değiştirdi")
        # kısayollar sekmeler arasında sızmıyor
        s.keyboard.press("1")
        self.kontrol(s.locator("#sekmeler .sekme.on", has_text="Kim ne yapıyor").count() == 1, "karalamada 1 tuşu sekme değiştirmedi")
        self.kontrol("Kart" in eski(), "karalama tuşları kartlı sekmenin aracını değiştirdi")
        for tus in ("f", "h", "v"):   # yalnız karalamada anlamlı
            s.keyboard.press(tus)
        self.kontrol("Kart" in eski(), "F/H/V kartlı sekmede aracı değiştirdi")
        s.keyboard.press("4")
        self.kontrol(self.bekle(lambda: tuval().startswith("Seç"), 2), "kartlı sekmede basılan tuşlar karalamanın aracını değiştirdi")
        s.keyboard.press("1")
        # yazarken kısayol çalışmaz
        s.keyboard.press("n")
        s.keyboard.type("klosyfr24")
        self.kontrol(s.locator("#sekmeler .sekme.on", has_text="Kim ne yapıyor").count() == 1 and "Kart" in eski(),
                     "yazı kutusuna yazarken kısayol çalıştı")
        self.kontrol(s.evaluate("() => document.activeElement.value") == "klosyfr24", "yazı kutusuna yazılan eksik")
        s.keyboard.press("Control+a")
        s.keyboard.press("Delete")
        s.keyboard.press("Escape")
        # dosyalar: Tab ile açıklamaya ulaşılıp Enter ile düzenlenebiliyor mu
        self.sunucu.api("api/dosya?ad=not.txt&kim=Ali", ham=b"merhaba", basliklar={"Content-Type": "application/octet-stream"})
        s.keyboard.press("3")
        s.locator("#tahta .dosya").wait_for()
        ok = False
        for _ in range(30):
            s.keyboard.press("Tab")
            if self.odakta(s).startswith("dosya") or "acik" in self.odakta(s):
                ok = True
                break
        if self.kontrol(ok, "Tab ile dosyaya ulaşılamıyor"):
            s.keyboard.press("Enter")
            if self.kontrol(s.locator("#tahta .acik-gir").count() == 1, "Enter dosya açıklamasını açmadı"):
                s.keyboard.type("Klavye açıklaması")
                s.keyboard.press("Enter")
                self.kontrol(self.bekle(lambda: self.sunucu.durum()["tahtalar"]["dosya"]["dosyalar"][0]["aciklama"] == "Klavye açıklaması"),
                             "açıklama kaydolmadı")
        self.foto(s, "son")


# ---------------------------------------------------------------- (c) telefon

class Telefon(Persona):
    ad = "telefon"
    baslik = "390px telefon, dokunmatik"

    def dokun(self, s, loc):
        """Parmakla dokunma; sürüklemelerle aynı CDP oturumundan (Playwright tap'i ile karışmasın)."""
        if not hasattr(self, "_cdp"):
            self._cdp = s.context.new_cdp_session(s)
        self.gorunur_yap(loc)
        time.sleep(0.4)   # kaydırma bitmeden dokunmak tarayıcıda "kaydırmayı durdur" sayılır, tıklama olmaz
        k = self.kutu(loc)
        x, y = k["x"] + k["width"] / 2, k["y"] + k["height"] / 2
        self._cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        self._cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    def dokun_surukle(self, s, a, b, bekle=0.0, yalniz_bitir=False):
        """Parmakla sürükleme (CDP dokunma olayları). bekle>0: parmak hedefte durur, bırakmaz."""
        if not hasattr(self, "_cdp"):
            self._cdp = s.context.new_cdp_session(s)
        cdp = self._cdp
        ax, ay = a["x"] + a["width"] / 2, a["y"] + a["height"] / 2
        bx, by = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        if not yalniz_bitir:
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": ax, "y": ay}]})
        for i in range(1, 13):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": ax + (bx - ax) * i / 12, "y": ay + (by - ay) * i / 12}]})
            time.sleep(0.02)
        if bekle:   # parmak kenarda bekler: küçük kıpırdamalar
            son = time.time() + bekle
            while time.time() < son:
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": bx + (time.time() * 10 % 2), "y": by}]})
                time.sleep(0.03)
            return
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    def senaryo(self):
        for i, m in enumerate(["Rapor yaz", "Toplantı notları", "Sunucu bakımı"]):
            self.sunucu.islem(tip="kart_ekle", tahta="gorev", sutun=self.sunucu.sutun_id("gorev", ["Ali", "Ayşe", "Can"][i]), metin=m)
        s = self.sayfa(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True)
        self.foto(s, "01-acilis")
        r = self.duzen(s, "telefon")
        self.kontrol(not r["kucukYazi"], f"telefonda kart yazısı okunmuyor: {r['kucukYazi'][:1]}")
        self.kontrol(not r["yatayTasma"], "telefonda sayfa yana taşıyor")
        s.locator("#sekmeler .sekme", has_text="Dosyalar").tap()
        self.kontrol(s.locator("#sekmeler .sekme.on", has_text="Dosyalar").count() == 1, "dokunarak sekme değişmedi")
        self.foto(s, "02-dosyalar")
        s.locator("#sekmeler .sekme", has_text="Kim ne").tap()

        # yaz: sütunun boş yerine dokun
        sut = s.locator("#tahta .ust .sutun").nth(3)
        self.gorunur_yap(sut)
        sut.locator(".ekle").tap()
        s.keyboard.type("Telefondan not")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: self.kart_bul("Telefondan")), "telefondan kart eklenemedi")

        # dokun = çiz
        k = s.locator("#tahta .kart", has_text="Rapor yaz")
        self.gorunur_yap(k)
        k.tap()
        self.kontrol(self.bekle(lambda: self.kart_bul("Rapor")["cizili"]), "dokunma kartı çizmedi")

        # parmakla sürükle: Ali -> Askıda
        s.evaluate("document.querySelector('#sahne').scrollLeft = 0")
        k = s.locator("#tahta .kart", has_text="Toplantı")
        self.dokun_surukle(s, self.kutu(k), self.kutu(s.locator("#tahta .b-askida")))
        self.kontrol(self.bekle(lambda: self.kart_bul("Toplantı")["sutun"] == "askida"), "parmakla sürükleme çalışmadı")
        # ekranın dışındaki sütuna sürükle: kenara gelince tahta kendiliğinden kaymalı
        k = s.locator("#tahta .kart", has_text="Telefondan")
        self.gorunur_yap(k)
        a = self.kutu(k)
        self.dokun_surukle(s, a, {"x": 2, "y": a["y"], "width": 4, "height": a["height"]}, bekle=1.2)
        sol = self.kutu(self.sutun_kutusu(s, 0))
        self.dokun_surukle(s, {"x": 2, "y": a["y"], "width": 4, "height": a["height"]}, sol, yalniz_bitir=True)
        self.kontrol(self.bekle(lambda: self.kart_bul("Telefondan")["sutun"] == self.sunucu.sutun_id("gorev", "Ali")),
                     "telefonda ekran dışındaki sütuna sürüklenemiyor (kenarda kendiliğinden kaymıyor)")

        # sütun ekle/sil telefonda da bulunabilmeli
        btn = s.locator("button", has_text="+ sütun").first
        self.kontrol(btn.count() and btn.is_visible(), "telefonda + sütun görünmüyor")
        self.yanitlar.append(("prompt", "Yedek"))
        self.dokun(s, btn)
        self.kontrol(self.bekle(lambda: any(x["ad"] == "Yedek" for x in self.sunucu.durum()["tahtalar"]["gorev"]["sutunlar"])),
                     f"telefonda + sütun ile sütun eklenemedi ({self.dialoglar[-1:]})")
        s.locator("#tahta .baslik .ad", has_text="Yedek").wait_for(timeout=3000)
        sil = s.locator("#tahta .sutun", has_text="Yedek").locator(".baslik .sil")
        self.kontrol(sil.count() and sil.is_visible(), "telefonda boş sütunun × düğmesi görünmüyor (hover yok)")
        if sil.count():
            self.yanitlar.append(("confirm", True))
            self.dokun(s, sil)
            self.kontrol(self.bekle(lambda: not any(x["ad"] == "Yedek" for x in self.sunucu.durum()["tahtalar"]["gorev"]["sutunlar"])),
                         "telefonda sütun silinemedi")

        # yatay kaydırma: tahtanın sağı (son sütun) görülebiliyor mu
        son = s.locator("#tahta .ust .sutun").last
        self.gorunur_yap(son)
        g = son.bounding_box()
        self.kontrol(g and g["x"] + g["width"] <= 391, "son sütuna kaydırılarak ulaşılamıyor")
        # tüm sekmeler görünüyor mu (yana taşıp kesilmesin)
        for sek in s.locator("#sekmeler .sekme").all():
            g = sek.bounding_box()
            self.kontrol(g and g["x"] >= 0 and g["x"] + g["width"] <= 391, f"telefonda sekme kesiliyor: {sek.inner_text()}")
        s.locator("aside").scroll_into_view_if_needed()
        self.foto(s, "03-serit")
        self.duzen(s, "telefon son")
        # bağlantı koparsa telefonda da görünmeli
        self.sunucu.durdur()
        try:
            s.wait_for_selector("#baglanti.kopuk", timeout=6000)
        except Exception:
            self.basarisiz.append("telefonda bağlantının koptuğu görünmüyor")
        self.foto(s, "04-kopuk")
        self.sunucu.baslat()
        s.wait_for_selector("#baglanti.canli", state="attached", timeout=10000)


# ---------------------------------------------------------------- (d) iki kişi aynı anda

class IkiKisi(Persona):
    ad = "iki-kisi"
    baslik = "İki kişi aynı anda (iki tarayıcı)"

    def senaryo(self):
        a, b = self.sayfa(), self.sayfa()
        self.yaz(a, 0, "Ali'nin işi")
        self.kontrol(self._gorur(b, "Ali'nin işi"), "B, A'nın kartını 2 sn içinde görmedi")
        self.yaz(b, 1, "Ayşe'nin işi")
        self.kontrol(self._gorur(a, "Ayşe'nin işi"), "A, B'nin kartını görmedi")

        # A yazarken B kart ekler: A'nın yarım yazısı kaybolmamalı
        self.sutun_kutusu(a, 2).locator(".ekle").click()
        a.keyboard.type("yarım kalan")
        self.yaz(b, 3, "B'den araya giren")
        self._gorur(a, "B'den araya giren")
        self.kontrol(self.sutun_kutusu(a, 2).locator(".ekle").input_value() == "yarım kalan", "başkası kart eklerken yazdığım silindi")
        self.kontrol(a.evaluate("() => document.activeElement.classList.contains('ekle')"), "başkası kart eklerken odağım kaçtı")
        a.keyboard.press("Enter")

        # aynı anda sürükleme (iç içe)
        ka, kb = a.locator("#tahta .kart", has_text="Ali'nin"), b.locator("#tahta .kart", has_text="Ayşe'nin")
        time.sleep(0.5)
        aa, bb = self.kutu(ka), self.kutu(kb)
        a.mouse.move(aa["x"] + 20, aa["y"] + 10); a.mouse.down()
        b.mouse.move(bb["x"] + 20, bb["y"] + 10); b.mouse.down()
        hedef_a = self.kutu(a.locator("#tahta .b-bitti"))
        hedef_b = self.kutu(b.locator("#tahta .b-askida"))
        a.mouse.move(hedef_a["x"] + 50, hedef_a["y"] + 60, steps=8)
        b.mouse.move(hedef_b["x"] + 50, hedef_b["y"] + 60, steps=8)
        a.mouse.up(); b.mouse.up()
        self.kontrol(self.bekle(lambda: self.kart_bul("Ali'nin")["sutun"] == "bitti" and self.kart_bul("Ayşe'nin")["sutun"] == "askida"),
                     "eşzamanlı sürüklemelerden biri kayboldu")

        # ikisi de aynı kartı düzenlerken: A düzenliyor, B siliyor
        self.yaz(a, 0, "Tartışmalı kart")
        self._gorur(b, "Tartışmalı kart")
        a.locator("#tahta .kart", has_text="Tartışmalı").dblclick()
        a.locator("#tahta .kart input").fill("A'nın düzeltmesi")
        b.locator("#tahta .kart", has_text="Tartışmalı").locator(".x").click()
        self.bekle(lambda: not self.kart_bul("Tartışmalı"))
        a.keyboard.press("Enter")
        self.kontrol(self.bildirim(a, "bulunamadı|silmiş"), "silinmiş kartı düzenleyene anlaşılır mesaj yok")
        try:
            a.wait_for_function("() => [...document.querySelectorAll('#tahta .ekle')].some(i => i.value === \"A'nın düzeltmesi\")", timeout=3000)
        except Exception:
            self.basarisiz.append("başkası kartı silince düzenlemede yazılan kayboldu")

        # ikisi aynı kartı farklı düzenliyor: son yazan kazanır, iki ekran aynı
        self.yaz(a, 1, "Ortak metin")
        self._gorur(b, "Ortak metin")
        a.locator("#tahta .kart", has_text="Ortak metin").dblclick()
        b.locator("#tahta .kart", has_text="Ortak metin").dblclick()
        a.locator("#tahta .kart input").fill("A yazdı")
        b.locator("#tahta .kart input").fill("B yazdı")
        a.keyboard.press("Enter")
        time.sleep(0.3)
        b.keyboard.press("Enter")
        time.sleep(1)
        ma = sorted(a.locator("#tahta .kart .m").all_inner_texts())
        mb = sorted(b.locator("#tahta .kart .m").all_inner_texts())
        self.kontrol(ma == mb, f"iki ekran farklı gösteriyor: {ma} / {mb}")

        # B durmadan değişiklik yaparken A'nın tıklamaları kaybolmamalı (her güncellemede düğmeler yeniden kuruluyordu)
        import threading
        dur = threading.Event()
        ortak = self.sunucu.sutun_id("gorev", "Ortak")

        def yagdir():
            i = 0
            while not dur.is_set():
                kod, j, _ = self.sunucu.islem(tip="kart_ekle", tahta="gorev", sutun=ortak, metin=f"Yağmur {i}")
                if kod == 200:
                    k = self.kart_bul(f"Yağmur {i}")
                    self.sunucu.islem(tip="kart_sil", tahta="gorev", id=k["id"])
                i += 1
                time.sleep(0.03)
        th = threading.Thread(target=yagdir, daemon=True)
        th.start()
        kayip = 0
        try:
            for i in range(12):
                hedef = ["Ortak hedefler", "Kim ne yapıyor"][i % 2]
                self.insan_tik(a, a.locator("#sekmeler .sekme", has_text=hedef))
                if not self.bekle(lambda: a.locator("#sekmeler .sekme.on", has_text=hedef).count() == 1, sure=1):
                    kayip += 1
            ali = self.sunucu.sutun_id("gorev", "Ali")
            for i in range(4):
                self.sunucu.islem(tip="kart_ekle", tahta="gorev", sutun=ali, metin=f"Silinecek {i}")
            for i in range(4):
                a.locator("#tahta .kart", has_text=f"Silinecek {i}").wait_for()
                self.insan_tik(a, a.locator("#tahta .kart", has_text=f"Silinecek {i}").locator(".x"))
                if not self.bekle(lambda: not self.kart_bul(f"Silinecek {i}"), sure=1.5):
                    kayip += 1
            for i in range(8):
                arac = ["Kalem", "Kart"][i % 2]
                self.insan_tik(a, a.locator(f"#araclar .arac[title^='{arac}']"))
                if not self.bekle(lambda: a.locator(f"#araclar .arac.on[title^='{arac}']").count() == 1, sure=1):
                    kayip += 1
        finally:
            dur.set()
            th.join(5)
        self.kontrol(kayip == 0, f"canlı güncellemeler sırasında {kayip}/24 tıklama kayboldu")
        a.locator("#sekmeler .sekme", has_text="Kim ne").click()

        # B sütun ekler, A anında görür ve silebilir
        self.yanitlar.append(("prompt", "Yeni ekip"))
        b.locator("button", has_text="+ sütun").first.click()
        a.locator("#tahta .baslik .ad", has_text="Yeni ekip").wait_for(timeout=3000)
        self.yanitlar.append(("confirm", True))
        bas = a.locator("#tahta .sutun", has_text="Yeni ekip").locator(".baslik")
        bas.hover()
        try:
            bas.locator(".sil").click(timeout=2000)
        except Exception:
            pass
        self.kontrol(self.bekle(lambda: not any(x["ad"] == "Yeni ekip" for x in self.sunucu.durum()["tahtalar"]["gorev"]["sutunlar"])),
                     "başkasının eklediği sütun silinemedi")
        self.foto(a, "a")
        self.foto(b, "b")

    def _gorur(self, s, metin):
        try:
            s.locator("#tahta .kart", has_text=metin).first.wait_for(timeout=2000)
            return True
        except Exception:
            return False


# ---------------------------------------------------------------- (e) dosyacı

class Dosyaci(Persona):
    ad = "dosyaci"
    baslik = "Dosya yükleyen, düzenleyen, taşıyan"

    def dosyalar(self):
        return self.sunucu.durum()["tahtalar"]["dosya"]["dosyalar"]

    def dosya(self, ad):
        return next((d for d in self.dosyalar() if d["ad"] == ad), None)

    def senaryo(self):
        s = self.sayfa()
        s.keyboard.press("3")
        s.locator("#tahta .dsutun").first.wait_for()
        self.duzen(s, "boş dosyalar")

        # + yükle ile tek dosya: açıklama kutusu kendiliğinden açılır
        ad1 = "Çalışma planı ğüşiöç İĞÜŞÖÇ.txt"
        with s.expect_file_chooser() as fc:
            s.locator("#tahta .dsutun").nth(0).locator(".yukle").click()
        fc.value.set_files([{"name": ad1, "mimeType": "text/plain", "buffer": "merhaba dünya\n".encode()}])
        self.kontrol(self.bekle(lambda: self.dosya(ad1)), "Türkçe adlı dosya yüklenmedi")
        try:
            s.locator("#tahta .acik-gir").wait_for(timeout=3000)
            s.keyboard.type("Haftalık plan")
            s.keyboard.press("Enter")
            self.kontrol(self.bekle(lambda: self.dosya(ad1)["aciklama"] == "Haftalık plan"), "açıklama kaydolmadı")
        except Exception:
            self.basarisiz.append("tek dosya yüklenince açıklama kutusu açılmadı")
        ali = self.sunucu.sutun_id("dosya", "Ali")
        self.kontrol(self.dosya(ad1)["sutun"] == ali, "dosya tıklanan sütuna gitmedi")

        # çoklu yükleme + boş dosya
        with s.expect_file_chooser() as fc:
            s.locator("#tahta .dsutun").nth(1).locator(".yukle").click()
        fc.value.set_files([{"name": "rapor özeti.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n%deneme\n"},
                            {"name": "görsel.png", "mimeType": "image/png", "buffer": b"\x89PNG\r\n\x1a\n" + b"0" * 100}])
        self.kontrol(self.bekle(lambda: self.dosya("rapor özeti.pdf") and self.dosya("görsel.png")), "çoklu yükleme olmadı")
        with s.expect_file_chooser() as fc:
            s.locator("#tahta .dsutun").nth(1).locator(".yukle").click()
        fc.value.set_files([{"name": "bos.txt", "mimeType": "text/plain", "buffer": b""}])
        self.kontrol(self.bildirim(s, "boş"), "boş dosya için mesaj yok")

        # işletim sisteminden sürükle-bırak (DataTransfer)
        s.evaluate("""() => {
          const dt = new DataTransfer(); dt.items.add(new File(["a,b\\n1,2\\n"], "tablo şğ.csv", {type: "text/csv"}));
          const hedef = document.querySelectorAll('#tahta .dsutun')[2];
          hedef.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, bubbles: true, cancelable: true}));
          hedef.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
        }""")
        self.kontrol(self.bekle(lambda: self.dosya("tablo şğ.csv")), "sürükle-bırak yükleme olmadı")
        s.keyboard.press("Escape")
        s.locator("body").click(position={"x": 5, "y": 880})

        # açıklamaya çift tık
        s.locator("#tahta .dosya", has_text="rapor özeti.pdf").locator(".acik").dblclick()
        s.locator("#tahta .acik-gir").fill("Çeyrek raporu <b>taslak</b>")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: self.dosya("rapor özeti.pdf")["aciklama"] == "Çeyrek raporu <b>taslak</b>"), "açıklama düzenlenmedi")
        self.kontrol(s.locator("#tahta b", has_text="taslak").count() == 0, "açıklama HTML olarak yorumlandı")

        # sütunlar arası sürükle
        s.locator("#tahta .dosya", has_text="görsel.png").wait_for()
        self.surukle(s, s.locator("#tahta .dosya", has_text="görsel.png"), s.locator("#tahta .dsutun").last)   # Ortak her zaman en sağda
        ortak = self.sunucu.sutun_id("dosya", "Ortak")
        self.kontrol(self.bekle(lambda: self.dosya("görsel.png")["sutun"] == ortak), "dosya sütunlar arası taşınmadı")

        # Arşiv'e sürükle, ↩ ile geri
        self.surukle(s, s.locator("#tahta .dosya", has_text="rapor özeti.pdf"), s.locator("#tahta .k-arsiv"))
        self.kontrol(self.bekle(lambda: self.dosya("rapor özeti.pdf")["sutun"] == "arsiv"), "Arşiv'e taşınmadı")
        s.locator("#tahta .k-arsiv .dcip").first.wait_for()
        s.locator("#tahta .k-arsiv .dcip .geri").first.click()
        ayse = self.sunucu.sutun_id("dosya", "Ayşe")
        self.kontrol(self.bekle(lambda: self.dosya("rapor özeti.pdf")["sutun"] == ayse), "↩ eski yerine koymadı")

        # × ile Çöp'e; Ctrl+Z geri getirmeli
        s.locator("#tahta .dosya", has_text="tablo şğ.csv").locator(".x").click()
        self.kontrol(self.bekle(lambda: self.dosya("tablo şğ.csv")["sutun"] == "cop"), "× Çöp'e atmadı")
        s.keyboard.press("Control+z")
        self.kontrol(self.bekle(lambda: self.dosya("tablo şğ.csv")["sutun"] != "cop"), "Ctrl+Z çöpe atılan dosyayı geri getirmedi")

        # ↓ indir: Türkçe ad ve içerik korunur
        with s.expect_download() as dl:
            s.locator("#tahta .dosya", has_text=ad1).locator(".indir").click()
        self.kontrol(dl.value.suggested_filename == ad1, f"indirilen dosyanın adı bozuk: {dl.value.suggested_filename}")
        yol = os.path.join(self.cikti, "indirilen.txt")
        dl.value.save_as(yol)
        with open(yol, "rb") as f:
            self.kontrol(f.read() == "merhaba dünya\n".encode(), "indirilen içerik farklı")
        kod, _, hdr = self.sunucu.api(f"api/dosya/{self.dosya(ad1)['id']}")
        self.kontrol(kod == 200 and "sandbox" in hdr.get("Content-Security-Policy", ""), "dosya korumasız sunuluyor")

        # Çöp'ten kalıcı sil + geri al
        s.locator("#tahta .dosya", has_text="görsel.png").locator(".x").click()
        s.locator("#tahta .k-cop .dcip").first.wait_for()
        self.yanitlar.append(("confirm", True))
        s.locator("#tahta .k-cop .dcip", has_text="görsel").locator(".x").click()
        self.kontrol(self.bekle(lambda: self.dosya("görsel.png") is None), "kalıcı silme olmadı")
        s.locator("#geri").click()
        self.kontrol(self.bekle(lambda: self.dosya("görsel.png") is not None), "kalıcı silme geri alınamadı")

        self.baglantilar(s)

        # Dosyalar sekmesinde sütun ekle / sil
        self.yanitlar.append(("prompt", "Müşteri"))
        btn = s.locator("button", has_text="+ sütun").first
        if self.kontrol(btn.count() and btn.is_visible(), "Dosyalar sekmesinde sütun ekleme yolu yok"):
            btn.click()
            self.kontrol(self.bekle(lambda: any(x["ad"] == "Müşteri" for x in self.sunucu.durum()["tahtalar"]["dosya"]["sutunlar"])), "dosya sütunu eklenmedi")
            s.locator("#tahta .dsutun", has_text="Müşteri").wait_for()
            self.duzen(s, "dosya sütunu eklenince")
            bas = s.locator("#tahta .dsutun", has_text="Müşteri").locator(".baslik")
            bas.hover()
            self.yanitlar.append(("confirm", True))
            if self.kontrol(bas.locator(".sil").count(), "dosya sütununda × yok"):
                bas.locator(".sil").click()
                self.kontrol(self.bekle(lambda: not any(x["ad"] == "Müşteri" for x in self.sunucu.durum()["tahtalar"]["dosya"]["sutunlar"])),
                             "dosya sütunu silinmedi")
            bas = s.locator("#tahta .dsutun").nth(0).locator(".baslik")
            bas.hover()
            if bas.locator(".sil").count():
                bas.locator(".sil").click()
                self.kontrol(self.bildirim(s, "dosya"), "dolu dosya sütunu silinirken anlaşılır mesaj yok")
        self.duzen(s, "dosyalar son")
        self.foto(s, "son")


    def baglantilar(self, s):
        """Bağlantı: Ctrl+V ve tarayıcıdan sürükle-bırak; ↗ güvenli; Arşiv/Çöp ve geri al."""
        yapistir = """u => { const dt = new DataTransfer(); dt.setData('text/plain', u);
          (document.activeElement || document.body).dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true})); }"""
        bul = lambda url: next((d for d in self.dosyalar() if d.get("url") == url), None)
        s.keyboard.press("Escape")
        s.locator("body").click(position={"x": 5, "y": 880})
        url1 = "https://drive.google.com/drive/folders/1DenemeKlasorAbc123"
        can, ali = self.sunucu.sutun_id("dosya", "Can"), self.sunucu.sutun_id("dosya", "Ali")
        s.locator("#tahta .dsutun").nth(2).locator(".dliste").hover()
        s.evaluate(yapistir, url1)
        if not self.kontrol(self.bekle(lambda: bul(url1)), "Ctrl+V ile bağlantı eklenmedi"):
            return
        d = bul(url1)
        self.kontrol(d["tur"] == "baglanti" and d["ad"] == "Drive klasörü" and d["boyut"] == 0, f"bağlantı kaydı yanlış: {d}")
        self.kontrol(d["sutun"] == can, "yapıştırılan bağlantı imlecin altındaki sütuna gitmedi")
        try:
            s.locator("#tahta .acik-gir").wait_for(timeout=3000)
            s.keyboard.type("Proje klasörü")
            s.keyboard.press("Enter")
            self.kontrol(self.bekle(lambda: bul(url1)["aciklama"] == "Proje klasörü"), "bağlantının açıklaması kaydolmadı")
        except Exception:
            self.basarisiz.append("bağlantı yapıştırılınca açıklama kutusu açılmadı")
        el = s.locator("#tahta .dsutun").nth(2).locator(".dosya", has_text="Proje klasörü")
        el.wait_for()
        ac = el.locator("a.ac")
        self.kontrol(ac.count() == 1 and ac.get_attribute("href") == url1 and ac.get_attribute("target") == "_blank",
                     "bağlantının ↗ düğmesi yok ya da adresi yanlış")
        self.kontrol(set((ac.get_attribute("rel") or "").split()) >= {"noopener", "noreferrer"}, "↗ rel noopener noreferrer değil")
        self.kontrol(el.locator(".indir").count() == 0, "bağlantıda ↓ indir var")
        self.kontrol("drive.google.com" in el.locator(".dalt").inner_text() and el.locator(".dad").inner_text() == "Drive klasörü",
                     "bağlantının alt satırı başlık + alan adı değil")

        # tarayıcıdan bağlantı sürükle-bırak (text/uri-list, # satırı yorum)
        url2 = "https://example.com/rapor/2026"
        s.evaluate("""u => {
          const dt = new DataTransfer(); dt.setData('text/uri-list', '# yorum\\r\\n' + u); dt.setData('text/plain', u);
          const hedef = document.querySelectorAll('#tahta .dsutun')[0];
          hedef.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, bubbles: true, cancelable: true}));
          hedef.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
        }""", url2)
        self.kontrol(self.bekle(lambda: bul(url2) and bul(url2)["sutun"] == ali), "sürüklenen bağlantı bırakılan sütuna gitmedi")
        self.kontrol(self.bekle(lambda: bul(url2)["ad"] == "example.com/rapor/2026"), "bağlantı başlığı alan adı + yol değil")
        try:
            s.locator("#tahta .acik-gir").wait_for(timeout=3000)
            s.keyboard.press("Escape")
        except Exception:
            self.basarisiz.append("bağlantı bırakılınca açıklama kutusu açılmadı")

        # tehlikeli adres hiçbir yoldan girmez
        n = len(self.dosyalar())
        s.locator("body").click(position={"x": 5, "y": 880})
        s.evaluate(yapistir, "javascript:alert(1)")
        self.kontrol(self.bildirim(s, "bağlantı değil"), "bağlantı olmayan yapıştırma için mesaj yok")
        s.evaluate("""() => {
          const dt = new DataTransfer(); dt.setData('text/uri-list', 'javascript:alert(1)');
          const hedef = document.querySelectorAll('#tahta .dsutun')[1];
          hedef.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, bubbles: true, cancelable: true}));
          hedef.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
        }""")
        time.sleep(0.4)
        self.kontrol(len(self.dosyalar()) == n, "javascript: bağlantısı eklendi")
        kotu = s.evaluate("() => [...document.querySelectorAll('#tahta a[href]')].map(a => a.getAttribute('href'))"
                          ".filter(h => !/^(https?:\\/\\/|api\\/dosya\\/)/.test(h))")
        self.kontrol(not kotu, f"güvensiz href: {kotu}")

        # Arşiv'e sürükle (çipte ↗), ↩ ile geri; × ile Çöp'e, Ctrl+Z ile geri
        self.surukle(s, el, s.locator("#tahta .k-arsiv"))
        self.kontrol(self.bekle(lambda: bul(url1)["sutun"] == "arsiv"), "bağlantı Arşiv'e taşınmadı")
        cip = s.locator("#tahta .k-arsiv .dcip", has_text="Proje klasörü")
        cip.wait_for()
        self.kontrol(cip.locator("a.ac").get_attribute("href") == url1 and cip.locator(".indir").count() == 0,
                     "Arşiv çipinde bağlantı ↗ ile açılmıyor")
        cip.locator(".geri").click()
        self.kontrol(self.bekle(lambda: bul(url1)["sutun"] == can), "↩ bağlantıyı eski yerine koymadı")
        s.locator("#tahta .dosya", has_text="Proje klasörü").locator(".x").click()
        self.kontrol(self.bekle(lambda: bul(url1)["sutun"] == "cop"), "× bağlantıyı Çöp'e atmadı")
        s.locator("#tahta .k-cop .dcip", has_text="Proje klasörü").locator("a.ac").wait_for()
        s.keyboard.press("Control+z")
        self.kontrol(self.bekle(lambda: bul(url1)["sutun"] == can), "Ctrl+Z çöpe atılan bağlantıyı geri getirmedi")
        self.duzen(s, "bağlantılar")


# ---------------------------------------------------------------- (f) hedef planlayıcı

class Planlayici(Persona):
    ad = "planlayici"
    baslik = "Tarihli hedefler yazan"

    def senaryo(self):
        bugun = datetime.date.today()
        yarin = bugun + datetime.timedelta(days=1)
        ay = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
        gecen_ay = ay[(bugun.month - 2) % 12]
        ornekler = [  # (yazılan, kartta kalan yazı, beklenen tarih çipi | None)
            ("Rapor teslimi 19 ocak", "Rapor teslimi", "19 Ocak"),
            ("Eğitim 12-17 aralık", "Eğitim", "12–17 Aralık"),
            ("Bütçe ocak sonu", "Bütçe", "Ocak sonu"),
            ("Konferans Mart'ta", "Konferans", "Mart"),
            ("Sözleşme @18.12", "Sözleşme", "18.12"),
            ("Bitir 19 Ocak'a kadar", "Bitir", "19 Ocak"),
            (f"Toplantı {yarin.day}.{yarin.month:02d}", "Toplantı", f"{yarin.day:02d}.{yarin.month:02d}"),
            ("Bütçe 1.5 milyon", "Bütçe 1.5 milyon", None),
        ]
        hed = self.sunucu.sutun_id("hedef", "Hedefler")
        akl = self.sunucu.sutun_id("hedef", "Aklımızda")
        s = self.sayfa()
        s.keyboard.press("2")
        for i, (yazi, kalan, cip) in enumerate(ornekler):
            sut = 0 if i < 6 else 1
            self.yaz(s, sut, yazi)
            k = None
            self.bekle(lambda: any(x["metin"] == kalan for x in self.kartlar("hedef")))
            k = next((x for x in self.kartlar("hedef") if x["metin"] == kalan), None)
            if not self.kontrol(k, f"'{yazi}' kartı eklenmedi"):
                continue
            self.kontrol(k.get("tarih") == cip, f"'{yazi}': tarih '{k.get('tarih')}' okundu, beklenen '{cip}'")
        time.sleep(0.5)
        # ekrandaki çipler
        cipler = s.locator("#tahta .kart .tarih").all_inner_texts()
        self.kontrol(len(cipler) == sum(1 for o in ornekler if o[2]), f"ekranda {len(cipler)} tarih çipi var")
        yakin = s.locator("#tahta .kart", has_text="Toplantı").locator(".tarih.yakin")
        self.kontrol(yakin.count() == 1, "yarınki tarih 'yaklaşıyor' rengiyle gösterilmiyor")

        # API ile daha çok söyleyiş: tarih_bul doğrudan sunucudan
        dogrudan = [("Tatil 28 aralık - 3 ocak", "28 Aralık–3 Ocak"), ("Plan 15.12–10.01", "15.12–10.01"),
                    ("Sunum ocak başında", "Ocak başı"), ("Gözden geçir Aralık ortası", "Aralık ortası"),
                    ("Fatura Şubat'a kadar", "Şubat'a kadar"), ("Lansman 15 Mart 2027", "15 Mart 2027"),
                    ("Teslim 3 mar", "3 Mart"), ("İLK TESLİM 5 NİSAN", "5 Nisan"), ("Saat 14.30 toplantı", None),
                    ("Sürüm v2.10", None), ("Teslim 31 şubat", None), ("Kasım ile görüş", None), ("Rapor yarın", "yarın"),
                    (f"Tatil {gecen_ay.lower()}da", gecen_ay)]
        for yazi, cip in dogrudan:
            kod, j, _ = self.sunucu.islem(tip="kart_ekle", tahta="hedef", sutun=akl, metin=yazi)
            if kod != 200:
                self.basarisiz.append(f"'{yazi}' eklenemedi: {j}")
                continue
            k = self.kartlar("hedef")[-1]
            gercek = k.get("tarih")
            if cip == "yarın":
                self.kontrol(k.get("tson") == yarin.isoformat(), f"'{yazi}': 'yarın' anlaşılmadı ({gercek})")
            elif cip == gecen_ay:
                self.kontrol(k.get("tson", "") > bugun.isoformat(), f"'{yazi}': geçmiş ay bu yıl sayıldı, gecikmiş görünüyor ({k.get('tson')})")
            else:
                self.kontrol(gercek == cip, f"'{yazi}': tarih '{gercek}' okundu, beklenen '{cip}' (kalan yazı '{k['metin']}')")
            self.sunucu.islem(tip="kart_sil", tahta="hedef", id=k["id"])
        # rozet: geçmiş tarih
        self.sunucu.islem(tip="kart_ekle", tahta="hedef", sutun=akl, metin="Gecikmiş iş", tarih=(bugun - datetime.timedelta(days=3)).strftime("%d.%m"))
        s.locator("#sekmeler .sekme .rozet.kritik").wait_for(timeout=3000)

        # kapasite: Hedefler 8 ile dolar, kutu kapanır
        while sum(1 for k in self.kartlar("hedef") if k["sutun"] == hed) < 8:
            self.sunucu.islem(tip="kart_ekle", tahta="hedef", sutun=hed, metin="Dolgu")
        time.sleep(0.5)
        inp = self.sutun_kutusu(s, 0).locator(".ekle")
        self.kontrol(inp.is_disabled() and "Dolu" in (inp.get_attribute("placeholder") or ""), "dolu sütunda yazma kutusu açık")
        # düzenleyerek tarihi değiştir
        s.locator("#tahta .kart", has_text="Rapor teslimi").dblclick()
        s.locator("#tahta .kart input").fill("Rapor teslimi 2 şubat")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: next(x for x in self.kartlar("hedef") if x["metin"] == "Rapor teslimi").get("tarih") == "2 Şubat"),
                     "düzenlemede tarih değişmedi")
        self.duzen(s, "hedefler dolu")
        self.foto(s, "hedefler")
        kod, metin, _ = self.sunucu.api("api/metin")
        self.kontrol("tarih: 2 Şubat =" in metin, "/api/metin tarihi ISO biçiminde vermiyor")


# ---------------------------------------------------------------- (g) ajan (yalnız API)

class Ajan(Persona):
    ad = "ajan"
    baslik = "API ile çalışan ajan"

    def senaryo(self):
        sv = self.sunucu
        for i in range(32):
            sv.api("api/serit", {"kim": "Döngü", "metin": f"not {i}"})
        self.kontrol(len(sv.durum()["serit"]) == 30, "şerit 30 notla sınırlı değil")
        kod, j, _ = sv.api("api/serit", {"kim": "Gece işi", "metin": "Yedek tamam, 2,1 GB.", "seviye": "bilgi"})
        self.kontrol(kod == 201 and j.get("ok"), f"şerit notu eklenmedi: {kod} {j}")
        kod, j, _ = sv.api("api/serit", {"kim": "Denetçi", "metin": "Disk %90 dolu", "seviye": "uyari"})
        self.kontrol(kod == 201, "uyarı notu eklenmedi")
        for govde, beklenen in (({"metin": "kimsiz"}, "Ajan adı"), ({"kim": "x", "metin": ""}, "boş"),
                                ({"kim": "x", "metin": "a" * 201}, "200"), ({"kim": "x" * 31, "metin": "a"}, "30")):
            kod, j, _ = sv.api("api/serit", govde)
            self.kontrol(kod == 400 and beklenen in j.get("hata", ""), f"kötü şerit isteği yanlış yanıt: {govde} -> {kod} {j}")
        kod, j, _ = sv.api("api/serit", ham=b"{bozuk", basliklar={"Content-Type": "application/json"})
        self.kontrol(kod == 400 and "JSON" in j.get("hata", ""), f"bozuk JSON: {kod} {j}")
        kod, j, _ = sv.api("api/serit", ham=b"[1,2]", basliklar={"Content-Type": "application/json"})
        self.kontrol(kod == 400, f"dizi gövde kabul edildi: {kod}")
        kod, j, _ = sv.api("api/islem", {"tip": "uydurma"})
        self.kontrol(kod == 400 and "Bilinmeyen" in j.get("hata", ""), "bilinmeyen işlem yanıtı yanlış")
        kod, j, _ = sv.api("api/islem", {"tip": "kart_ekle", "tahta": ["x"], "sutun": 1, "metin": "a"})
        self.kontrol(kod == 400, f"bozuk tip kabul edildi: {kod}")
        # eksi Content-Length sunucuyu kilitlememeli
        t0 = time.time()
        try:
            with socket.create_connection(("127.0.0.1", sv.port), timeout=3) as c:
                c.sendall(b"POST /api/serit HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: -5\r\n\r\n")
                yanit = c.recv(200)
            self.kontrol(b" 400 " in yanit[:20], f"eksi Content-Length: {yanit[:40]!r}")
        except socket.timeout:
            self.basarisiz.append("eksi Content-Length isteği sunucuyu bekletiyor (yanıt yok)")
        self.kontrol(time.time() - t0 < 3.5, "eksi Content-Length yavaş")

        # dosya gönder
        kod, j, _ = sv.api("api/dosya?ad=" + urllib.request.quote("haftalık özet ğş.md") + "&kim=Ajan&aciklama=" + urllib.request.quote("Haftalık özet"),
                           ham="# özet\n".encode(), basliklar={"Content-Type": "application/octet-stream"})
        self.kontrol(kod == 201, f"ajan dosyası yüklenmedi: {kod} {j}")
        t = sv.durum()["tahtalar"]["dosya"]
        d = next((x for x in t["dosyalar"] if x["ad"] == "haftalık özet ğş.md"), None)
        self.kontrol(not any(x["ad"] == "Ajanlar" for x in t["sutunlar"]), "Dosyalar'da ayrı Ajanlar sütunu olmamalı")
        if self.kontrol(d, "yüklenen dosya durumda yok"):
            self.kontrol(d["sutun"] == "ajanlar", f"ajan dosyası ajanlar havuzuna gitmedi: {d['sutun']}")
            kod, govde, hdr = sv.api(f"api/dosya/{d['id']}")
            self.kontrol(govde == "# özet\n", "dosya içeriği farklı döndü")
            self.kontrol("UTF-8''" in hdr.get("Content-Disposition", ""), "dosya adı başlığı UTF-8 değil")
        kod, j, _ = sv.api("api/dosya?ad=x.txt&kim=Ajan&aciklama=" + "a" * 71, ham=b"x", basliklar={"Content-Type": "application/octet-stream"})
        self.kontrol(kod == 400 and "70" in j.get("hata", ""), f"uzun açıklama: {kod} {j}")
        kod, j, _ = sv.api("api/dosya?ad=x.txt&kim=Ajan", ham=b"", basliklar={"Content-Type": "application/octet-stream"})
        self.kontrol(kod == 400 and "boş" in j.get("hata", ""), f"boş dosya: {kod} {j}")
        kod, j, _ = sv.api("api/dosya?ad=../../gizli.txt&kim=Ajan", ham=b"x", basliklar={"Content-Type": "application/octet-stream"})
        self.kontrol(kod == 201 and any(x["ad"] == "gizli.txt" for x in sv.durum()["tahtalar"]["dosya"]["dosyalar"]), "dosya adındaki yol temizlenmedi")
        for yol in ("api/dosya/zzzz", "api/dosya/0123456789", "api/yok"):
            kod, _, _ = sv.api(yol)
            self.kontrol(kod == 404, f"{yol} -> {kod}")
        kod, metin, _ = sv.api("api/metin")
        self.kontrol("Yedek tamam" in metin and "haftalık özet" in metin.lower(), "/api/metin şerit notunu ya da dosyayı göstermiyor")
        self.baglanti(sv)
        self.ajan_kart(sv)

        # insan notu tahtaya sürükleyerek sahiplenir
        s = self.sayfa()
        sk = s.locator(".sk", has_text="Disk %90")
        self.kontrol(sk.count() == 1 and "uyari" in (sk.get_attribute("class") or ""), "uyarı notu şeritte uyarı olarak görünmüyor")
        self.surukle(s, sk, self.sutun_kutusu(s, 1))
        self.kontrol(self.bekle(lambda: any(k.get("kaynak") == "Denetçi" for k in self.kartlar())), "ajan notu tahtaya sürüklenemedi")
        s.locator("#tahta .kart .kim", has_text="Denetçi").wait_for()
        s.locator(".sk", has_text="Yedek").locator(".x").click()
        self.kontrol(self.bekle(lambda: not any(x["metin"].startswith("Yedek") for x in sv.durum()["serit"])), "şerit notu × ile kalkmadı")
        # Ajan görevleri tek düğmeden açılır, tahtada sütun yoktur; Dosyalar'da da tek düğmedir
        self.kontrol(s.locator("#ajan-tetik").is_visible(), "Kim ne yapıyor'da #ajan-tetik görünmüyor")
        s.locator("#ajan-tetik").click()
        s.locator("#ajan-pop").wait_for(state="visible", timeout=2000)
        self.kontrol("Haftalık özet hazır" in s.locator("#ajan-pop").inner_text(), "ajan görevi #ajan-pop içinde görünmüyor")
        self.foto(s, "ajan-gorev-pop")
        s.keyboard.press("Escape")
        self.kontrol(self.bekle(lambda: not s.locator("#ajan-pop").is_visible()), "Escape #ajan-pop'u kapatmadı")
        s.locator("#sekmeler .sekme", has_text="Dosyalar").click()
        s.locator("#ajan-tetik", has_text="Ajan dosyaları").wait_for(state="visible", timeout=2000)
        s.locator("#ajan-tetik").click()
        s.locator("#ajan-pop").wait_for(state="visible", timeout=2000)
        self.kontrol("Haftalık özet" in s.locator("#ajan-pop").inner_text() and "Bütçe tablosu" in s.locator("#ajan-pop").inner_text(),
                     "ajan dosya/bağlantısı #ajan-pop içinde görünmüyor")
        self.foto(s, "ajan-dosya-pop")
        s.keyboard.press("Escape")
        s.locator("#sekmeler .sekme", has_text="Kim ne yapıyor").click()
        self.duzen(s, "şerit dolu")
        self.foto(s, "serit")


    def baglanti(self, sv):
        """Bağlantı kaydı API ile: sütun, başlık, denetim, metin, yönlendirme, çöp ve geri al."""
        bul = lambda did: next((x for x in sv.durum()["tahtalar"]["dosya"]["dosyalar"] if x["id"] == did), None)
        tablo = "https://docs.google.com/spreadsheets/d/1SahteTabloId/edit#gid=0"
        kod, j, _ = sv.islem(tip="baglanti_ekle", url=tablo, kim="Ajan", aciklama="Bütçe tablosu")
        if not self.kontrol(kod == 200 and j.get("id") and j.get("ad") == "Google tablo", f"bağlantı eklenmedi: {kod} {j}"):
            return
        d = bul(j["id"])
        self.kontrol(d and d["tur"] == "baglanti" and d["sutun"] == "ajanlar" and d["boyut"] == 0,
                     f"ajanın bağlantısı Ajanlar havuzuna gitmedi: {d}")
        kod, j2, _ = sv.islem(tip="baglanti_ekle", url="https://drive.google.com/drive/mobile/folders/1SahteKlasor", kim="Ayşe")
        self.kontrol(kod == 200 and bul(j2["id"])["sutun"] == sv.sutun_id("dosya", "Ayşe") and j2["ad"] == "Drive klasörü",
                     f"Ayşe'nin bağlantısı yanlış: {j2}")
        for kotu in ("javascript:alert(1)", " JaVaScript:alert(1)", "data:text/html,<b>x</b>", "ftp://example.com/a",
                     "https://example.com/a\nb", "https://example.com/\u202egpj.exe", "https://" + "a" * 2001, "", None, 5,
                     "/api/dosya/x", "https://"):
            kod, j3, _ = sv.islem(tip="baglanti_ekle", url=kotu, kim="Ajan")
            self.kontrol(kod == 400 and j3.get("hata"), f"kötü bağlantı kabul edildi: {str(kotu)[:40]!r} -> {kod} {j3}")
        kod, j3, _ = sv.islem(tip="baglanti_ekle", url="https://example.com", kim="Ajan", aciklama="a" * 71)
        self.kontrol(kod == 400 and "70" in j3.get("hata", ""), f"uzun bağlantı açıklaması: {kod} {j3}")
        kod, metin, _ = sv.api("api/metin")
        self.kontrol(tablo in metin and "Bütçe tablosu" in metin and f"/api/dosya/{j['id']}" not in metin,
                     "/api/metin bağlantıyı adresiyle yazmıyor")
        c = http.client.HTTPConnection("127.0.0.1", sv.port, timeout=5)
        c.request("GET", f"/api/dosya/{j['id']}")
        r = c.getresponse()
        r.read()
        c.close()
        self.kontrol(r.status == 302 and r.getheader("Location") == tablo, f"bağlantı /api/dosya: {r.status} {r.getheader('Location')}")
        # Arşiv, Çöp, kalıcı sil: geri al diskte dosya aramaz
        sv.islem(tip="dosya_tasi", id=j["id"], sutun="arsiv")
        kod, metin, _ = sv.api("api/metin")
        self.kontrol("### Arşiv" in metin.split(tablo)[0], "Arşiv'deki bağlantı metinde Arşiv altında değil")
        sv.islem(tip="dosya_tasi", id=j["id"], sutun="geri")
        sv.islem(tip="dosya_tasi", id=j["id"], sutun="cop")
        kod, j3, _ = sv.islem(tip="geri_al")
        self.kontrol(kod == 200 and bul(j["id"])["sutun"] != "cop", f"çöpe atılan bağlantı geri gelmedi: {kod} {j3}")
        sv.islem(tip="dosya_sil", id=j["id"])
        kod, j3, _ = sv.islem(tip="geri_al")
        self.kontrol(kod == 200 and bul(j["id"]), f"silinen bağlantı geri alınamadı: {kod} {j3}")

    def ajan_kart(self, sv):
        """Ajan doğrudan kart ekleyip taşır: sütun yoksa ayrı ajanlar havuzu + şerit (tahtada sütun açmaz)."""
        # 1) Sütun belirtilmeden ekle -> ayrı ajanlar havuzu + Ajan şeridi (görev sütunu açılmaz)
        kod, j, _ = sv.api("api/ajan/kart", {"kim": "Hermes", "metin": "Haftalık özet hazır 25 ocak"})
        if not self.kontrol(kod == 201 and j.get("id") and j.get("sutun") == "ajanlar" and j.get("sutun_ad") == "Ajanlar" and j.get("serit_id"),
                            f"sütunsuz ajan kartı yanlış: {kod} {j}"):
            return
        d = sv.durum()
        sut_adlar = [s["ad"] for s in d["tahtalar"]["gorev"]["sutunlar"]]
        self.kontrol("Ajanlar" not in sut_adlar, f"Görev tablosunda ayrı Ajanlar sütunu açılmamalı: {sut_adlar}")
        k = next((x for x in d["tahtalar"]["gorev"]["kartlar"] if x["id"] == j["id"]), None)
        self.kontrol(k and k["sutun"] == "ajanlar" and k["kaynak"] == "Hermes" and k["renk"] == "mavi" and k.get("tarih") == "25 Ocak",
                     f"ajan kartı eksik: {k}")
        self.kontrol(any(x["id"] == j["serit_id"] and x["kim"] == "Hermes" for x in d["serit"]),
                     "sütunsuz ajan kartı şeride düşmedi")

        # 1b) Ajan havuzundaki görev ekibin Askıda/Bitti/Vazgeçtik kutularına gitmez
        kod_ask, _, _ = sv.api("api/ajan/tasi", {"kim": "Hermes", "id": j["id"], "sutun": "Askıda"})
        self.kontrol(kod_ask == 400, f"ajan görevi ekibin Askıda kutusuna taşınmamalı: {kod_ask}")
        kod_bit, tb, _ = sv.api("api/ajan/tasi", {"kim": "Hermes", "id": j["id"], "sutun": "Bitti"})
        self.kontrol(kod_bit == 200 and tb.get("sutun") == "ajanlar" and tb.get("cizili") is True,
                     f"ajan görevi Bitti yapınca ajanlar havuzunda çizilmeli: {kod_bit} {tb}")
        # tekrar açık bırak ki UI testinde aktif görünsün
        sv.islem(tip="kart_ciz", tahta="gorev", id=j["id"])

        # 2) Belirli kişi sütununa adla ekle
        kod, j2, _ = sv.api("api/ajan/kart", {"kim": "Hermes", "sutun": "Ayşe", "metin": "Teklif taslağını gözden geçir"})
        self.kontrol(kod == 201 and j2.get("sutun_ad") == "Ayşe" and "serit_id" not in j2,
                     f"kişiye ajan kartı yanlış: {kod} {j2}")

        # 3) /api/metin?id=1 kart kimliklerini verir, düz /api/metin vermez
        _, m_duz, _ = sv.api("api/metin")
        _, m_id, _ = sv.api("api/metin?id=1")
        self.kontrol(f"[id:{j['id']}]" in m_id and f"[id:{j['id']}]" not in m_duz,
                     "/api/metin?id=1 kimlik biçimi yanlış")

        # 4) İnsan sütunundaki kart -> Askıda / Bitti (sahip korunur) -> sütunsuz Ajanlar havuzu + şerit
        kod, t1, _ = sv.api("api/ajan/tasi", {"kim": "Hermes", "ara": "teklif taslağı", "sutun": "Askıda"})
        self.kontrol(kod == 200 and t1.get("sutun") == "askida" and t1.get("onceki") == "Ayşe",
                     f"ajan taşı (Askıda) yanlış: {kod} {t1}")
        kod, t2, _ = sv.api("api/ajan/tasi", {"kim": "Hermes", "id": j2["id"], "sutun": "Bitti"})
        self.kontrol(kod == 200 and t2.get("sutun") == "bitti", f"ajan taşı (Bitti) yanlış: {kod} {t2}")
        k2 = next(x for x in sv.durum()["tahtalar"]["gorev"]["kartlar"] if x["id"] == j2["id"])
        self.kontrol(k2.get("sahip") == "Ayşe", f"Bitti'ye giden kartta sahip korunmadı: {k2}")
        kod, t3, _ = sv.api("api/ajan/tasi", {"kim": "Hermes", "id": j2["id"]})
        self.kontrol(kod == 200 and t3.get("sutun") == "ajanlar" and t3.get("sutun_ad") == "Ajanlar" and t3.get("serit_id"),
                     f"sütunsuz ajan taşı Ajanlar+şerit yapmadı: {kod} {t3}")

        # 5) Bilinmeyen sütun -> 400
        kod, _, _ = sv.api("api/ajan/kart", {"kim": "Hermes", "sutun": "Olmayan", "metin": "deneme"})
        self.kontrol(kod == 400, f"olmayan sütun kabul edildi: {kod}")


# ---------------------------------------------------------------- (h) kaos

class Kaos(Persona):
    ad = "kaos"
    baslik = "Kaos: uzun yazı, emoji, HTML, hızlı tık, sınırlar, geri al zinciri, yeniden başlatma"

    def senaryo(self):
        sv = self.sunucu
        s = self.sayfa()
        ali = sv.sutun_id("gorev", "Ali")

        # çok uzun yazı: sınır mesajı, yazı kutuda kalır
        uzun = "Çok uzun bir not " * 7
        self.sutun_kutusu(s, 0).locator(".ekle").click()
        s.keyboard.type(uzun.strip())
        s.keyboard.press("Enter")
        self.kontrol(self.bildirim(s, "en çok"), "uzun yazıda sınır mesajı yok")
        self.kontrol(len(self.sutun_kutusu(s, 0).locator(".ekle").input_value()) > 0, "reddedilen yazı kutudan silindi")
        self.sutun_kutusu(s, 0).locator(".ekle").fill("")
        s.keyboard.press("Escape")

        # 90 harflik kart, emoji, HTML benzeri yazı
        dolu = "Uzun ama sınırda " + "x" * 50 + " son kelimeler burada bitiyor tamam"
        dolu = dolu[:90]
        xss = "<img src=x onerror=alert(1)>"
        for m in (dolu, "Kutlama 🎉🎂 👩‍💻 hazır", xss, "<script>alert(2)</script>", "a & b < c > d \" ' `"):
            kod, j, _ = sv.islem(tip="kart_ekle", tahta="gorev", sutun=ali, metin=m)
            self.kontrol(kod == 200, f"kart eklenemedi: {m!r} {j}")
        time.sleep(0.6)
        self.kontrol(s.locator("#tahta img").count() == 0 and s.locator("#tahta script").count() == 0, "HTML yazı DOM'a eleman olarak girdi")
        self.kontrol(s.locator("#tahta .kart", has_text="onerror").count() == 1, "HTML benzeri yazı düz metin olarak görünmüyor")
        k = s.locator("#tahta .kart", has_text="Uzun ama")
        self.kontrol(dolu in (k.get_attribute("title") or ""), "kesilen uzun kartın tamamı (title) okunamıyor")
        self.duzen(s, "uzun/emoji/HTML")

        # Ali dolu (10): kutu kapanır; sürükleyerek doldurmaya çalış
        for ad in ("Altıncı", "Yedinci", "Sekizinci", "Dokuzuncu", "Onuncu"):
            sv.islem(tip="kart_ekle", tahta="gorev", sutun=ali, metin=ad)
        s.locator("#tahta .sutun").nth(0).locator(".ekle[disabled]").wait_for(timeout=3000)
        self.duzen(s, "dolu sütun")
        self.foto(s, "01-dolu")
        ayse = sv.sutun_id("gorev", "Ayşe")
        sv.islem(tip="kart_ekle", tahta="gorev", sutun=ayse, metin="Fazladan")
        s.locator("#tahta .kart", has_text="Fazladan").wait_for()
        self.surukle(s, s.locator("#tahta .kart", has_text="Fazladan"), self.sutun_kutusu(s, 0))
        self.kontrol(self.bildirim(s, "dolu"), "dolu sütuna sürükleyince mesaj yok")

        # Askıda 8 sınırı
        for i in range(8):
            sv.islem(tip="kart_ekle", tahta="gorev", sutun="askida", metin=f"Askı {i} " + "uzun yazı " * 6)
        time.sleep(0.5)
        self.duzen(s, "askıda dolu")
        self.foto(s, "02-askida-dolu")
        self.surukle(s, s.locator("#tahta .kart", has_text="Fazladan"), s.locator("#tahta .b-askida"))
        self.kontrol(self.bildirim(s, "dolu"), "dolu Askıda'ya sürükleyince mesaj yok")

        # bitti: 12 üstü sessizce arşive
        for i in range(14):
            kod, j, _ = sv.islem(tip="kart_ekle", tahta="gorev", sutun=sv.sutun_id("gorev", "Ortak"), metin=f"Biten {i}")
            sv.islem(tip="kart_tasi", tahta="gorev", id=self.kart_bul(f"Biten {i}")["id"], sutun="bitti")
        self.kontrol(sum(1 for k in self.kartlar() if k["sutun"] == "bitti") == 12, "Bitti 12 ile sınırlanmadı")
        time.sleep(0.5)
        self.duzen(s, "bitti dolu")
        self.foto(s, "03-bitti-dolu")

        # hızlı çift/üçlü tık
        k = s.locator("#tahta .kart", has_text="Kutlama")
        k.click(click_count=3, delay=30)
        time.sleep(0.6)
        if s.locator("#tahta .kart input").count():
            s.keyboard.press("Escape")
        b = k.bounding_box()
        for _ in range(6):
            s.mouse.click(b["x"] + 10, b["y"] + 10)
            time.sleep(0.35)
        self.kontrol(self.bekle(lambda: self.kart_bul("Kutlama")["cizili"] is False), "6 tek tıktan sonra kart çizili kaldı")

        # geri al zinciri
        silinecek = [x["id"] for x in self.kartlar() if x["metin"].startswith("Biten")][:5]
        for kid in silinecek:
            sv.islem(tip="kart_sil", tahta="gorev", id=kid)
        time.sleep(0.4)
        s.locator("body").click(position={"x": 5, "y": 880})
        for _ in range(5):
            s.keyboard.press("Control+z")
            time.sleep(0.15)
        self.kontrol(self.bekle(lambda: all(any(x["id"] == kid for x in self.kartlar()) for kid in silinecek)), "geri al zinciri tüm kartları getirmedi")
        s.keyboard.press("Control+z")
        self.kontrol(self.bildirim(s, "geri alınacak"), "geri alınacak bir şey kalmayınca mesaj yok")

        # sütun ekle (sınıra kadar), adlandır (HTML ad), sil
        for ad in ("Proje X", "Proje Y"):
            self.yanitlar.append(("prompt", ad))
            s.locator("button", has_text="+ sütun").first.click()
            time.sleep(0.4)
        self.kontrol(len(sv.durum()["tahtalar"]["gorev"]["sutunlar"]) == 6, "6 sütuna çıkılamadı")
        btn = s.locator("button", has_text="+ sütun")
        self.kontrol(btn.count() == 0 or btn.first.is_disabled(), "sınırdayken + sütun hâlâ tıklanabilir")
        self.duzen(s, "6 sütun")
        self.foto(s, "04-alti-sutun")
        self.yanitlar.append(("prompt", "<b>kalın</b>"))
        s.locator("#tahta .baslik .ad", has_text="Proje Y").dblclick()
        self.bekle(lambda: any(x["ad"] == "<b>kalın</b>" for x in sv.durum()["tahtalar"]["gorev"]["sutunlar"]))
        self.kontrol(s.locator("#tahta .baslik b").count() == 0, "sütun adı HTML olarak yorumlandı")
        for ad in ("Proje X", "<b>kalın</b>"):
            bas = s.locator("#tahta .sutun", has_text=ad).locator(".baslik")
            bas.hover()
            self.yanitlar.append(("confirm", True))
            try:
                bas.locator(".sil").click(timeout=2000)
            except Exception:
                self.basarisiz.append(f"'{ad}' sütununun ×'ine tıklanamadı")
            time.sleep(0.4)
        self.kontrol(len(sv.durum()["tahtalar"]["gorev"]["sutunlar"]) == 4, "eklenen sütunlar silinemedi")
        kod, j, _ = sv.islem(tip="sutun_sil", tahta="gorev", id=ali)
        self.kontrol(kod == 400 and ("kart" in j["hata"]), f"dolu sütun silme mesajı belirsiz: {j}")
        # son sütun silinmemeli
        t = sv.durum()["tahtalar"]["dosya"]
        for x in t["sutunlar"]:
            sv.islem(tip="sutun_sil", tahta="dosya", id=x["id"])
        self.kontrol(len(sv.durum()["tahtalar"]["dosya"]["sutunlar"]) >= 1, "son dosya sütunu da silinebildi")
        kod, j, _ = sv.api("api/dosya?ad=a.txt&kim=Biri", ham=b"x", basliklar={"Content-Type": "application/octet-stream"})
        self.kontrol(kod == 201, f"sütunlar silindikten sonra dosya yüklenemiyor: {kod}")

        # silinen "Ortak" yeniden başlatınca geri gelmemeli
        kod, j, _ = sv.islem(tip="sutun_sil", tahta="gorev", id=sv.sutun_id("gorev", "Ortak"))
        self.kontrol(kod == 200, f"boş Ortak sütunu silinemedi: {j}")
        # sunucu yeniden başlar: ekran kopuk der, sonra kendiliğinden bağlanır, veri yerinde
        sv.islem(tip="kart_ekle", tahta="gorev", sutun=sv.sutun_id("gorev", "Can"), metin="Kapanmadan hemen önce")
        sv.durdur()
        try:
            s.wait_for_selector("#baglanti.kopuk", timeout=6000, state="attached")
        except Exception:
            self.basarisiz.append("sunucu düşünce ekran 'kopuk' demedi")
        self.sutun_kutusu(s, 2).locator(".ekle").click()
        s.keyboard.type("Kopukken yazılan")
        s.keyboard.press("Enter")
        self.kontrol(self.bildirim(s, "ulaşılamadı"), "kopukken eklemede mesaj yok")
        self.kontrol(self.sutun_kutusu(s, 2).locator(".ekle").input_value() == "Kopukken yazılan", "kopukken yazılan kayboldu")
        self.foto(s, "05-kopuk")
        sv.baslat()
        try:
            s.wait_for_selector("#baglanti.canli", timeout=10000, state="attached")
        except Exception:
            self.basarisiz.append("sunucu dönünce ekran yeniden bağlanmadı")
        self.kontrol(self.kart_bul("Kapanmadan hemen önce") is not None, "yeniden başlatmadan hemen önceki kart kayboldu")
        self.kontrol(not any(x["ad"] == "Ortak" for x in sv.durum()["tahtalar"]["gorev"]["sutunlar"]), "silinen Ortak sütunu yeniden başlatınca geri geldi")
        self.sutun_kutusu(s, 2).locator(".ekle").click()
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: self.kart_bul("Kopukken yazılan")), "bağlantı dönünce kart eklenemedi")
        self.duzen(s, "son")
        self.foto(s, "06-son")


# ---------------------------------------------------------------- (i) karalama tuvali

class Karalama(Persona):
    ad = "karalama"
    baslik = "Karalama: sonsuz tuvalde not, şekil, bağ, taşıma, yenileme"

    def nesneler(self):
        return self.sunucu.durum()["tahtalar"]["karalama"]["nesneler"]

    def nesne(self, tur, metin=None):
        return next((n for n in self.nesneler() if n["tur"] == tur and (metin is None or n.get("metin") == metin)), None)

    def arac(self, s, ad):
        s.locator(f".tv-arac .tv-d[title^='{ad}']").click()
        self.kontrol(self.bekle(lambda: self.secili_arac(s).startswith(ad), 2), f"{ad} aracı seçilmedi")

    def secili_arac(self, s):
        return s.locator(".tv-arac .tv-d.on").get_attribute("title") or ""

    def merkez(self, s, nid):
        k = self.kutu(s.locator(f"#tuval .tv-n[data-nid='{nid}']"))
        return k["x"] + k["width"] / 2, k["y"] + k["height"] / 2

    def senaryo(self):
        s = self.sayfa()
        s.locator("#sekmeler .sekme", has_text="Karalama").click()
        if not self.kontrol(s.locator("#tuval.on").count() == 1, "Karalama sekmesinde tuval açılmadı"):
            return
        kb = self.kutu(s.locator("#tuval"))
        cx, cy = kb["x"] + kb["width"] / 2, kb["y"] + kb["height"] / 2

        # yapışkan not: araç, tıkla, yaz; yazarken kısayol tuşları da yazıya gider
        self.arac(s, "Yapışkan not")
        s.mouse.click(cx - 260, cy)
        s.locator(".tv-ed").wait_for()
        s.keyboard.type("Fikir 1los")
        self.kontrol(s.locator("#sekmeler .sekme.on", has_text="Karalama").count() == 1, "not yazarken 1 tuşu sekme değiştirdi")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: self.nesne("not", "Fikir 1los")), "yapışkan not kaydolmadı (ya da yazı eksik)")
        self.kontrol(self.bekle(lambda: self.secili_arac(s).startswith("Seç"), 2), "not yazarken araç değişti")

        # şekil: sürükleyerek çiz, adını yaz
        self.arac(s, "Şekil")
        s.mouse.move(cx + 120, cy - 60)
        s.mouse.down()
        s.mouse.move(cx + 300, cy + 60, steps=8)
        s.mouse.up()
        s.locator(".tv-ed").wait_for()
        s.keyboard.type("Sonuç")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: self.nesne("sekil", "Sonuç")), "şekil kaydolmadı")
        if not self.bekle(lambda: self.nesne("not") and self.nesne("sekil")):
            return
        nid, sid = self.nesne("not")["id"], self.nesne("sekil")["id"]

        # bağ: notun ortasından şeklin ortasına
        self.arac(s, "Bağ")
        ax, ay = self.merkez(s, nid)
        bx, by = self.merkez(s, sid)
        s.mouse.move(ax, ay)
        s.mouse.down()
        s.mouse.move(bx, by, steps=12)
        s.mouse.up()
        bag = lambda: self.nesne("bag")
        self.kontrol(self.bekle(lambda: bag() and bag()["a"].get("id") == nid and bag()["b"].get("id") == sid),
                     f"bağ iki nesneye bağlanmadı: {bag()}")
        if not bag():
            return
        gid = bag()["id"]
        once = self.kutu(s.locator(f"#tuval .tv-n[data-nid='{gid}']"))
        self.foto(s, "01-baglandi")

        # şekli taşı: bağ peşinden gelir
        self.arac(s, "Seç")
        y0 = self.nesne("sekil")["y"]
        s.mouse.move(bx, by)
        s.mouse.down()
        s.mouse.move(bx + 40, by + 220, steps=12)
        s.mouse.up()
        self.kontrol(self.bekle(lambda: self.nesne("sekil")["y"] > y0 + 100), "şekil taşınmadı")
        sonra = lambda: self.kutu(s.locator(f"#tuval .tv-n[data-nid='{gid}']"))
        self.kontrol(self.bekle(lambda: sonra()["height"] > once["height"] + 100), "şekil taşınınca bağ peşinden gelmedi")
        sk = self.kutu(s.locator(f"#tuval .tv-n[data-nid='{sid}']"))
        b = sonra()
        self.kontrol(b["y"] + b["height"] >= sk["y"] - 30, "bağın ucu şekle varmıyor")
        self.kontrol(bag()["b"].get("id") == sid, "taşımadan sonra bağ şekilden koptu")
        self.foto(s, "02-tasindi")

        # sayfayı yenile: her şey yerinde
        s.reload(wait_until="domcontentloaded")
        s.wait_for_selector("#baglanti.canli", state="attached")
        if s.locator("#sekmeler .sekme.on", has_text="Karalama").count() == 0:
            s.locator("#sekmeler .sekme", has_text="Karalama").click()
        for i, ne in ((nid, "not"), (sid, "şekil"), (gid, "bağ")):
            self.kontrol(self.bekle(lambda: s.locator(f"#tuval .tv-n[data-nid='{i}']").count() == 1), f"yenileyince {ne} ekranda yok")
        self.kontrol(s.locator("#tuval .tv-n", has_text="Fikir 1los").count() == 1, "yenileyince notun yazısı yok")
        self.kontrol(len(self.nesneler()) == 3, f"tuvalde 3 nesne beklenirken {len(self.nesneler())} var")
        self.foto(s, "03-yenilendi")

        # öbür sekmeye geç: tuval kapanır, eski araçlar geri gelir
        s.keyboard.press("1")
        self.kontrol(s.locator("#tuval.on").count() == 0, "kartlı sekmeye geçince tuval kapanmadı")
        self.kontrol(s.locator("#cizim-araclari").is_visible(), "kartlı sekmede eski çizim araçları görünmüyor")


# ---------------------------------------------------------------- (j) oda (5. sekme)

class Oda(Persona):
    ad = "oda"
    baslik = "Oda: tam ekran sohbet, IP tanıma, @ menüsü, duraklatma, → Kart ve 390px mobil"
    sunucu_env = {"KHIPU_IP_AD": "127.0.0.1=Ayşe", "KHIPU_ODA_BEKLE": "0"}

    def oda_mesajlar(self):
        return self.sunucu.durum().get("oda", [])

    def senaryo(self):
        sv = self.sunucu
        s = self.sayfa()

        # 1) 5. sekme + kısayol (5) + tam ekran görünüm + IP'den otomatik ad tanıma
        kod, kim, _ = sv.api("api/kim")
        self.kontrol(kod == 200 and kim == {"ad": "Ayşe", "tanindi": True}, f"/api/kim yanlış: {kod} {kim}")
        s.locator("body").click(position={"x": 5, "y": 300})
        s.keyboard.press("5")
        self.kontrol(s.locator("#sekmeler .sekme.on", has_text="Oda").count() == 1, "5 tuşu Oda sekmesini açmadı")
        self.kontrol(s.locator("#oda-ekran.on").is_visible(), "Oda tam ekran alanı görünmüyor")
        self.kontrol(not s.locator("#tahta").is_visible(), "Oda'da eski #tahta hâlâ görünüyor")
        self.kontrol(not s.locator("#cizim-araclari").is_visible(), "Oda'da çizim araçları gizlenmedi")
        self.kontrol(s.locator("#oda-araclar.on").is_visible(), "Oda üst araç çubuğu görünmüyor")
        self.kontrol(not s.locator("#geri").is_visible(), "Oda'da Geri al düğmesi gizlenmedi")
        sahne_b = self.kutu(s.locator("#sahne"))
        oda_b = self.kutu(s.locator("#oda-ekran"))
        self.kontrol(oda_b["width"] >= sahne_b["width"] - 2 and oda_b["height"] >= sahne_b["height"] - 2,
                     f"Oda tam ekran doldurmuyor: oda={oda_b}, sahne={sahne_b}")
        self.kontrol(self.bekle(lambda: "Ayşe olarak yaz" in (s.locator("#oda-gir").get_attribute("placeholder") or "")),
                     "IP'den tanınan ad yazma kutusu ipucunda görünmüyor")
        self.kontrol(s.locator(".oda-bos").is_visible(), "boş Oda karşılama yazısı görünmüyor")
        self.duzen(s, "oda boş")
        self.foto(s, "01-bos")

        # 2) @ etiket menüsü (açılma, süzme, Enter ile seçim) + IP'den otomatik gönderen
        gir = s.locator("#oda-gir")
        gir.click()
        s.keyboard.type("@")
        menu = s.locator("#oda-etiket-menu.acik")
        self.kontrol(self.bekle(lambda: menu.is_visible()), "@ yazınca etiket menüsü açılmadı")
        menu_txt = menu.inner_text()
        self.kontrol("Hermes" in menu_txt and "Ali" in menu_txt and "Ayşe" in menu_txt,
                     f"@ menüsü katılımcıları eksik: {menu_txt!r}")
        s.keyboard.type("her")
        # "her" hem varsayılan ajanı hem @herkes'i bulur (herkes sonradan eklendi); başı eşleşen ajan önce gelir
        self.kontrol(self.bekle(lambda: menu.locator(".oda-etiket-oge").count() == 2), "@her süzmesi çalışmadı")
        self.kontrol(menu.locator(".oda-etiket-oge").first.inner_text().startswith("@Hermes"),
                     f"@her süzmesinde ilk aday Hermes değil: {menu.inner_text()!r}")
        s.keyboard.type("m")
        self.kontrol(self.bekle(lambda: menu.locator(".oda-etiket-oge").count() == 1), "@herm süzmesi tek adaya inmedi")
        s.keyboard.press("Enter")
        self.kontrol(not menu.is_visible(), "@ seçimi sonrası menü kapanmadı")
        self.kontrol(gir.input_value() == "@Hermes ", f"@ seçimi yanlış eklendi: {gir.input_value()!r}")
        s.keyboard.type("API şemasını gözden geçirebilir misin?")
        s.keyboard.press("Enter")
        self.kontrol(self.bekle(lambda: len(self.oda_mesajlar()) == 1), "Oda mesajı gönderilmedi")
        ilk = self.oda_mesajlar()[0]
        self.kontrol(ilk["kim"] == "Ayşe" and ilk["tur"] == "insan" and ilk["kime"] == "Hermes",
                     f"IP tanıma veya @kime çıkarımı yanlış: {ilk}")
        self.kontrol(s.locator(".oda-msj .oda-mention", has_text="@Hermes").count() == 1,
                     "@Hermes metin içinde vurgulanmadı")

        # 3) Ajan yanıtı (/api/oda) + canlı SSE + Yanıtla + insan mesajıyla sayaç sıfırlama
        kod, aj, _ = sv.api("api/oda", {   # kaynak=kopru: köprünün otomatik yanıtı gibi (tur sayar)
            "kim": "Hermes", "tur": "ajan", "kaynak": "kopru", "kime": "Ayşe", "etiket": "karar",
            "metin": "Şema onaylandı 25 ocak https://example.com/sema",
        })
        self.kontrol(kod == 201 and aj.get("ajan_zincir") == 1, f"ajan Oda mesajı başarısız: {kod} {aj}")
        aj_msj = s.locator(f".oda-msj.ajan.e-karar[data-oid='{aj['id']}']")
        aj_msj.wait_for()
        self.kontrol(aj_msj.locator(".oda-etk.karar", has_text="Karar").count() == 1, "Karar etiketi görünmüyor")
        self.kontrol(aj_msj.locator("a[href='https://example.com/sema']").count() == 1, "Oda linki tıklanabilir değil")
        self.kontrol(self.bekle(lambda: "1/4" in s.locator("#oda-tur").inner_text()), f"ajan tur sayacı 1/4 değil: {s.locator('#oda-tur').inner_text()}")

        aj_msj.hover()
        aj_msj.locator(".oda-aks button", has_text="Yanıtla").click()
        self.kontrol(s.locator("#oda-yanit-bar.acik").is_visible(), "Yanıtla çubuğu açılmadı")
        s.keyboard.type("Harika, teşekkürler!")
        s.locator("#oda-gonder").click()
        self.kontrol(self.bekle(lambda: s.locator(".oda-alinti", has_text="Hermes").count() == 1),
                     "yanıt alıntısı ekranda görünmüyor")
        self.kontrol(self.bekle(lambda: "0/4" in s.locator("#oda-tur").inner_text()),
                     "insan mesajı ajan tur sayacını sıfırlamadı")
        self.foto(s, "02-sohbet")

        # 4) Duraklatma ve 6-tur kota koruması
        dur = s.locator("#oda-duraklat")
        dur.click()
        self.kontrol(self.bekle(lambda: "Devam ettir" in (dur.text_content() or "")), "Duraklat düğmesi Devam ettir olmadı")
        self.kontrol(s.locator("#oda-tur.durdu").count() == 1, "duraklatma uyarısı #oda-tur'da görünmüyor")
        self.kontrol(s.locator("#sekmeler .sekme", has_text="Oda").locator(".rozet.kritik").count() == 1,
                     "duraklatılınca Oda sekmesinde ! rozeti çıkmadı")
        self.kontrol(self.bekle(lambda: s.locator("#oda-kilit-bar.acik", has_text="duraklatıldı").is_visible()),
                     "duraklatılınca yazma kutusunun üstünde tek bilgi satırı çıkmadı")
        kod_eng, j_eng, _ = sv.api("api/oda", {"kim": "Hermes", "tur": "ajan", "metin": "Duraklatılmışken gitmemeli"})
        self.kontrol(kod_eng == 400 and "duraklatıldı" in str(j_eng).lower(),
                     f"duraklatılmışken ajan engellenmedi: {kod_eng} {j_eng}")
        self.foto(s, "03-duraklat")

        dur.click()
        self.kontrol(self.bekle(lambda: "Duraklat" in (dur.text_content() or "")), "Devam ettir oda kilidini açmadı")
        self.kontrol(s.locator("#sekmeler .sekme", has_text="Oda").locator(".rozet.kritik").count() == 0,
                     "devam ettirilince ! rozeti kalkmadı")

        # 4 ardışık otomatik ajan mesajı -> tur kilidi -> tek bilgi satırı -> Devam ettir ile aç
        for i in range(1, 5):
            k_i, _, _ = sv.api("api/oda", {"kim": "Hermes", "tur": "ajan", "kaynak": "kopru", "metin": f"Kota turu {i}"})
            self.kontrol(k_i == 201, f"kota turu {i} beklenmedik hata: {k_i}")
        self.kontrol(self.bekle(lambda: "4/4" in (s.locator("#oda-tur").text_content() or "") and "Devam ettir" in (dur.text_content() or "")),
                     "4 ajan turunda tur kilidi UI'da görünmedi")
        kilit_bar = s.locator("#oda-kilit-bar.acik")
        self.kontrol(self.bekle(lambda: kilit_bar.is_visible() and "üst üste 4" in kilit_bar.inner_text()),
                     "tur kilidinde yazma kutusunun üstünde bilgi satırı çıkmadı")
        k_7, j_7, _ = sv.api("api/oda", {"kim": "Hermes", "tur": "ajan", "kaynak": "kopru", "metin": "5. tur engellenmeli"})
        self.kontrol(k_7 == 400 and j_7.get("kod") == "tur_kilidi", f"5. ajan turu engellenmedi: {k_7} {j_7}")
        self.foto(s, "03b-tur-kilidi")
        kilit_bar.locator("button", has_text="Devam ettir").click()
        self.kontrol(self.bekle(lambda: "0/4" in s.locator("#oda-tur").inner_text()), "Devam ettir kota sayacını sıfırlamadı")
        self.kontrol(self.bekle(lambda: not s.locator("#oda-kilit-bar").is_visible()), "kilit açılınca bilgi satırı kalkmadı")

        # 5) → Kart: Oda mesajını Ajanlar havuzuna kart yap (ayrı sütun açmaz)
        aj_msj = s.locator(f".oda-msj[data-oid='{aj['id']}']")
        aj_msj.hover()
        aj_msj.locator(".oda-aks button", has_text="→ Kart").click()
        self.kontrol(self.bildirim(s, "ajanlar"), "→ Kart sonrası bildirim çıkmadı")
        s.keyboard.press("1")
        self.kontrol(self.bekle(lambda: self.kart_bul("Şema onaylandı") is not None), "→ Kart kartı oluşturmadı")
        self.kontrol(not any(x["ad"] == "Ajanlar" for x in sv.durum()["tahtalar"]["gorev"]["sutunlar"]),
                     "→ Kart görev tahtasında Ajanlar sütunu açmamalı")
        kart = self.kart_bul("Şema onaylandı")
        self.kontrol(kart is not None and kart.get("sutun") == "ajanlar" and kart.get("kaynak") == "Hermes" and kart.get("tarih") == "25 Ocak",
                     f"→ Kart beklenen kartı üretmedi: {kart}")

        # 6) Mesaj silme + sayfa yenilemede kalıcılık
        s.keyboard.press("5")
        s.locator("#oda-ekran.on").wait_for()
        once_n = len(self.oda_mesajlar())
        son_msj = s.locator(".oda-msj").last
        son_msj.hover()
        son_msj.locator(".oda-aks button.sil").click()
        self.kontrol(self.bekle(lambda: len(self.oda_mesajlar()) == once_n - 1), "Oda mesajı silinemedi")
        self.duzen(s, "oda dolu")
        s.reload(wait_until="domcontentloaded")
        s.wait_for_selector("#baglanti.canli", state="attached")
        if s.locator("#sekmeler .sekme.on", has_text="Oda").count() == 0:
            s.locator("#sekmeler .sekme", has_text="Oda").click()
        self.kontrol(self.bekle(lambda: s.locator(".oda-msj").count() == once_n - 1),
                     "yenileyince Oda mesajları kalıcı gelmedi")

        # 7) 390px mobil görünüm: taşmama, sekmeler, dokunmatik düğmeler ve @ menüsü
        m = self.sayfa(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True)
        m.locator("#sekmeler .sekme", has_text="Oda").tap()
        m.locator("#oda-ekran.on").wait_for()
        r = self.duzen(m, "oda mobil")
        self.kontrol(not r["yatayTasma"], "390px mobilde Oda sayfası yana taşıyor")
        for sek in m.locator("#sekmeler .sekme").all():
            g = sek.bounding_box()
            self.kontrol(g and g["x"] >= 0 and g["x"] + g["width"] <= 391, f"390px mobilde sekme taşıyor: {sek.inner_text()}")
        for sel, isim in (("#oda-gir", "yazma kutusu"), ("#oda-gonder", "Gönder düğmesi"), ("#oda-duraklat", "Duraklat düğmesi")):
            g = self.kutu(m.locator(sel))
            self.kontrol(g["x"] >= 0 and g["x"] + g["width"] <= 391, f"390px mobilde {isim} taşıyor: {g}")
        aks_btn = m.locator(".oda-msj").first.locator(".oda-aks button", has_text="→ Kart")
        aks_op = float(m.locator(".oda-msj").first.locator(".oda-aks").evaluate("e => getComputedStyle(e).opacity"))
        self.kontrol(aks_op >= 0.99, f"dokunmatikte .oda-aks görünür değil (opacity={aks_op})")
        ag = self.kutu(aks_btn)
        self.kontrol(ag["x"] + ag["width"] <= 391, f"390px mobilde → Kart düğmesi taşıyor: {ag}")

        # Mobilde @ menüsü taşmadan açılır ve dokunarak seçilir
        mgir = m.locator("#oda-gir")
        mgir.scroll_into_view_if_needed()
        mgir.tap()
        m.keyboard.type("@")
        mmenu = m.locator("#oda-etiket-menu.acik")
        self.kontrol(self.bekle(lambda: mmenu.is_visible()), "mobilde @ menüsü açılmadı")
        mmg = self.kutu(mmenu)
        self.kontrol(mmg["x"] >= 0 and mmg["x"] + mmg["width"] <= 391, f"390px mobilde @ menüsü taşıyor: {mmg}")
        mmenu.locator(".oda-etiket-oge", has_text="@Hermes").tap()
        self.kontrol(self.bekle(lambda: mgir.input_value() == "@Hermes "),
                     f"mobilde @ menü seçimi çalışmadı: {mgir.input_value()!r}")
        m.keyboard.type("mobilden selam")
        m.locator("#oda-gonder").tap()
        self.kontrol(self.bekle(lambda: any("mobilden selam" in x["metin"] for x in self.oda_mesajlar())),
                     "mobilde Oda mesajı gönderilemedi")
        self.foto(m, "04-mobil")


# ---------------------------------------------------------------- (k) ortak kota izleme barı

class Kota(Persona):
    ad = "kota"
    baslik = "Ortak kota barı: çoklu sağlayıcı, renk/bayat/haftalık-0, açılır kutu, canlı SSE ve 1280/980/390px"
    sunucu_env = {
        "KHIPU_KOTA_HESAPLAR": (
            "claude-1:claude:Claude-1,"
            "claude-2:claude:Claude-2,"
            "agy-1:antigravity:AGY-1,"
            "agy-2:antigravity:AGY-2,"
            "codex-1:codex:Codex-1,"
            "codex-2:codex:Codex-2,"
            "codex-3:codex:Codex-3"
        ),
        "KHIPU_KOTA_BAYAT_SN": "900",
    }

    def __init__(self, pw, tarayici, cikti, goster):
        super().__init__(pw, tarayici, cikti, goster)
        # Sunucu açılmadan önce kota.json'a eski (bayat) bir kayıt koy: sunucu taze POST'ları simdi() ile damgalar
        simdi = int(time.time())
        bayat_kayit = {
            "hesaplar": [{
                "id": "codex-2", "etiket": "Codex-2", "saglayici": "codex", "durum": "ok",
                "bes_saat": {"kalan": 91, "sifirlama": simdi + 7200},
                "haftalik": {"kalan": 80, "sifirlama": simdi + 259200},
                "guncellendi": simdi - 1800,
            }]
        }
        with open(os.path.join(self.sunucu.veri, "kota.json"), "w", encoding="utf-8") as f:
            json.dump(bayat_kayit, f, ensure_ascii=False)

    def _pop_icerde(self, s, vw, vh):
        b = s.locator("#kota-pop").bounding_box()
        return (
            b is not None
            and b["width"] > 120
            and b["x"] >= 0
            and b["y"] >= 0
            and b["x"] + b["width"] <= vw + 1
            and b["y"] + b["height"] <= vh + 1
        )

    def senaryo(self):
        sv = self.sunucu
        simdi = int(time.time())

        # Anonim örnek kartlar ve ajan notu (tahta canlı ve dengeli görünsün)
        for sutun_ad, metin, renk in (
            ("Ali", "API şema dokümantasyonu", "sari"),
            ("Ayşe", "Önbellek süre testi", "yesil"),
            ("Can", "CI boru hattı güncellemesi", "mavi"),
            ("Ortak", "Sürüm kontrol listesi", "sari"),
        ):
            sv.islem(tip="kart_ekle", tahta="gorev", sutun=sv.sutun_id("gorev", sutun_ad), metin=metin, renk=renk)
        sv.islem(tip="kart_ekle", tahta="gorev", sutun="askida", metin="Yük testi senaryosu", renk="sari")
        sv.islem(tip="kart_ekle", tahta="gorev", sutun="bitti", metin="Kota barı tasarımı", renk="yesil")
        sv.islem(tip="serit_ekle", kim="Hermes", metin="Kota izleme uç noktaları doğrulandı", seviye="bilgi")

        # 5 taze hesap gönder; codex-2 kota.json'dan bayat (>900 sn), codex-3 ön-kayıtlı çevrimdışı kalır
        kod, j, _ = sv.api("api/kota", {
            "mod": "birlestir",
            "hesaplar": [
                {
                    "id": "claude-1", "etiket": "Claude-1", "saglayici": "claude", "durum": "ok",
                    "bes_saat": {"kalan": 78, "sifirlama": simdi + 8100},
                    "haftalik": {"kalan": 64, "sifirlama": simdi + 302400},
                    "ek_pencereler": [{"ad": "Sonnet", "kalan": 84, "sifirlama": simdi + 302400}],
                },
                {
                    "id": "claude-2", "etiket": "Claude-2", "saglayici": "claude", "durum": "ok",
                    "bes_saat": {"kalan": 86, "sifirlama": simdi + 9000},
                    "haftalik": {"kalan": 0, "sifirlama": simdi + 172800},
                },
                {
                    "id": "agy-1", "etiket": "AGY-1", "saglayici": "antigravity", "durum": "ok",
                    "bes_saat": {"kalan": 72, "sifirlama": simdi + 10800},
                    "haftalik": None,
                    "ek_pencereler": [{"ad": "Claude (AGY)", "kalan": 0, "sifirlama": simdi + 10800}],
                },
                {
                    "id": "agy-2", "etiket": "AGY-2", "saglayici": "antigravity", "durum": "ok",
                    "bes_saat": {"kalan": 34, "sifirlama": simdi + 5400},
                    "haftalik": None,
                },
                {
                    "id": "codex-1", "etiket": "Codex-1", "saglayici": "codex", "durum": "ok",
                    "bes_saat": {"kalan": 12, "sifirlama": simdi + 3600},
                    "haftalik": {"kalan": 58, "sifirlama": simdi + 259200},
                },
            ],
        })
        self.kontrol(kod == 200, f"POST /api/kota başarısız: {kod} {j}")

        # 1) Masaüstü 1280x800: birleşik araç çubuğunda tek Kota kapsülü + 3 sağlayıcı özeti
        s = self.sayfa(viewport={"width": 1280, "height": 800})
        tetik = s.locator("#kota-tetik")
        self.kontrol(tetik.is_visible(), "#kota-tetik görünmüyor")
        self.kontrol(tetik.locator(".kt-grup").count() == 3,
                     f"3 sağlayıcı özeti beklenirken {tetik.locator('.kt-grup').count()} görünüyor")
        self.kontrol(tetik.locator(".kt-grup[data-saglayici='claude'] .kt-yuz").text_content() == "64%",
                     "Claude özet yüzdesi 64% değil")
        self.kontrol(tetik.locator(".kt-grup[data-saglayici='claude'] .kt-uyari").count() == 1,
                     "Claude'daki %0 hesap için uyarı noktası görünmüyor")
        self.kontrol(tetik.locator(".kt-grup[data-saglayici='antigravity'] .kt-yuz").text_content() == "72%",
                     "Antigravity özet yüzdesi 72% değil")
        self.kontrol(tetik.locator(".kt-grup[data-saglayici='antigravity'] .kt-uyari").count() == 1,
                     "Antigravity'deki %0 ek havuz için uyarı noktası görünmüyor")
        self.kontrol(tetik.locator(".kt-grup[data-saglayici='codex'] .kt-yuz").text_content() == "12%",
                     "Codex özet yüzdesi 12% değil")
        self.kontrol("k-kirmizi" in (tetik.locator(".kt-grup[data-saglayici='codex']").get_attribute("class") or ""),
                     "Codex kritik 12% kırmızı değil")

        r_masa = self.duzen(s, "kota masaüstü 1280")
        self.kontrol(not r_masa["yatayTasma"], "1280px'te sayfa yana taşıyor")
        self.foto(s, "00-masaustu-kapali")

        # 2) Masaüstü hover -> #kota-pop viewport içinde, 7 hesap ayrı ayrı + 5 saatlik + haftalık + sıfırlama + ek pencere
        tetik.hover()
        pop = s.locator("#kota-pop")
        pop.wait_for(state="visible", timeout=2000)
        self.kontrol(self._pop_icerde(s, 1280, 800), "masaüstü hover #kota-pop viewport dışına taşıyor")
        self.kontrol(pop.locator(".kp-hesap").count() == 7,
                     f"panelde 7 ayrı hesap beklenirken {pop.locator('.kp-hesap').count()} görünüyor")
        self.kontrol(pop.locator(".kp-grup").count() == 3, "panelde 3 sağlayıcı grubu yok")

        beklenen = {
            "claude-1": ("k-yesil", "64%", "canli"),
            "claude-2": ("k-kirmizi", "0%", "canli"),
            "agy-1": ("k-yesil", "72%", "canli"),
            "agy-2": ("k-sari", "34%", "canli"),
            "codex-1": ("k-kirmizi", "12%", "canli"),
            "codex-2": ("k-bilinmiyor", "bilinmiyor", "bayat"),
            "codex-3": ("k-bilinmiyor", "bilinmiyor", "bilinmiyor"),
        }
        for kid, (sinif, yazi, durum) in beklenen.items():
            kart = pop.locator(f".kp-hesap[data-kid='{kid}']")
            self.kontrol(kart.count() == 1, f"panelde hesap kartı yok: {kid}")
            cls = kart.get_attribute("class") or ""
            txt = (kart.locator(".kp-yuz").text_content() or "").strip()
            drm = kart.get_attribute("data-durum") or ""
            self.kontrol(sinif in cls and txt == yazi and drm == durum,
                         f"{kid} beklenmedik durum: class={cls!r}, yuz={txt!r}, durum={drm!r}")
        self.kontrol(pop.locator(".kp-hesap[data-kid='codex-2'] .kp-durum.bayat").count() == 1,
                     "bayat hesapta bayat rozeti görünmüyor")
        self.kontrol(pop.locator(".kp-hesap[data-kid='agy-1'] .kp-ek-nokta").count() == 1,
                     "tükenen ek havuz için .kp-ek-nokta görünmüyor")
        self.kontrol(pop.locator(".kp-hesap[data-kid='claude-1'] .kp-ek-nokta").count() == 0,
                     "dolu ek havuzda gereksiz .kp-ek-nokta var")

        ptxt = pop.inner_text()
        for parca in ("Claude-1", "5s", "78%", "7g", "64%", "↻", "Sonnet",
                      "Haftalık doldu", "Havuz", "Claude (AGY)"):
            self.kontrol(parca in ptxt, f"kota paneli eksik içerik ({parca}): {ptxt[:260]!r}")
        self.foto(s, "01-masaustu-pop")

        # Escape ile kapatma + klavye focus ile tekrar açma
        s.keyboard.press("Escape")
        self.kontrol(self.bekle(lambda: not pop.is_visible()), "Escape #kota-pop'u kapatmadı")
        tetik.focus()
        pop.wait_for(state="visible", timeout=2000)
        self.kontrol(self._pop_icerde(s, 1280, 800), "klavye focus #kota-pop viewport dışına taşıyor")
        s.keyboard.press("Escape")
        self.kontrol(self.bekle(lambda: not pop.is_visible()), "klavye focus sonrası Escape #kota-pop'u kapatmadı")

        # 3) Canlı SSE güncellemesi: .ekle içinde yarım yazı ve odak kaybolmadan #kota-tetik yenilenir
        ekle = self.sutun_kutusu(s, 0).locator(".ekle")
        ekle.click()
        s.keyboard.type("yarım kalan kota notu")
        kod2, _, _ = sv.api("api/kota", {
            "mod": "birlestir",
            "hesaplar": [{
                "id": "codex-1", "etiket": "Codex-1", "saglayici": "codex", "durum": "ok",
                "bes_saat": {"kalan": 68, "sifirlama": simdi + 10800},
                "haftalik": {"kalan": 74, "sifirlama": simdi + 259200},
            }],
        })
        self.kontrol(kod2 == 200, f"canlı POST /api/kota başarısız: {kod2}")
        cdx = tetik.locator(".kt-grup[data-saglayici='codex']")
        self.kontrol(self.bekle(lambda: (cdx.locator(".kt-yuz").text_content() or "").strip() == "68%"
                                and "k-yesil" in (cdx.get_attribute("class") or "")),
                     "canlı SSE güncellemesi #kota-tetik'i yenilemedi")
        self.kontrol(ekle.input_value() == "yarım kalan kota notu", "SSE kota güncellemesi .ekle yazısını sildi")
        self.kontrol(s.evaluate("() => document.activeElement.classList.contains('ekle')"),
                     "SSE kota güncellemesi .ekle odağını bozdu")

        # 4) Tablet 980x800: taşma ve çakışma yok
        t = self.sayfa(viewport={"width": 980, "height": 800})
        t.locator("#kota-tetik").wait_for(state="visible")
        r_tab = self.duzen(t, "kota tablet 980")
        self.kontrol(not r_tab["yatayTasma"], "980px tablette sayfa yana taşıyor")
        t.locator("#kota-tetik").focus()
        t.locator("#kota-pop").wait_for(state="visible", timeout=2000)
        self.kontrol(self._pop_icerde(t, 980, 800), "980px tablette #kota-pop viewport dışına taşıyor")
        t.keyboard.press("Escape")
        self.foto(t, "02-tablet")

        # 5) Mobil 390x844 (dokunmatik): sıfır yatay sayfa taşması, >=19.5px hedef, dokunarak açılır/kapanır
        m = self.sayfa(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True)
        m.locator("#kota-tetik").wait_for(state="visible")
        r_mob = self.duzen(m, "kota mobil 390")
        self.kontrol(not r_mob["yatayTasma"], "390px mobilde sayfa yana taşıyor")
        self.kontrol(not r_mob["kucukHedef"], f"390px mobilde küçük dokunma hedefi: {r_mob['kucukHedef'][:3]}")
        m.locator("#kota-tetik").tap()
        mpop = m.locator("#kota-pop")
        mpop.wait_for(state="visible", timeout=2000)
        self.kontrol(self._pop_icerde(m, 390, 844), "390px mobilde #kota-pop viewport dışına taşıyor")
        self.kontrol("5s" in mpop.inner_text() and "7g" in mpop.inner_text(),
                     "mobilde #kota-pop içeriği eksik")
        self.foto(m, "03-mobil-pop")
        m.keyboard.press("Escape")
        self.kontrol(self.bekle(lambda: not mpop.is_visible()), "mobilde Escape #kota-pop'u kapatmadı")
        self.foto(m, "04-mobil")


PERSONALAR = [IlkKez, Klavye, Telefon, IkiKisi, Dosyaci, Planlayici, Ajan, Kaos, Karalama, Oda, Kota]


@atexit.register
def _artiklari_kapat():
    for p in list(Sunucu.acik):
        try:
            p.kill()
        except OSError:
            pass


def tarayici_ac(pw, gizli):
    """Playwright'ın beklediği Chromium yoksa kurulu başka bir Chromium sürümünü dener."""
    try:
        return pw.chromium.launch(headless=gizli)
    except Exception as h:
        import glob
        kok = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.join(
            os.environ.get("LOCALAPPDATA", os.path.expanduser("~/.cache")), "ms-playwright")
        adaylar = sorted(glob.glob(os.path.join(kok, "chromium-*", "chrome-*", "chrome.exe"))
                         + glob.glob(os.path.join(kok, "chromium-*", "chrome-*", "chrome"))
                         + glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-*/chrome")))
        if not adaylar:
            raise h
        return pw.chromium.launch(headless=gizli, executable_path=adaylar[-1])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-p", "--persona", help="virgülle: " + ",".join(p.ad for p in PERSONALAR))
    ap.add_argument("--cikti", help="ekran görüntüsü ve günlük dizini")
    ap.add_argument("--goster", action="store_true", help="tarayıcıyı görünür aç")
    ap.add_argument("--json", help="sonuçları bu dosyaya da yaz")
    a = ap.parse_args()
    secim = [p for p in PERSONALAR if not a.persona or p.ad in a.persona.split(",")]
    cikti = a.cikti or tempfile.mkdtemp(prefix="khipu-persona-")
    os.makedirs(cikti, exist_ok=True)
    sonuclar = []
    with sync_playwright() as pw:
        tarayici = tarayici_ac(pw, not a.goster)
        for P in secim:
            p = P(pw, tarayici, cikti, a.goster)
            print(f"-- {p.ad}: {p.baslik}", flush=True)
            p.calistir()
            durum = "GEÇTİ" if not p.basarisiz else "KALDI"
            print(f"   {durum} ({p.sure:.1f} sn)")
            for b in p.basarisiz:
                print("   x " + b)
            for u in p.ux:
                print("   ~ " + u)
            for n in p.notlar:
                print("     " + n.replace("\n", "\n     "))
            sonuclar.append({"persona": p.ad, "gecti": not p.basarisiz, "basarisiz": p.basarisiz, "ux": p.ux})
        tarayici.close()
    gecen = sum(1 for r in sonuclar if r["gecti"])
    print(f"\n{gecen}/{len(sonuclar)} persona geçti. Ekran görüntüleri: {cikti}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(sonuclar, f, ensure_ascii=False, indent=1)
    return 0 if gecen == len(sonuclar) else 1


if __name__ == "__main__":
    sys.exit(main())
