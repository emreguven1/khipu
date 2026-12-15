#!/usr/bin/env python3
"""Khipu salt-okunur çoklu-hesap kota toplayıcısı (yalnız standart kitaplık).

Birden çok makinedeki mevcut oturum kimlik dosyalarını SALT-OKUNUR biçimde okuyup
sağlayıcı kullanım uçlarından yalnız sayısal kalan kota yüzdelerini ve sıfırlama
zamanlarını toplar; ham jeton, e-posta, çerez veya ham yanıt gövdesi olmadan
temizlenmiş özeti Khipu `POST /api/kota` ucuna gönderir.

GÜVENLİK İLKELERİ:
- Claude (.credentials.json) ve Codex (auth.json) kimlik dosyalarını ASLA
  değiştirmez, yenilemez veya kopyalamaz. Süresi dolmuşsa `auth_expired` bildirir.
- Antigravity (acp_token.json / antigravity-oauth-token) için Google erişim
  jetonu takasını YALNIZ BELLEKTE yapar; diskteki dosyaya asla yazmaz.
- Yalnız sabit kodlu HTTPS sağlayıcı alan adlarına bağlanır; HTTP yönlendirmeleri
  (3xx) engellenir, yanıtlar 64 KiB ve 10 sn ile sınırlıdır.
- HTTP 429 yanıtlarında üstel geri çekilme (5 dk -> 15 dk -> 30 dk) uygular.

Kullanım:
  python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --kuru
  python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --tek
  python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --surekli
"""
import argparse
import datetime
import json
import math
import os
import pathlib
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UST_ZAMAN_ASIMI = 10
KHIPU_ZAMAN_ASIMI = 15
UST_MAX_YANIT = 64 * 1024
EN_AZ_ARALIK_SN = 300
GERI_CEKILME_SN = (300, 900, 1800)  # 5 dk -> 15 dk -> 30 dk

IZINLI_UST_HOSTLAR = frozenset({
    "api.anthropic.com",
    "chatgpt.com",
    "oauth2.googleapis.com",
    "cloudcode-pa.googleapis.com",
})

CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CODEX_USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
AGY_LOAD_URL = "https://cloudcode-pa.googleapis.com/v1internal:loadCodeAssist"
AGY_MODELS_URL = "https://cloudcode-pa.googleapis.com/v1internal:fetchAvailableModels"

_GIZLI_RX = re.compile(
    r"(@|\beyJ[A-Za-z0-9_-]{6,}|\bsk-[A-Za-z0-9_-]{6,}|\bya29\.[A-Za-z0-9._-]{6,}|"
    r"\bAIza[A-Za-z0-9_-]{8,}|\bBearer\s+\S+|\b(?:\d{1,3}\.){3}\d{1,3}\b)"
)
KOTA_ID_RX = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def temiz_hesap_id(ham):
    """Hesap kimliğini Khipu sunucusunun KOTA_ID_RX kuralına uyarlar; geçersizse None."""
    s = str(ham or "").strip().lower()
    if not s:
        return None
    if KOTA_ID_RX.fullmatch(s):
        return s
    s = re.sub(r"[^a-z0-9_-]+", "-", s).strip("-_")[:32]
    s = re.sub(r"^[^a-z0-9]+", "", s)
    return s if KOTA_ID_RX.fullmatch(s) else None


class UstIstekHatasi(Exception):
    """Ham yanıt/jeton taşımayan, yalnız güvenli durum kodu içeren hata."""

    def __init__(self, neden, http_kod=None, retry_after=None):
        super().__init__(neden)
        self.neden = neden
        self.http_kod = http_kod
        self.retry_after = retry_after


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Tüm 3xx yönlendirmelerini engeller (SSRF / jeton sızıntısı koruması)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "Yönlendirme engellendi", headers, fp)


_UST_ACICI = urllib.request.build_opener(NoRedirectHandler())


def _yuzde_sinirla(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    if not math.isfinite(f):
        return None
    return int(round(max(0.0, min(100.0, f))))


def _kalan_yuzde_kullanilandan(used):
    if isinstance(used, bool) or not isinstance(used, (int, float)):
        return None
    f = float(used)
    if not math.isfinite(f):
        return None
    return int(round(max(0.0, min(100.0, 100.0 - f))))


def zaman_coz(v):
    """ISO-8601 metnini veya Unix epoch'u saniye int'e çevirir; epoch-0/geçersiz -> None."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        if not math.isfinite(f):
            return None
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
            return None
    return None


def _temiz_etiket(s, max_len=24, varsayilan="Model"):
    t = "".join(c for c in str(s or "") if ord(c) >= 32)
    t = " ".join(t.split())[:max_len]
    if not t or _GIZLI_RX.search(t):
        return varsayilan
    return t


def _retry_after_coz(headers):
    if not headers:
        return None
    ham = headers.get("Retry-After")
    if not ham:
        return None
    ham = str(ham).strip()
    if ham.isdigit():
        return max(EN_AZ_ARALIK_SN, min(3600, int(ham)))
    return None


def ust_url_denetle(url):
    p = urllib.parse.urlparse(str(url or ""))
    host = (p.hostname or "").lower()
    if p.scheme.lower() != "https" or host not in IZINLI_UST_HOSTLAR:
        raise UstIstekHatasi("probe_failed")


def ust_http_json(url, *, metod="GET", basliklar=None, govde_bayt=None, acici=None, zaman_asimi=UST_ZAMAN_ASIMI):
    """Allowlist + yönlendirme engeli + 64 KiB sınır + 10 sn zaman aşımı ile JSON okur."""
    ust_url_denetle(url)
    req = urllib.request.Request(url, data=govde_bayt, headers=dict(basliklar or {}), method=metod)
    op = acici or _UST_ACICI
    try:
        with op.open(req, timeout=zaman_asimi) as resp:
            ham = resp.read(UST_MAX_YANIT + 1)
            if len(ham) > UST_MAX_YANIT:
                raise UstIstekHatasi("probe_failed")
            try:
                return json.loads(ham.decode("utf-8", "replace"))
            except ValueError:
                raise UstIstekHatasi("probe_failed")
    except urllib.error.HTTPError as e:
        kod = getattr(e, "code", None)
        ra = _retry_after_coz(getattr(e, "headers", None))
        if kod in (401, 403):
            raise UstIstekHatasi("auth_expired", http_kod=kod)
        if kod == 429:
            raise UstIstekHatasi("rate_limited", http_kod=kod, retry_after=ra)
        if kod == 400 and urllib.parse.urlparse(url).hostname == "oauth2.googleapis.com":
            raise UstIstekHatasi("auth_expired", http_kod=kod)
        raise UstIstekHatasi("probe_failed", http_kod=kod, retry_after=ra)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise UstIstekHatasi("probe_failed")


def _dosya_json_oku(yol):
    p = pathlib.Path(os.path.expanduser(str(yol or "")))
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None


# ---------- sağlayıcı yanıt ayrıştırıcıları ----------

def _claude_pencere_coz(p):
    if not isinstance(p, dict):
        return None
    u = p.get("utilization")
    if u is None:
        return None
    kalan = _kalan_yuzde_kullanilandan(u)
    if kalan is None:
        return None
    return {
        "kalan": kalan,
        "sifirlama": zaman_coz(p.get("resets_at") or p.get("resetsAt")),
    }


def claude_yanit_coz(veri):
    """Anthropic /api/oauth/usage yanıtını Khipu pencere biçimine çevirir.

    Ultra hesaplarda `five_hour` null olabilir; `seven_day` yine de okunur.
    """
    if not isinstance(veri, dict):
        raise UstIstekHatasi("probe_failed")
    bes_saat = _claude_pencere_coz(veri.get("five_hour"))
    haftalik = _claude_pencere_coz(veri.get("seven_day"))

    ek = []
    # İsteğe bağlı model bazlı sınırlar (seven_day_sonnet, seven_day_opus vb.)
    for k, v in veri.items():
        if len(ek) >= 4:
            break
        if isinstance(k, str) and k.startswith("seven_day_") and isinstance(v, dict):
            w = _claude_pencere_coz(v)
            if w is not None:
                model_ad = k[len("seven_day_"):].replace("_", " ").strip().title()
                ek.append({"ad": _temiz_etiket(model_ad, 24, "Model"), "kalan": w["kalan"], "sifirlama": w["sifirlama"]})

    # İsteğe bağlı `limits` dizisi
    limits = veri.get("limits")
    if isinstance(limits, list):
        for item in limits:
            if len(ek) >= 4:
                break
            if not isinstance(item, dict):
                continue
            w = _claude_pencere_coz(item)
            if w is not None:
                ad = item.get("name") or item.get("label") or item.get("model") or item.get("id") or "Model"
                ek.append({"ad": _temiz_etiket(ad, 24, "Model"), "kalan": w["kalan"], "sifirlama": w["sifirlama"]})

    if bes_saat is None and haftalik is None and not ek:
        raise UstIstekHatasi("probe_failed")
    return {"bes_saat": bes_saat, "haftalik": haftalik, "ek_pencereler": ek}


def _codex_pencere_coz(w, simdi_z):
    if not isinstance(w, dict):
        return None, None
    u = w.get("used_percent")
    if u is None and w.get("remaining_percent") is not None:
        kalan = _yuzde_sinirla(w.get("remaining_percent"))
    else:
        kalan = _kalan_yuzde_kullanilandan(u)
    if kalan is None:
        return None, None
    rst = zaman_coz(w.get("reset_at"))
    if rst is None:
        ra = w.get("reset_after_seconds")
        if not isinstance(ra, bool) and isinstance(ra, (int, float)) and math.isfinite(float(ra)) and float(ra) > 0:
            rst = int(simdi_z + float(ra))
    lws = w.get("limit_window_seconds")
    if isinstance(lws, bool) or not isinstance(lws, (int, float)) or not math.isfinite(float(lws)):
        lws = None
    else:
        lws = int(lws)
    return {"kalan": kalan, "sifirlama": rst}, lws


def codex_yanit_coz(veri, simdi_z=None):
    """ChatGPT /backend-api/wham/usage yanıtını Khipu pencere biçimine çevirir.

    Pencereler `limit_window_seconds` değerine göre sınıflandırılır:
      <= 21600 sn (<= 6 saat) -> bes_saat
      >= 86400 sn (>= 1 gün)  -> haftalik (ör. Pro 200'de primary_window = 604800 sn!)
    """
    if not isinstance(veri, dict):
        raise UstIstekHatasi("probe_failed")
    simdi_z = int(time.time()) if simdi_z is None else int(simdi_z)
    rl = veri.get("rate_limit") if isinstance(veri.get("rate_limit"), dict) else veri

    bes_saat = None
    haftalik = None
    ek = []

    pencereler = [
        ("primary", rl.get("primary_window")),
        ("secondary", rl.get("secondary_window")),
    ]
    for rol, ham_w in pencereler:
        if not isinstance(ham_w, dict):
            continue
        w, lws = _codex_pencere_coz(ham_w, simdi_z)
        if w is None:
            continue
        if lws is not None and lws <= 21600:
            if bes_saat is None:
                bes_saat = w
            elif len(ek) < 4:
                ek.append({"ad": "Kısa pencere", "kalan": w["kalan"], "sifirlama": w["sifirlama"]})
        elif lws is not None and lws >= 86400:
            if haftalik is None:
                haftalik = w
            elif len(ek) < 4:
                ek.append({"ad": "Uzun pencere", "kalan": w["kalan"], "sifirlama": w["sifirlama"]})
        else:
            # Süre bilgisi yoksa rol bazlı yedek eşleme
            if rol == "primary" and bes_saat is None:
                bes_saat = w
            elif rol == "secondary" and haftalik is None:
                haftalik = w
            elif len(ek) < 4:
                ek.append({"ad": "Pencere", "kalan": w["kalan"], "sifirlama": w["sifirlama"]})

    if bes_saat is None and haftalik is None and not ek:
        raise UstIstekHatasi("probe_failed")
    return {"bes_saat": bes_saat, "haftalik": haftalik, "ek_pencereler": ek}


def _agy_havuz_ozet(ogeler):
    if not ogeler:
        return None
    min_kalan = min(o["kalan"] for o in ogeler)
    dar_rst = [o["sifirlama"] for o in ogeler if o["kalan"] == min_kalan and o["sifirlama"] is not None]
    tum_rst = [o["sifirlama"] for o in ogeler if o["sifirlama"] is not None]
    rst = min(dar_rst) if dar_rst else (min(tum_rst) if tum_rst else None)
    return {"kalan": min_kalan, "sifirlama": rst}


def antigravity_yanit_coz(veri):
    """Cloud Code `fetchAvailableModels` yanıtından Gemini + isteğe bağlı Claude havuzlarını çıkarır.

    Epoch-0 (`1970-01-01T00:00:00Z`) veya geçersiz `resetTime` değerleri düşürülür (`None`).
    """
    if not isinstance(veri, dict):
        raise UstIstekHatasi("probe_failed")
    modeller_ham = veri.get("models")
    if isinstance(modeller_ham, dict):
        ciftler = list(modeller_ham.items())
    elif isinstance(modeller_ham, list):
        ciftler = [(m.get("id") or m.get("name") or "", m) for m in modeller_ham if isinstance(m, dict)]
    else:
        raise UstIstekHatasi("probe_failed")

    gemini_havuz = []
    claude_havuz = []
    diger_havuz = []

    for mid, bilgi in ciftler:
        if not isinstance(bilgi, dict):
            continue
        qi = bilgi.get("quotaInfo") or bilgi.get("quota_info")
        if not isinstance(qi, dict):
            continue
        rf = qi.get("remainingFraction")
        if rf is None:
            rf = qi.get("remaining_fraction")
        if isinstance(rf, bool) or not isinstance(rf, (int, float)) or not math.isfinite(float(rf)):
            continue
        kalan = _yuzde_sinirla(float(rf) * 100.0)
        if kalan is None:
            continue
        rst = zaman_coz(qi.get("resetTime") or qi.get("reset_time"))
        ad_birlesik = f"{mid} {bilgi.get('displayName') or ''}".lower()
        kayit = {"kalan": kalan, "sifirlama": rst}
        if "gemini" in ad_birlesik:
            gemini_havuz.append(kayit)
        elif "claude" in ad_birlesik:
            claude_havuz.append(kayit)
        else:
            diger_havuz.append(kayit)

    bes_saat = _agy_havuz_ozet(gemini_havuz) or _agy_havuz_ozet(diger_havuz)
    ek = []
    cl = _agy_havuz_ozet(claude_havuz)
    if cl is not None:
        if bes_saat is None:
            bes_saat = cl
        else:
            ek.append({"ad": "Claude (AGY)", "kalan": cl["kalan"], "sifirlama": cl["sifirlama"]})

    if bes_saat is None:
        raise UstIstekHatasi("probe_failed")
    return {"bes_saat": bes_saat, "haftalik": None, "ek_pencereler": ek}


# ---------- sağlayıcı sorgulayıcıları (salt-okunur) ----------

def _claude_sorgula(hesap, http_fn=ust_http_json, simdi_z=None):
    simdi_z = int(time.time()) if simdi_z is None else int(simdi_z)
    ham = _dosya_json_oku(hesap.get("kimlik_dosyasi"))
    if not isinstance(ham, dict):
        raise UstIstekHatasi("offline")
    oauth = ham.get("claudeAiOauth") if isinstance(ham.get("claudeAiOauth"), dict) else ham
    token = str(oauth.get("accessToken") or oauth.get("access_token") or "").strip()
    if not token:
        raise UstIstekHatasi("auth_expired")
    bitis = oauth.get("expiresAt")
    if bitis is None:
        bitis = oauth.get("expires_at")
    if bitis is not None and not isinstance(bitis, bool) and isinstance(bitis, (int, float)):
        bf = float(bitis)
        if math.isfinite(bf):
            b_sn = int(bf // 1000) if bf > 10**11 else int(bf)
            if b_sn <= 0 or b_sn <= simdi_z:
                raise UstIstekHatasi("auth_expired")

    veri = http_fn(
        CLAUDE_USAGE_URL,
        metod="GET",
        basliklar={
            "Authorization": f"Bearer {token}",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-code/2.1.273",
            "Accept": "application/json",
        },
    )
    return claude_yanit_coz(veri)


def _codex_sorgula(hesap, http_fn=ust_http_json, simdi_z=None):
    simdi_z = int(time.time()) if simdi_z is None else int(simdi_z)
    ham = _dosya_json_oku(hesap.get("kimlik_dosyasi"))
    if not isinstance(ham, dict):
        raise UstIstekHatasi("offline")
    tokens = ham.get("tokens") if isinstance(ham.get("tokens"), dict) else ham
    token = str(tokens.get("access_token") or tokens.get("accessToken") or "").strip()
    if not token:
        raise UstIstekHatasi("auth_expired")
    hesap_id = str(hesap.get("hesap_id") or tokens.get("account_id") or ham.get("account_id") or "").strip()

    basliklar = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "OpenAI-Beta": "codex-1",
        "Originator": "Codex Desktop",
    }
    if hesap_id:
        basliklar["Chatgpt-Account-Id"] = hesap_id

    veri = http_fn(CODEX_USAGE_URL, metod="GET", basliklar=basliklar)
    return codex_yanit_coz(veri, simdi_z=simdi_z)


def _antigravity_sorgula(hesap, http_fn=ust_http_json, bellek_onbellek=None, simdi_z=None):
    """Yalnız bellekte Google access_token takası yapar; diskteki kimlik dosyasına ASLA yazmaz."""
    simdi_z = int(time.time()) if simdi_z is None else int(simdi_z)
    ham = _dosya_json_oku(hesap.get("kimlik_dosyasi"))
    if not isinstance(ham, dict):
        raise UstIstekHatasi("offline")

    aid = hesap["id"]
    token = ""
    if bellek_onbellek is not None:
        kayit = bellek_onbellek.get(aid)
        if kayit and kayit.get("bitis", 0) > simdi_z + 60 and kayit.get("token"):
            token = kayit["token"]

    tok = ham.get("token") if isinstance(ham.get("token"), dict) else ham

    if not token:
        disk_token = str(
            tok.get("access_token") or tok.get("accessToken")
            or ham.get("access_token") or ham.get("accessToken") or ""
        ).strip()
        disk_bitis = zaman_coz(
            tok.get("expiry") or tok.get("expires_at") or tok.get("expiresAt") or tok.get("expiry_date")
            or ham.get("expiry") or ham.get("expires_at") or ham.get("expiresAt") or ham.get("expiry_date")
        )
        if disk_token and disk_bitis and disk_bitis > simdi_z + 60:
            token = disk_token

    if not token:
        refresh = str(
            tok.get("refresh_token") or tok.get("refreshToken")
            or ham.get("refresh_token") or ham.get("refreshToken") or ""
        ).strip()
        cid = str(
            tok.get("client_id") or tok.get("clientId")
            or ham.get("client_id") or ham.get("clientId") or ""
        ).strip()
        csec = str(
            tok.get("client_secret") or tok.get("clientSecret")
            or ham.get("client_secret") or ham.get("clientSecret") or ""
        ).strip()
        if not refresh or not cid:
            raise UstIstekHatasi("auth_expired")
        form = {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": cid,
        }
        if csec:
            form["client_secret"] = csec
        govde = urllib.parse.urlencode(form).encode("utf-8")
        yanit = http_fn(
            GOOGLE_TOKEN_URL,
            metod="POST",
            basliklar={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            govde_bayt=govde,
        )
        if not isinstance(yanit, dict):
            raise UstIstekHatasi("probe_failed")
        token = str(yanit.get("access_token") or "").strip()
        if not token:
            raise UstIstekHatasi("auth_expired")
        try:
            omur = int(yanit.get("expires_in") or 3000)
        except (TypeError, ValueError):
            omur = 3000
        if bellek_onbellek is not None:
            bellek_onbellek[aid] = {"token": token, "bitis": simdi_z + max(120, omur)}

    ortak_baslik = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "antigravity/1.0",
    }
    load_govde = json.dumps({
        "metadata": {
            "ideType": "IDE_UNSPECIFIED",
            "platform": "PLATFORM_UNSPECIFIED",
            "pluginType": "GEMINI",
        }
    }).encode("utf-8")
    load_res = http_fn(AGY_LOAD_URL, metod="POST", basliklar=ortak_baslik, govde_bayt=load_govde)
    proje = load_res.get("cloudaicompanionProject") if isinstance(load_res, dict) else None
    if isinstance(proje, dict):
        proje = proje.get("id")
    proje_id = str(proje or "").strip()

    models_govde = json.dumps({"project": proje_id} if proje_id else {}).encode("utf-8")
    models_res = http_fn(AGY_MODELS_URL, metod="POST", basliklar=ortak_baslik, govde_bayt=models_govde)
    return antigravity_yanit_coz(models_res)


# ---------- geri çekilme (429 backoff) ----------

class GeriCekilme:
    """Hesap başına 429 üstel geri çekilme yöneticisi (5 dk -> 15 dk -> 30 dk)."""

    def __init__(self, adimlar=GERI_CEKILME_SN):
        self.adimlar = tuple(adimlar)
        self._durum = {}  # id -> {"adim": int, "kadar": int}

    def bekleniyor_mu(self, aid, simdi_z=None):
        simdi_z = int(time.time()) if simdi_z is None else int(simdi_z)
        k = self._durum.get(aid)
        return bool(k and simdi_z < k["kadar"])

    def basarili(self, aid):
        self._durum.pop(aid, None)

    def sinir_asildi(self, aid, retry_after=None, simdi_z=None):
        simdi_z = int(time.time()) if simdi_z is None else int(simdi_z)
        onceki = self._durum.get(aid)
        adim = min(len(self.adimlar) - 1, (onceki["adim"] + 1) if onceki else 0)
        bekle = self.adimlar[adim]
        if retry_after is not None:
            bekle = max(bekle, int(retry_after))
        self._durum[aid] = {"adim": adim, "kadar": simdi_z + bekle}
        return bekle


# ---------- toplama ve gönderim ----------

def hesap_topla(hesap, *, http_fn=ust_http_json, bellek_onbellek=None, geri_cekilme=None, simdi_z=None):
    """Tek hesap için temizlenmiş Khipu kota kaydı döndürür (asla sır içermez)."""
    simdi_z = int(time.time()) if simdi_z is None else int(simdi_z)
    aid = temiz_hesap_id(hesap.get("id"))
    if not aid:
        return None
    sag = str(hesap.get("saglayici") or "").strip().lower()
    sag = {"anthropic": "claude", "gemini": "antigravity", "agy": "antigravity",
           "openai": "codex", "chatgpt": "codex"}.get(sag, sag)
    if sag not in ("claude", "antigravity", "codex"):
        return None
    etiket = _temiz_etiket(hesap.get("etiket") or aid[:24], 24, aid[:24])
    taban = {
        "id": aid,
        "etiket": etiket,
        "saglayici": sag,
        "durum": "bilinmiyor",
        "neden": None,
        "bes_saat": None,
        "haftalik": None,
        "ek_pencereler": [],
    }
    if "sira" in hesap and hesap.get("sira") is not None and not isinstance(hesap.get("sira"), bool):
        try:
            sr = int(hesap["sira"])
            if 0 <= sr <= 9999:
                taban["sira"] = sr
        except (TypeError, ValueError):
            pass

    if geri_cekilme is not None and geri_cekilme.bekleniyor_mu(aid, simdi_z=simdi_z):
        taban["neden"] = "rate_limited"
        return taban

    try:
        hesap_temiz = {**hesap, "id": aid}
        if sag == "claude":
            sonuc = _claude_sorgula(hesap_temiz, http_fn=http_fn, simdi_z=simdi_z)
        elif sag == "codex":
            sonuc = _codex_sorgula(hesap_temiz, http_fn=http_fn, simdi_z=simdi_z)
        elif sag == "antigravity":
            sonuc = _antigravity_sorgula(hesap_temiz, http_fn=http_fn, bellek_onbellek=bellek_onbellek, simdi_z=simdi_z)
        else:
            raise UstIstekHatasi("unsupported")
        if geri_cekilme is not None:
            geri_cekilme.basarili(aid)
        taban["durum"] = "ok"
        taban["neden"] = None
        taban["bes_saat"] = sonuc.get("bes_saat")
        taban["haftalik"] = sonuc.get("haftalik")
        taban["ek_pencereler"] = sonuc.get("ek_pencereler") or []
        return taban
    except UstIstekHatasi as h:
        if h.neden == "rate_limited" and geri_cekilme is not None:
            geri_cekilme.sinir_asildi(aid, retry_after=h.retry_after, simdi_z=simdi_z)
        taban["durum"] = "bilinmiyor"
        taban["neden"] = h.neden
        return taban
    except Exception:
        taban["durum"] = "bilinmiyor"
        taban["neden"] = "probe_failed"
        return taban


def payload_olustur(ayar, *, http_fn=ust_http_json, bellek_onbellek=None, geri_cekilme=None, simdi_z=None):
    hesaplar = []
    gorulen = set()
    for h in (ayar.get("hesaplar") or [])[:32]:
        if not isinstance(h, dict) or not h.get("id"):
            continue
        kayit = hesap_topla(
            h, http_fn=http_fn, bellek_onbellek=bellek_onbellek,
            geri_cekilme=geri_cekilme, simdi_z=simdi_z,
        )
        if kayit is None or kayit["id"] in gorulen:
            continue
        gorulen.add(kayit["id"])
        hesaplar.append(kayit)
    return {"mod": "birlestir", "hesaplar": hesaplar}


def jeton_coz(ayar):
    env_j = (os.environ.get("KHIPU_KOTA_JETON") or os.environ.get("KHIPU_KOTA_TOKEN") or "").strip()
    if env_j:
        return env_j
    j = str(ayar.get("jeton") or "").strip()
    if j:
        return j
    for yol in (
        os.environ.get("KHIPU_KOTA_JETON_DOSYA") or "",
        ayar.get("jeton_dosyasi") or "",
    ):
        yol = str(yol).strip()
        if not yol:
            continue
        p = pathlib.Path(os.path.expanduser(yol))
        if p.is_file():
            try:
                v = p.read_text(encoding="utf-8").strip()
                if v:
                    return v
            except OSError:
                pass
    return ""


def khipu_gonder(khipu_url, govde, jeton=""):
    hedef = str(khipu_url or "").rstrip("/") + "/api/kota"
    p = urllib.parse.urlparse(hedef)
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        raise RuntimeError("Geçersiz Khipu URL")
    veri = json.dumps(govde, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    basliklar = {"Content-Type": "application/json; charset=utf-8"}
    if jeton:
        basliklar["Authorization"] = f"Bearer {jeton}"
        basliklar["X-Kota-Jeton"] = jeton
    req = urllib.request.Request(hedef, data=veri, headers=basliklar, method="POST")
    try:
        with _UST_ACICI.open(req, timeout=KHIPU_ZAMAN_ASIMI) as resp:
            ham = resp.read(UST_MAX_YANIT)
            return json.loads(ham.decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Khipu gönderimi başarısız: HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("Khipu sunucusuna ulaşılamadı")


def ayar_oku(yol):
    p = pathlib.Path(os.path.expanduser(str(yol)))
    if not p.is_file():
        raise RuntimeError(f"Ayar dosyası bulunamadı: {p}")
    try:
        veri = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise RuntimeError("Ayar dosyası okunamadı veya geçersiz JSON")
    if not isinstance(veri, dict):
        raise RuntimeError("Ayar dosyası JSON nesnesi olmalı")
    return veri


def main(argv=None):
    p = argparse.ArgumentParser(description="Khipu salt-okunur çoklu-hesap kota toplayıcısı")
    p.add_argument(
        "--ayar",
        default=str(pathlib.Path.home() / ".config" / "khipu-kota" / "ayar.json"),
        help="Ayar JSON dosyası yolu",
    )
    mod = p.add_mutually_exclusive_group()
    mod.add_argument("--kuru", action="store_true", help="Khipu'ya göndermeden yalnız temiz JSON özeti yazdır")
    mod.add_argument("--tek", action="store_true", help="Tek sefer topla ve Khipu'ya gönder (varsayılan)")
    mod.add_argument("--surekli", action="store_true", help="Aralıklı + rastgele sapmalı sürekli döngü (>=300 sn)")
    p.add_argument("--aralik", type=int, default=None, help="Sürekli döngü aralığı (saniye, en az 300)")
    args = p.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    ayar = ayar_oku(args.ayar)
    khipu_url = os.environ.get("KHIPU_URL", "").strip() or str(ayar.get("khipu_url") or "http://127.0.0.1:3003")
    jeton = jeton_coz(ayar)
    aralik = max(EN_AZ_ARALIK_SN, int(args.aralik or ayar.get("aralik_sn") or EN_AZ_ARALIK_SN))
    bellek_onbellek = {}
    geri_cekilme = GeriCekilme()

    if args.kuru:
        govde = payload_olustur(ayar, bellek_onbellek=bellek_onbellek, geri_cekilme=geri_cekilme)
        print(json.dumps(govde, ensure_ascii=False, indent=2))
        return 0

    if not args.surekli:
        govde = payload_olustur(ayar, bellek_onbellek=bellek_onbellek, geri_cekilme=geri_cekilme)
        sonuc = khipu_gonder(khipu_url, govde, jeton=jeton)
        print(json.dumps({"ok": bool(sonuc.get("ok")), "gonderilen": len(govde["hesaplar"])}, ensure_ascii=False))
        return 0

    while True:
        try:
            govde = payload_olustur(ayar, bellek_onbellek=bellek_onbellek, geri_cekilme=geri_cekilme)
            sonuc = khipu_gonder(khipu_url, govde, jeton=jeton)
            print(
                json.dumps({"z": int(time.time()), "ok": bool(sonuc.get("ok")), "gonderilen": len(govde["hesaplar"])}, ensure_ascii=False),
                flush=True,
            )
        except Exception as h:
            print(f"[kota-toplayici] hata: {h}", file=sys.stderr, flush=True)
        sapma = random.uniform(5.0, 35.0)
        time.sleep(aralik + sapma)


if __name__ == "__main__":
    raise SystemExit(main())
