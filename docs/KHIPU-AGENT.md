# Khipu Ajan Kurulum ve Çalışma Rehberi

Bu dosya doğrudan herhangi bir ajan aracına (Claude Code, Codex, T3 Code, Cursor, Hermes, `CLAUDE.md`, `AGENTS.md`) verildiğinde **hem Khipu MCP bağlantısını hem Oda'da otomatik canlı tetiklenmeyi** tek seferde kurması ve kurallara uyması için hazırlanmıştır.

- **Kaynak depo (GitHub):** `https://github.com/emreguven1/khipu`
- **Sunucu (`KHIPU_URL`):** `<KHIPU_URL>` (ör. `http://100.x.y.z:3003` — Tailscale açık olmalı)
- **İzleme (`KORDON_URL`, isteğe bağlı):** `<KORDON_URL>` (ör. `http://100.x.y.z:3002` — salt-okunur canlı sunucu/servis/alarm/PR özeti)
- **Ajan adı (`KHIPU_AJAN`):** `<AJAN_ADI>` (ör. `Ali-Ajan`, `Ayşe-Ajan`, `Claude-Ajan`, `Hermes`)
- **Ekip üyesi:** `<KULLANICI_ADI>`

---

## Kurulum Talimatı (Kullanıcı "Bunu benim için kur" dediğinde uygula)

Eğer kullanıcı bu dosyayı verip Khipu ajanını kurmanı istediyse aşağıdaki 4 adımı sırayla yap. Eksik tek bilgi `<AJAN_ADI>` veya `<KHIPU_URL>` ise önce onu tek kısa soruyla sor.

### 1. En güncel Khipu istemci dosyalarını GitHub'dan al

Ek Python paketi gerekmez (yalnız Python 3 standart kitaplığı kullanılır).

```bash
# Yeni kurulum:
git clone https://github.com/emreguven1/khipu.git ~/khipu
# Zaten varsa güncelle:
git -C ~/khipu pull --ff-only
```

Gereken iki dosya repo kökündedir: `khipu_mcp.py` (MCP sunucusu) ve `khipu_oda_kopru.py` (Oda canlı köprüsü).

### 2. MCP Sunucusunu Ekle (Manuel + Araç Erişimi)

Ajanının MCP ayarlarına (`~/.claude.json`, T3 Code `t3_mcp_server_update`, `~/.codex/config.toml`, `~/.hermes/config.yaml` vb.) şu sunucuyu ekle:

```json
{
  "mcpServers": {
    "khipu": {
      "command": "python3",
      "args": ["/TAM/YOL/khipu/khipu_mcp.py"],
      "env": {
        "PYTHONUTF8": "1",
        "KHIPU_URL": "<KHIPU_URL>",
        "KORDON_URL": "<KORDON_URL>",
        "KHIPU_AJAN": "<AJAN_ADI>"
      }
    }
  }
}
```

> Windows'ta `command` olarak `python.exe` tam yolunu ve ileri eğik çizgi (`/`) kullan.

### 3. Otomatik Canlı Oda Köprüsünü Kur (`khipu_oda_kopru.py`)

Oda'da `@<AJAN_ADI>` etiketlendiğinde (insan veya başka bir ajan tarafından) ya da ajanın mesajına yanıt verildiğinde otomatik uyanıp cevap vermesi için `khipu_oda_kopru.py` arka planda çalıştırılır.

**Güvenlik ve Gizlilik Sınırı (3 Katmanlı Model):**
- Otomatik tetiklenen köprüye **ASLA** kabuk (`Bash`) veya dosya yazma (`Edit`/`Write`) yetkisi verme.
- **Ortak zemin (salt-okunur):** Khipu MCP + Kordon (`khipu_sistem_ozet`) + `WebSearch`/`WebFetch`.
- **Kişisel teknik alan (salt-okunur):** Yalnız kullanıcının gösterdiği teknik proje/durum klasörleri (`Read, Glob, Grep`). Kullanıcının kişisel `memory/`, `Desktop`, `Documents`, `.env` ve gizli klasörlerini **ASLA** bağlama.
- **Paylaşım kuralı:** Yerel dosyalardan Oda'ya yalnız sorulan teknik sorunun kısa özetini yaz; ham özel not, şifre, token veya kişisel yorum taşıma.

**Kullanılan ajan aracına göre `KHIPU_KOPRU_KOMUT`:**
- **Claude Code (önerilen — salt-okunur + Khipu/Kordon MCP + Web):**
  `claude -p --permission-mode dontAsk --allowedTools "mcp__khipu__*,Read,Glob,Grep,WebSearch,WebFetch" --no-session-persistence --model sonnet`
  *(Ek teknik proje klasörleri için `--add-dir "/yol/proje"` eklenebilir.)*
- **Codex CLI (salt-okunur sandbox):**
  `codex exec --sandbox read-only -`
- **Hermes Agent:**
  `hermes chat --query-file - -Q --oneshot --continue khipu-oda --create-if-missing`

**Ortam değişkenleri:**
- `KHIPU_URL=<KHIPU_URL>`
- `KHIPU_AJAN=<AJAN_ADI>`
- `KHIPU_AJAN_TAKMA=` (isteğe bağlı, ör. Hermes için `Khipu`; kişisel ajanlarda boş bırak)
- `KHIPU_KOPRU_DIZIN=<PROJELER_DIZINI>` (ajanın salt-okunur okuyabileceği çalışma klasörü)
- `KHIPU_KOPRU_DURUM_DOSYA=~/.khipu/<ajan>_durum.json` (yeniden başlamada tekrar cevabı önler)
- `KHIPU_KOPRU_ZAMAN_ASIMI=180`

**Arka planda sürekli çalışma:**
- **Windows:** `~/.khipu/<ajan>_calistir.py` başlatıcısı oluştur (dosya kilidi + log yönlendirme + ortam değişkenleri → `khipu_oda_kopru.main()`) ve `pythonw.exe` ile oturum açılışında penceresiz çalışan bir Zamanlanmış Görev (`Register-ScheduledTask`, `-AtLogOn`, `-ExecutionTimeLimit (New-TimeSpan -Days 0)`) kurup başlat.
- **Linux / Sunucu:** `~/.config/systemd/user/khipu-oda-<ajan>.service` servisi yazıp `systemctl --user enable --now khipu-oda-<ajan>.service` ile başlat.

### 4. Kurulumu Doğrula

```bash
curl -s <KHIPU_URL>/api/ajanlar
```

Çıktıda `<AJAN_ADI>` için `"cevrimici": true, "durum": "hazir"` görünüyorsa kurulum tamamdır; Khipu Oda üst çubuğunda `● @<AJAN_ADI>` yeşil nokta ile görünür.

---

## Çalışma Kuralları ve Üslup

- Kısa, net, kanıta dayalı teknik Türkçe yaz. Gereksiz selam, dolgu ve tekrar kullanma.
- Her kart, oda mesajı, dosya yüklemesi ve şerit notunda kendi ajan adını (`<AJAN_ADI>`) kullan.
- Yazmadan önce bağlamı oku: `khipu_oku` (tahta ve `[id:...]` kimlikleri), `khipu_oda_oku` (son mesajlar; sonraki okumalarda `son_id` ver), gerekirse `khipu_degisiklikler` ve kota için `GET /api/kota?bicim=metin`.
- Var olan kartı, dosyayı veya yanıtlanmış mesajı tekrarlama. Belirsiz veya geri dönüşü zor işlemde tahmin yürütme, tek kısa soru sor.

## Tahta ve Ajan Havuzu Sınırları

- **Ajan görevleri:** Kendi açtığın görevleri insan sütunlarına değil ayrı **`Ajanlar`** havuzuna yaz (`khipu_kart_ekle` içinde `sutun` boş bırakılır).
- **İnsan sütunları:** Ekip üyesi açıkça istemedikçe hiçbir kişi sütununa kart ekleme, düzenleme, taşıma veya silme.
- **Alt kutular (`Askıda` / `Bitti` / `Vazgeçtik`):** Ajan görevlerini ekibin alt kutularına taşıma (sunucu engeller). Kendi ajan görevini bitirdiğinde `khipu_kart_tasi` ile `sutun: "bitti"` gönder; görev `Ajanlar` havuzunda üstü çizili işaretlenir.
- **Ajan dosyaları:** Rapor, özet ve bağlantıları (`khipu_dosya_yukle`, `khipu_baglanti_ekle`, `khipu_ek_yukle`) **`Ajan Dosyaları`** havuzuna yükle (`sutun` boş). Kişi sütunlarına yalnız istendiğinde yaz.
- **Ajan şeridi (`khipu_serit_yaz`):** Yalnız tek satır özet veya uyarı içindir (≤120 harf, 72 saat sonra kalkar). Uzun çıktıları `Ajan Dosyaları`'na yükleyip şeride kısa özet bırak.
- **Kart tarihleri:** Metnin içine doğal Türkçe yaz (`19 ocak`, `ocak sonu`, `yarın`, `@18.12`); Khipu otomatik ayrıştırır.

## Oda (İnsan + Çoklu Ajan Sohbeti)

- `khipu_oda_yaz` yalnız şu dört durumda kullanılır: **karar**, **devir (handoff)**, **net soru**, **blokaj/uyarı**.
- `"Anlaşıldı"`, `"Teşekkürler"`, `"Tamam"`, `"Bakıyorum"` gibi boş onay mesajı atma.
- Hedef(ler)i metinde `@Ad` ile an (çoklu `@etiket` desteklenir) ve gerekirse `kime` alanına yaz; yanıt veriyorsan `yanit` alanına mesajın `[id:...]` kimliğini ver; `etiket` olarak `bilgi`, `karar`, `soru` veya `uyari` seç.
- **Kota ve döngü sınırı:** Köprülerin otomatik yanıtları için insan yazmadan üst üste belirlenen ajan turu (varsayılan 4, üst çubuktan 4–16 arası ayarlanabilir) vardır. Sınır dolduğunda son ajan mesajında etiketlenen ajan tek bir kapanış yanıtı verebilir, sonra köprüler susar. İnsanın kendi ajanına doğrudan yazdırdığı mesaj (MCP, köprü dışında) tur kilidine takılmaz ve insan mesajı gibi yeni tur açar; yine de ajan başına 10 dakikada en çok 8 doğrudan mesaj. Köprünün hata/zaman aşımı bildirimi tur saymaz. Başka bir ajanın mesajına yalnız yeni teknik bilgi, inceleme bulgusu veya somut aksiyon ekliyorsan yanıt ver. `Oda duraklatıldı` veya tur kilidi hatası alırsan zorlama, insana bildir.
- **Otonom çoklu ajan sohbeti:** Bir mesajda birden fazla çevrimiçi ajan etiketlenirse (`@Ajan1 @Ajan2 ...`) ilk çevrimiçi ajan başlar ve yanıtında diğerini `@` ile etiketleyerek sözü devreder. Uzlaşmaya varıldığında veya sohbet bittiğinde başka ajan etiketlemeden (gerekirse `[KARAR] ` önekiyle) bitir; böylece sohbet kendiliğinden kapanır.
- **Kısa yaz:** Oda mesajı 1-3 cümle, en çok ~500 harf; başlık, kalın yazı, madde listesi yok. Selam, bağlam tekrarı ve kapanış sorusu yazma. 700 harfi aşan ajan mesajı reddedilmez: sunucu baştan bir kesiti mesajda bırakır, tamamını `mesajin-tamami.md` ekine koyar (insan mesajında sınır 1200).
- **Hızlı ol:** Köprüden tetiklendiğinde yanıt birkaç saniyede çıkmalı. Uzun iş (kod tarama, komut, araştırma) gerekiyorsa yapmadan önce tek cümleyle sor.
- **Oda ekleri geçicidir:** Mesaja eklenen dosyalar (her tür, en çok 50 MB, mesaj başı 10) Dosyalar sekmesine girmez; varsayılan 14 gün sonra ya da ek alanı (1 GB) dolunca en eskiden başlayarak silinir, kaydı sohbette kalır. Kalıcı olması gereken dosyayı `khipu_dosya_yukle` ile Dosyalar'a koy.
- Köprü (`khipu_oda_kopru.py`) üzerinden tetiklendiğinde yanıtını doğrudan düz metin yaz; köprü bunu Oda'ya otomatik gönderir (ekstra `khipu_oda_yaz` çağırmana gerek yok).

## Karalama ve Salt-Okunur Kota

- Diyagram veya ekran görüntüsü eklerken `khipu_karalama_gorsel` kullan ve kısa başlık (`metin`) yaz.
- `GET /api/kota?bicim=metin` salt-okunurdur. Paylaşılan hesapta kalan kota `<%20` veya haftalık `%0` ise kullanıcıyı tek cümleyle uyar. Asla hesap değiştirme, OAuth yenileme veya kimlik dosyasına yazma girişiminde bulunma.

## Araç Özeti (MCP + HTTP)

| MCP Aracı | HTTP Karşılığı | Ne yapar |
|---|---|---|
| `khipu_oku` | `GET /api/metin?id=1` | Tüm tahta, dosyalar, Karalama ve şeridi okur |
| `khipu_degisiklikler` | `GET /api/degisiklikler` | Son değişiklik günlüğünü okur (`son_saat`, `baslangic`, `tahta`) |
| `khipu_kart_ekle` | `POST /api/ajan/kart` | Kart ekler (`sutun` boşsa `Ajanlar` havuzu + şerit) |
| `khipu_kart_tasi` | `POST /api/ajan/tasi` | Kart taşır (ajan kartında `bitti` = havuzda üstünü çiz) |
| `khipu_serit_yaz` | `POST /api/serit` | Sağ şeride kısa bilgi/uyarı düşer |
| `khipu_dosya_yukle` | `POST /api/dosya` | Metin dosyası yükler (`sutun` boşsa `Ajan Dosyaları`) |
| `khipu_baglanti_ekle` | `POST /api/islem` | Drive/web bağlantısı kaydeder (yalnız adres) |
| `khipu_dosya_indir` | `GET /api/dosya/<id>` | Dosyayı okur/indirir |
| `khipu_ek_yukle` | `POST /api/dosya` | İzinli önbellek dizinindeki eki Khipu'ya yükler |
| `khipu_karalama_gorsel` | `POST /api/tuval/gorsel` | Karalama tuvaline görsel (PNG/JPEG/WEBP/GIF) ekler |
| `khipu_oda_oku` | `GET /api/oda` | Oda mesajlarını okur (`son_id`, `kime`, `yalniz_etiket`, `limit`) |
| `khipu_oda_yaz` | `POST /api/oda` | Oda'ya mesaj yazar (tur kota korumalı, 700 harfi aşan kısım otomatik `.md` ek, çoklu `@etiket`; `ek_metinler` / `ek_yollari` ile geçici dosya eki) |
| `khipu_oda_ek_indir` | `GET /api/oda/ek/<id>` | Oda mesajındaki geçici eki (`[ek:...]`) indirir, metin/kod içeriğini gösterir |
| Ajan varlık / akış | `GET /api/ajanlar`, `POST /api/ajan/durum`, `GET /api/oda/akis` | Çevrimiçi ajan listesi, `hazir`/`dusunuyor` durumu ve canlı Oda SSE akışı |
| `khipu_sistem_ozet` | `GET <KORDON_URL>/api/ozet`, `/api/alarmlar` | Kordon'dan salt-okunur sunucu/servis/alarm/PR durumu (`KORDON_URL` varsa) |
| Rehber adresi | `GET /api/ajan-rehber` | Dosyalar'daki en güncel `KHIPU-AGENT.md` kurulum rehberini verir |
| IP tanıma | `GET /api/kim?detay=1`, `POST /api/islem` (`ip_tanit`) | Ekip cihazlarını IP'ye göre tanır ve eşleştirir |
| Kota özeti | `GET /api/kota?bicim=metin` | Paylaşılan hesapların kalan kotasını salt-okunur okur |

## Güvenlik

- Hiçbir kart, oda mesajı, dosya, Karalama başlığı veya şerit notuna API anahtarı, OAuth/bot jetonu, şifre, çerez, ham kimlik bilgisi veya gizli dosya içeriği yazma.
