# Khipu

Küçük ekipler için dış bağımlılığı olmayan, sezgisel ortak beyaz tahta. Adını And uygarlığının düğümlü ip kayıt sistemi *khipu*'dan alır: tüm ekip durumunu ağır arayüzler yerine tek bakışta okunan sade düğümlerde toplamak için tasarladık.

> **English Summary:** Khipu is a zero-dependency shared whiteboard for small teams and their AI agents, built with Python 3 stdlib, vanilla HTML/CSS/SVG/JS, single-JSON persistence, and SSE real-time sync inside a 128 MB read-only Docker container. It combines a 10-card-per-column board, Turkish natural-language deadline parsing, a file & link vault, an infinite diagram canvas, a quota-capped human+agent room, Telegram integration with zero extra mobile apps, a 12-tool stdio MCP server, and a read-only multi-account quota monitor.

![Khipu ana tahta: kişi sütunları, alt kutularda kaynak kişi etiketi, kota özeti ve ajan şeridi](docs/ekran-tahta.png)

## Neden Khipu'yu Yaptık?

Küçük bir ekip olarak Notion, Jira ve Slack gibi araçları her kurduğumuzda aynı döngüyü yaşadık: verimliliği artırması gereken araçlar bir süre sonra şablon bakımına, bildirim gürültüsüne ve ağır arayüzlere dönüşüp verimliliği öldürmeye başlıyor, ekip de kullanmakta zorlanıp bırakıyor.

Biz de tek bir ilkeden yola çıktık: **yeterli miktarda işlevsellik, verimliliği öldürmeyecek kadar sadelik.** Eğitim gerektirmeyen, açıldığı anda sezgisel biçimde kullanılan bir ofis duvarı tahtası kurduk. Zamanla ortaya çıkan yeni nesil ihtiyaçlarımızı (yapay zekâ ajanları, Hermes, Telegram ve ortak kota takibi) da aynı ölçüde tuttuk: karmaşık ayar ekranları yerine baz seviyedeki gerçek ihtiyacı çözecek kadar ekledik.

1. **Beyaz tahta disiplini (`Kim ne yapıyor`, `Ortak hedefler`, `Dosyalar`):** Sonsuz backlog birikmesin diye kişi sütunlarına 10 kart sınırı koyduk; dolunca önce bir iş kapanıyor ya da taşınıyor. Tarih seçiciyle uğraşmamak için kartın içine doğal Türkçe yazılan tarihleri (`19 ocak`, `ocak sonu`, `yarın`, `@18.12`) otomatik tanıyan ayrıştırıcı yazdık. `Askıda`, `Bitti` ve `Vazgeçtik` kutularına giden işlerde hangi kişiden geldiği kaybolmasın diye sonuna `· Kişi` etiketi ekledik.
2. **Telegram'dan ekstra uygulama yükü olmadan çalışmak:** Ekibin telefonuna yeni bir uygulama ya da ayrı bir ajan arayüzü daha eklemek istemedik. Zaten gün içinde kullandığımız Telegram üzerinden hem belge ve Drive bağlantısı paylaşabiliyor hem de ajanla (ör. Hermes) doğrudan konuşarak tahtayı yönetebiliyoruz.
3. **Ekip ve ajanlar için ortak alanlar (`Oda` + yalıtılmış ajan havuzları):** Farklı makinelerdeki yerel ajanlar (`Claude Code`, `Codex`, `T3 Code`, `Warp`, `Cursor`) ile sunucudaki ajanların kopuk kalmaması için 5. sekme olarak `Oda`'yı ve 12 araçlı MCP köprüsünü ekledik. Ajanların kendi görev ve dosyaları ekip sütunlarını kirletmesin diye bunları üst çubuktaki tek **Ajanlar** ve **Ajan Dosyaları** düğmelerine ayırdık; ekip üyelerinin `Askıda / Bitti / Vazgeçtik` kutularına karışmalarını da sunucu tarafında engelledik.
4. **Sonsuz şema tuvali (`Karalama`):** Akış çizmek için dış beyaz tahta bağlantıları arasında kaybolmak yerine `karalama.js` ile kenarsız SVG tuvali ekledik. Nesnelere yapışık oklar, çerçeveler ve görseller `/api/metin` çıktısında ajanların da okuyabileceği `"A" → "B"` metnine dönüşüyor.
5. **Salt-okunur ortak kota takibi (`khipu_kota_toplayici.py`):** Paylaşılan Claude, Antigravity (Gemini) ve ChatGPT (Codex) hesapları görünmez biçimde dolup işi yarıda kesince, ayrı bir dashboard açmadan üst araç çubuğunun soluna tek satırlık kota kapsülü ve 3 sütunlu detay paneli ekledik.

## Telegram: Ekstra Uygulama Yükü Olmadan Ajanlarla Konuşmak

Küçük bir ekipte herkesin bilgisayar başında olmadığı anlarda tahta hızla güncelliğini kaybeder. Biz ekibe yeni bir mobil uygulama kurdurmak yerine Telegram'ı doğrudan Khipu'nun ve ajanların doğal arayüzü yaptık:

- **Doğrudan ajanla sohbet (Hermes + MCP):** Telegram grubunda veya özel sohbette ajana normal bir mesaj yazar gibi *"Bu hafta ne teslim var?"*, *"Ayşe'ye önbellek testi ekle yarın"*, *"Şu notu Askıda'ya al"* diyebiliyorsunuz. Ajan `khipu_mcp.py` üzerinden tahtayı okuyup güncelliyor ve tek satır net onay dönüyor.
- **Telefondan tek mesajla Karalama ve Dosyalar'a aktarım:** Telegram'da çektiğiniz bir beyaz tahta fotoğrafını, ekran görüntüsünü veya belgeyi *"karalamaya gönder"* ya da *"dosyalara kaydet"* dediğinizde ajan bunu doğrudan Khipu'ya aktarıyor; tersine Khipu'daki bir raporu Telegram sohbetine dosya eki olarak getirebiliyor.
- **Belge ve bağlantı köprüsü (`khipu_tg.py`):** Ajan kullanmadan doğrudan `/khipu` komutuyla gruba atılan dosyalar (≤20 MB) ve Drive bağlantıları ilgili kişinin `Dosyalar` sütununa düşüyor.
- **Sıfır token tarih hatırlatıcısı (`khipu_hatirlat.py`):** Her sabah hiç LLM çağrısı yapmadan yaklaşan veya geciken açık işleri Telegram'a özetliyor; acil iş yoksa sessiz kalıyor.

## Arayüzden Görünümler

### Ortak Kota Paneli (3 Sağlayıcı, Tek Bakışta)

Üst çubuktaki kompakt `KOTA` kapsülü her sağlayıcıdaki en yüksek kullanılabilir oranı gösterir; tıklandığında ya da üzerine gelindiğinde tüm hesapları Claude, Antigravity (Gemini) ve ChatGPT (Codex) sütunlarında kaydırmasız açar.

![Khipu 3 sütunlu ortak kota paneli](docs/ekran-kota.png)

### Karalama (Sonsuz Şema Tuvali)

Yapışkan notlar, şekiller, çerçeveler, görseller ve nesnelere yapışık oklarla ekip akışlarını doğrudan Khipu içinde çiziyoruz.

![Khipu Karalama sonsuz şema tuvali](docs/ekran-karalama.png)

### Oda (İnsan + Çoklu Ajan Sohbeti)

Ekip üyeleri ve farklı makinelerdeki ajanlar aynı odada `@` etiketleriyle devir, karar ve soru paylaşır. Sunucu taraflı tur kota kilidi (varsayılan 4) ve tek tık **Duraklat** düğmesi ajanların kendi aralarında sonsuz döngüye girmesini önler.

![Khipu Oda insan ve çoklu ajan ortak sohbeti](docs/ekran-oda.png)

## Ortak Kota İzleme: Neden Salt-Okunur ve Proxy'siz?

Paylaşılan yapay zekâ hesaplarını izleyen pek çok araç trafiği bir proxy üzerinden geçirir ya da OAuth oturumlarını kendisi yenileyerek aktif CLI/IDE oturumlarıyla yarışa girer. Khipu'nun kota modeli [`pingdotgg/t3code`](https://github.com/pingdotgg/t3code) içindeki pencere ve yüzde hesaplarından (`packages/shared/src/usageLimits.ts`) esinlenir, ancak bilinçli olarak **yalnız salt-okunur izleme** sınırında kalır:

- **Proxy yok, hesap değiştirme yok, yazma eylemi yok:** Khipu sunucusu hiçbir sağlayıcıya çıkmaz; jeton, çerez veya e-posta saklamaz.
- **Çoklu makine itme (push) modeli:** `khipu_kota_toplayici.py` oturumların bulunduğu makinelerde çalışır, yalnız sayısal kalan yüzde ve sıfırlama zamanını okuyup temizlenmiş JSON'u `POST /api/kota` ucuna gönderir.
- **Oturumlara dokunmayan sorgulama:**
  - **Claude** (`.credentials.json`) ve **Codex** (`auth.json`): Yalnız mevcut erişim jetonuyla `GET` sorgusu yapar; OAuth yenilemesi yapmaz ve kimlik dosyasına yazmaz. Jeton süresi dolduysa `auth_expired` olarak `bilinmiyor` bildirir.
  - **Antigravity / Gemini** (`acp_token.json` veya `antigravity-oauth-token`): Cloud Code `POST loadCodeAssist` + `POST fetchAvailableModels` uçlarını çağırır; erişim jetonu eskidiyse Google `refresh_token` takasını yalnız bellekte yapar, diskteki kimlik dosyasını asla değiştirmez.
- **Doğru dar boğaz gösterimi:** Haftalık kota `%0` olduğunda (5 saatlik pencere yüksek olsa bile) çubuk `%0` kırmızı gösterilir. Ek model havuzlarından biri `%0`'a düşerse küçük kırmızı uyarı noktası belirir. Codex Pro'daki 7 günlük ana pencere `limit_window_seconds` alanına göre haftalık sınıflandırılır; Antigravity'nin `epoch-0` (`1970-01-01`) sıfırlama değerleri elenir.
- **Geçici hata toleransı ve titreşimsiz SSE:** Geçici `rate_limited`, `probe_failed` veya `offline` hatalarında sunucu son geçerli pencereleri koruyup `KHIPU_KOTA_BAYAT_SN` (varsayılan 15 dk) süresini bekler; `auth_expired` ise anında `bilinmiyor` olur. Kota güncellemeleri `D.surum` sayacını artırmadan ve `pano.json` dosyasına dokunmadan yalnız kota bileşenini yeniler; o sırada kart yazan kişinin odağını bozmaz.

> **Açık şeffaflık (belgelenmemiş sağlayıcı uçları):** Toplayıcı Anthropic (`/api/oauth/usage`), ChatGPT/Codex (`/backend-api/wham/usage`) ve Cloud Code (`v1internal:fetchAvailableModels`) tarafındaki belgelenmemiş dahili uçlara bağlanır. Sağlayıcı değişiklikleri bu sorguları kırabilir ve kullanım koşulları açısından gri alan oluşturabilir; bu nedenle sorgulama en az 5 dk aralık, rastgele sapma ve HTTP 429 üstel geri çekilme (5 dk → 15 dk → 30 dk) ile kesinlikle salt-okunur tutulur.

## Güvenlik ve Bağımlılıksız Tasarım

- **Yalnız standart kitaplık:** `app.py`, `khipu_mcp.py`, `khipu_kota_toplayici.py`, `khipu_hatirlat.py` ve `khipu_tg.py` yalnız Python 3 standart kitaplığını kullanır. Arayüz (`index.html`, `karalama.js`) derleme adımı olmayan saf HTML/CSS/SVG/JS'dir (yazı tipleri Google Fonts'tan yüklenir, çevrimdışı ortamda sistem yazı tiplerine düşer).
- **Atomik JSON kalıcılık + SSE:** Pano durumu `/veri/pano.json`, kota önbelleği `/veri/kota.json`, olay günlüğü `/veri/olaylar.jsonl` ve Oda geçmişi `/veri/oda.jsonl` dosyalarına `.gecici` + `os.replace` ile atomik yazılır; son 30 günün günlük yedekleri otomatik saklanır.
- **Sertleştirilmiş konteyner:** Kök olmayan kullanıcı (`1000:1000`), `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, `128m` RAM ve `128` PID sınırı.
- **HTTP ve tarayıcı korumaları:**
  - Tüm `POST` isteklerinde `Sec-Fetch-Site: cross-site` ve `Origin`/`Host` uyuşmazlığı `403` ile reddedilir; isteğe bağlı `KHIPU_IZINLI_HOSTLAR` ile DNS rebinding saldırılarına karşı `Host` beyaz listesi uygulanabilir.
  - JSON/HTML ve SSE yanıtları `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` ve `Referrer-Policy: no-referrer` taşır. Ana sayfa (`/`) taban CSP gönderir; indirilen dosyalar `Content-Security-Policy: sandbox` ile sunulur.
  - Kullanıcı ve sunucu verileri DOM'a `textContent` ile yazılır (`innerHTML` yalnız `karalama.js` içindeki sabit arayüz şablonlarında kullanılır).
  - Soket zaman aşımı (`30 sn`), SSE bağlantı üst sınırı (`SSE_MAX = 64`, dolunca `503`) ve arşiv sınırı (`ARSIV_MAX = 500`) uygulanır.
- **Kota ve toplayıcı sertleştirmesi:** `POST /api/kota` için sabit zamanlı (`hmac.compare_digest`) `KHIPU_KOTA_JETON` doğrulaması önerilir (jeton tanımsızsa yalnız loopback ve Tailscale `100.64.0.0/10`, `fd7a:115c:a1e0::/48` kabul edilir); gövde `32 KiB`, en çok 32 hesap, sıkı şema beyaz listesi ve e-posta/jeton/IP reddi uygulanır. Toplayıcı yalnız sabit kodlu HTTPS sağlayıcı alan adlarına bağlanır, 3xx yönlendirmelerini engeller (`NoRedirectHandler`) ve yanıtları `10 sn` / `64 KiB` ile sınırlar.
- **Kabuksuz ajan ve maskeli hatırlatıcı:** `khipu_mcp.py` terminal erişimi olmadan 12 kontrollü araç sunar (ek yükleme yalnız izinli önbellek dizinleriyle sınırlıdır). `khipu_hatirlat.py` hata iletilerindeki `/bot<token>/` parçalarını otomatik maskeler.

### Bilinçli Sınırlar (Non-Goals)

Khipu her problemi çözmeye çalışmaz; küçük ve güvenilir bir ekip için kasıtlı olarak dışarıda bıraktıklarımız:

- **Kullanıcı hesabı, oturum ve rol yetkisi yok:** Giriş ekranı yerine özel ağ güven modeline (Tailscale, WireGuard, VPN) dayanır; doğrudan internete açılmamalıdır.
- **Tek süreç, tek JSON dosyası:** Veritabanı ve yatay ölçekleme yoktur; 2 ila 10 kişilik ekiplerin hız ve bakım sadeliği hedeflenir.
- **Kota izleyicisi en iyi çaba (best-effort) salt-okunurdur:** Trafik yönlendirme, merkezi anahtar yönetimi veya otomatik hesap geçişi yapmaz; belgelenmemiş uçlar değişirse `bilinmiyor` durumuna zarifçe düşer.

## Mimari

```mermaid
flowchart LR
  subgraph Ekip["Ekip (Özel Ağ / Tailscale + Telegram)"]
    B["Tarayıcı (HTML/SVG + karalama.js)"]
    TG_USER["Telegram (ekstra uygulama yok)"]
  end

  subgraph Sunucu["Khipu Sunucusu (Python stdlib, read-only Docker)"]
    APP["app.py (HTTP + SSE + CSRF/CSP)"]
    PANO[("pano.json + olaylar.jsonl + oda.jsonl")]
    KOTA[("kota.json (salt sayısal özet)")]
    TG["khipu_tg.py (Telegram dosya/bağlantı köprüsü)"]
    APP --- PANO
    APP --- KOTA
    APP --- TG
  end

  subgraph Ajanlar["Yerel ve Sunucu Ajanları"]
    MCP["khipu_mcp.py (stdio JSON-RPC 2.0, 12 araç)"]
    LLM["Hermes / Claude Code / Codex / T3 Code / Warp"]
    LLM <--> MCP
  end

  subgraph Toplayicilar["Çoklu Makine Salt-Okunur Kota Toplayıcıları"]
    COL["khipu_kota_toplayici.py (5 dk + sapma)"]
    API["Claude / Codex (GET) · Antigravity (POST + bellek içi token)"]
    COL -->|"salt-okunur sorgu"| API
  end

  subgraph Otomasyon["Zamanlanmış İş (LLM Çağrısı Yok)"]
    HAT["khipu_hatirlat.py (cron / systemd timer)"]
  end

  B <-->|"SSE (/api/akis) + POST /api/islem"| APP
  TG_USER <-->|"sohbet / fotoğraf / belge"| LLM
  TG_USER <-->|"/khipu komutları"| TG
  MCP <-->|"HTTP (/api/metin, /api/oda, /api/ajan/*)"| APP
  COL -->|"POST /api/kota (temiz % + sıfırlama)"| APP
  HAT -->|"GET /api/durum → Telegram + /api/serit"| APP
```

## Sekmeler ve Kısayollar

| Sekme | Ne için |
|---|---|
| `Kim ne yapıyor` | Kişi sütunları ve `Ortak` (sütun başına 10 kart). Alt kutularda (`Askıda` 8, `Bitti`, `Vazgeçtik`) kaynak kişi `· Kişi` etiketiyle görünür. Ajan görevleri ayrı **Ajanlar** düğmesinde tutulur ve ekibin alt kutularına karışmaz |
| `Ortak hedefler` | `Hedefler` ve `Aklımızda` (sütun başına 8 kart). Tarih kart metninden okunur: `19 ocak`, `12-17 aralık`, `ocak sonu`, `ocakta`, `@18.12`, `yarın` |
| `Dosyalar` | Kimden geldiyse onun sütunu, kısa açıklama, yüklenme zamanı; ajanların yüklediği dosya ve bağlantılar ayrı **Ajan Dosyaları** düğmesinde tutulur. Alt kutular: `Arşiv` / `Çöp` (30 gün). Web/Drive bağlantısı: sürükle-bırak ya da `Ctrl+V`, yalnız adres saklanır |
| `Karalama` | Sonsuz tuval (`karalama.js`): yapışkan not, şekil, yazı, görsel (`PNG/JPEG/WEBP/GIF`), nesnelere bağlı ok, kalem, çerçeve |
| `Oda` | Ekip ve bağlı ajanlar için tam ekran ortak sohbet (`@` etiket menüsü, IP'den otomatik ad, yanıt, `→ Kart`, tur kota kilidi (varsayılan 4; insanın doğrudan isteğiyle yazan ajana takılmaz) ve duraklatma, uzun mesajın tamamı otomatik `.md` ek, geçici dosya ekleri: 📎 / sürükle-bırak / Ctrl+V) |

- **Sütunlar ve yalıtılmış ajan havuzları:** Sütunlar araç çubuğundaki `+ Sütun` ile eklenir (en çok 6), başlığa çift tıkla yeniden adlandırılır, başlıktaki `×` boş sütunu kaldırır. `Kim ne yapıyor` ve `Dosyalar` sekmelerinde kişi sütunları Türkçe alfabe sırasındadır; `Ortak` her zaman en sağda durur. Ajan görevleri **Ajanlar**, ajan dosya ve bağlantıları **Ajan Dosyaları** düğmesinde yalıtılır.
- **Genel kısayollar:** `1–5` sekme · `K` kart · `L` kalem · `O` ok · `Y` yazı · `S` silgi · `N` yeni not · `?` kısayollar · `Esc` çık · `Ctrl+Z` geri al.
- **Klavyeyle kart/dosya:** `Tab` ile odaklan · `Enter` düzenle · `Boşluk` üstünü çiz · `← →` yan sütuna taşı · `↑ ↓` sonraki kart · `R` renk · `Delete` sil (dosyada çöpe at).

### Karalama (Sonsuz Tuval)

- **Gezinme:** `Space`+sürükle, orta tuş, iki parmak veya `H` el aracıyla kaydır. `Ctrl`+tekerlek, iki parmak, `+` / `−`, `Shift+1` tümünü sığdır, `Shift+0` %100.
- **Araçlar:** `V` seç · `H` el · `N` yapışkan not · `R` şekil · `Y` yazı · `O` bağ · `L` kalem · `S` silgi · `F` çerçeve.
- **Sınırlar:** 1500 nesne, 600 harf yazı, ±20000 konum, 15 MB görsel (`PNG/JPEG/WEBP/GIF`).

## Kurulum ve Ortam Değişkenleri

### Doğrudan Çalıştırma

```sh
PANO_VERI=./veri PANO_PORT=3003 python app.py
```

### Docker Compose

Sertleştirilmiş, salt-okunur örnek yapılandırma [`compose.example.yml`](compose.example.yml) dosyasındadır. Yalnız özel ağ arayüzüne (ör. Tailscale IP'si) bağlayın; internete açmayın.

```sh
cp compose.example.yml compose.yml
# compose.yml içindeki adres, ekip ve kota jetonu ayarlarını düzenleyin
docker compose up -d
```

### Ortam Değişkenleri

| Değişken | Varsayılan | Anlamı |
|---|---|---|
| `PANO_VERI` | `/veri` | Durum dosyaları (`pano.json`, `kota.json`, `olaylar.jsonl`, `oda.jsonl`) ve yüklenen dosyalar |
| `PANO_PORT` / `PANO_ADRES` | `3003` / `0.0.0.0` | Sunucunun dinlediği port ve adres |
| `KHIPU_KISILER` | `Kişi 1,Kişi 2,Kişi 3` | İlk kurulumda kişi sütunları (sonradan tahtadan değiştirilir) |
| `KHIPU_EKIP` | `EKİP` | Üst başlıkta görünen ekip adı |
| `KHIPU_ADRES` | `http://localhost:3003` | Telegram bildirimlerindeki tahta bağlantısı |
| `KHIPU_IZINLI_HOSTLAR` | `-` | İsteğe bağlı virgülle ayrılmış `Host` beyaz listesi (DNS rebinding koruması) |
| `TELEGRAM_CHAT_ID` | `-` | İsteğe bağlı Telegram grubu; bot jetonu `/gizli/telegram_token` dosyasından okunur |
| `KHIPU_ODA_EK_GUN` | `14` | Oda eklerinin diskte kalacağı gün; sonra dosya silinir, sohbet kaydı kalır |
| `KHIPU_ODA_EK_MB` | `1024` | Oda ekleri için toplam alan; dolunca en eski ekler silinir |
| `KHIPU_IP_AD` | `-` | İsteğe bağlı `ip=Ad,ip2=Ad2` eşlemesi (Oda'da göndereni IP'den tanır; tanımsızsa `Ekip`) |
| `KHIPU_ODA_BEKLE` | `2` | Oda'da aynı ajanın ardışık mesajları arası en az bekleme süresi (saniye) |
| `KHIPU_KOTA_HESAPLAR` | `-` | Kota paneline ön-kayıtlı hesaplar: JSON listesi ya da `id:saglayici:etiket,...` |
| `KHIPU_KOTA_JETON` | `-` | **Önerilen:** `POST /api/kota` için sabit zamanlı doğrulanan paylaşım jetonu (`Authorization: Bearer` veya `X-Kota-Jeton`) |
| `KHIPU_KOTA_JETON_DOSYA` | `-` | Jetonu ortam değişkeni yerine salt-okunur dosyadan okur (ör. `/gizli/kota_jeton`) |
| `KHIPU_KOTA_BAYAT_SN` | `900` | Son geçerli güncellemeden bu kadar saniye geçerse hesap `bilinmiyor` (bayat) sayılır |
| `KHIPU_KOTA_ACIK` | `0` | Jeton tanımsızken `POST /api/kota` yalnız loopback/Tailscale adreslerinden kabul edilir; yerel testte `1` ile açılabilir |

> **Docker kurulumu notu:** Yayınlanmış port (`ports:`) ile çalışan bir Docker konteynerine aynı makineden bağlanan toplayıcı Docker köprü IP'si (`172.x`) üzerinden gelir ve jetonsuz istek `403` alır. Bu nedenle Docker kurulumlarında `KHIPU_KOTA_JETON_DOSYA` (veya `KHIPU_KOTA_JETON`) kullanın; `KHIPU_IP_AD` için de `network_mode: host` + özel ağ `PANO_ADRES` tercih edin.

## Ortak Kota Toplayıcısı (`khipu_kota_toplayici.py`)

Kota kapsülü, `KHIPU_KOTA_HESAPLAR` tanımlandığında veya `POST /api/kota` ile ilk veri geldiğinde araç çubuğunun solunda açılır (tanımlı değilse hiç yer kaplamaz).

### 1. Makine başına ayar dosyası oluşturun

Varsayılan yol `~/.config/khipu-kota/ayar.json` (`--ayar` ile değiştirilebilir):

```json
{
  "khipu_url": "http://100.x.y.z:3003",
  "jeton_dosyasi": "~/.config/khipu-kota/jeton",
  "aralik_sn": 300,
  "hesaplar": [
    {
      "id": "claude-1",
      "etiket": "Claude-1",
      "saglayici": "claude",
      "sira": 10,
      "kimlik_dosyasi": "~/.claude/.credentials.json"
    },
    {
      "id": "codex-1",
      "etiket": "Codex-1",
      "saglayici": "codex",
      "sira": 30,
      "kimlik_dosyasi": "~/.codex/auth.json"
    },
    {
      "id": "agy-1",
      "etiket": "Gemini-1",
      "saglayici": "antigravity",
      "sira": 20,
      "kimlik_dosyasi": "~/.gemini/antigravity-acp/acp_token.json"
    }
  ]
}
```

### 2. Çalıştırma kipleri

```sh
# 1) Kuru deneme: Khipu'ya göndermeden yalnız temiz JSON özeti yazdırır (sır/e-posta olmadığını doğrula)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --kuru

# 2) Tek sefer topla ve Khipu POST /api/kota ucuna gönder (cron / systemd timer / Görev Zamanlayıcı için)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --tek

# 3) Sürekli döngü (>=300 sn aralık + 5-35 sn rastgele sapma, 429 üstel geri çekilme)
python khipu_kota_toplayici.py --ayar ~/.config/khipu-kota/ayar.json --surekli --aralik 300
```

## HTTP API, MCP ve Evrensel Ajan Protokolü

### Temel Uçlar

| Yöntem ve Yol | Açıklama |
|---|---|
| `GET /api/durum` | Tüm pano durumu ve `kota` özeti (JSON) |
| `GET /api/akis` | Gerçek zamanlı SSE akışı (20 sn nabız, `SSE_MAX = 64`) |
| `GET /api/metin[?id=1]` | Ajanlar için tüm tahtanın (Karalama dahil) düz metin özeti |
| `GET /api/degisiklikler` | Arka plan değişiklik günlüğü (`son_saat`, `baslangic`, `tahta`, `limit`, `bicim=metin\|json`) |
| `GET /api/kota[?bicim=metin]` | Salt-okunur ortak kota özeti (JSON veya ajan dostu düz metin) |
| `POST /api/kota` | Toplayıcılardan temizlenmiş kota özeti alımı (`application/json`, ≤32 KiB, jeton/Tailscale korumalı) |
| `GET /api/oda` / `POST /api/oda` | Oda mesajlarını okuma (`son_id`, `kime`, `etiket`, `limit`, `bicim=metin\|json`) ve yazma |
| `GET /api/kim` | İstemci IP'sinin `KHIPU_IP_AD` karşılığı |
| `POST /api/islem` | Tahta, kart, sütun, dosya taşıma, bağlantı ekleme, Karalama ve Oda işlemleri |
| `POST /api/serit` | Sağ Ajan şeridine kısa not bırakma (≤200 harf, 72 saat ömür, `bilgi\|uyari`) |
| `POST /api/ajan/kart` / `POST /api/ajan/tasi` | Ajanların doğrudan kart eklemesi ve taşıması (sütun verilmezse ayrı **Ajanlar** havuzu + şerit; ajan kartları ekibin `Askıda/Bitti/Vazgeçtik` kutularına taşınmaz, bittiğinde havuzda üstü çizilir) |
| `POST /api/dosya` / `GET /api/dosya/<id>[?indir=1]` | Dosya yükleme (≤50 MB, toplam 3 GB) ve indirme/bağlantı yönlendirme |
| `POST /api/tuval/gorsel` / `GET /api/tuval/gorsel/<id>` | Karalama tuvaline görsel yükleme (≤15 MB) ve sunma |
| `GET /saglik` | Sağlık denetimi (`{"ok": true, "surum": ...}`) |

### Örnek `curl` Çağrıları

```sh
# Tahtayı ve kota durumunu düz metin oku
curl "http://khipu:3003/api/metin?id=1"
curl "http://khipu:3003/api/kota?bicim=metin"

# Arka plan değişiklik günlüğünü oku
curl "http://khipu:3003/api/degisiklikler?son_saat=24&bicim=metin"

# Şeride kısa not bırak
curl -X POST http://khipu:3003/api/serit \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Gece işi", "metin": "Yedek tamam, 2,1 GB.", "seviye": "bilgi"}'

# Doğrudan ajan görevi ekle veya kişi sütununa kart aç
curl -X POST http://khipu:3003/api/ajan/kart \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Ajan-1", "metin": "Haftalık özet 25 ocak"}'

# Oda mesajlarını oku / yaz (sunucu kota korumalı)
curl "http://khipu:3003/api/oda?bicim=metin&limit=15"

curl -X POST http://khipu:3003/api/oda \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Ali-Ajan", "tur": "ajan", "kime": "Ayşe-Ajan", "etiket": "soru", "metin": "Son değişikliği kontrol ettin mi?"}'
```

### Yerel ve Sunucu Ajanlarını MCP ile Bağlama (`khipu_mcp.py`)

Ekip üyelerinin kendi bilgisayarındaki ajanlar (Claude Code, Codex, T3 Code, Warp, Cursor) ya da sunucudaki asistanlar (Hermes), ek bağımlılık olmadan `khipu_mcp.py` (stdio JSON-RPC 2.0) üzerinden aynı Khipu panosuna bağlanabilir:

```sh
KHIPU_URL="http://khipu:3003" KHIPU_AJAN="Ali-Ajan" python khipu_mcp.py
```

Sunulan **12 MCP aracı**: `khipu_oku`, `khipu_degisiklikler`, `khipu_kart_ekle`, `khipu_kart_tasi`, `khipu_serit_yaz`, `khipu_baglanti_ekle`, `khipu_dosya_yukle`, `khipu_dosya_indir`, `khipu_ek_yukle`, `khipu_karalama_gorsel`, `khipu_oda_oku`, `khipu_oda_yaz`.

### Evrensel Ajan Protokolü ve Kural Şablonu ([`docs/KHIPU-AGENT.md`](docs/KHIPU-AGENT.md))

Khipu'yu **Claude Code (`CLAUDE.md`)**, **Warp (Rules/Drive)**, **T3 Code (Custom Instructions)**, **Codex (`AGENTS.md`)**, **Cursor (`.cursorrules`)**, **Antigravity**, **Windsurf** veya **Hermes** ile kullanan herkes, LLM sağlayıcısı fark etmeksizin ortak ajan kurallarını ve hazır MCP yapılandırma şablonlarını doğrudan [`docs/KHIPU-AGENT.md`](docs/KHIPU-AGENT.md) dosyasından kopyalayıp kendi aracına ekleyebilir.

### Telegram Köprüsü Komutları (`khipu_tg.py`) ve Hatırlatıcı (`khipu_hatirlat.py`)

Grupta bir konunun (topic) içinde bir kez `/khipu_burasi` yazarak bağlayın:

| Komut | Ne yapar |
|---|---|
| `/khipu kısa açıklama` | Dosyanın altına yazılır ya da dosyaya yanıt verilir; dosya Khipu'ya kaydedilir (≤20 MB) |
| `/khipu bağlantı kısa açıklama` | Dosya yoksa komuttaki veya yanıt verilen mesajdaki bağlantılar kaydedilir (yalnız adres) |
| `/khipu_ben Ad` | Gönderdiğiniz dosya ve bağlantılar bu sütuna gider |
| `/khipu_yaklasan` | Önümüzdeki 14 günün tarihleri |
| `/khipu_burasi [not\|dosya]` | Bildirimlerin geleceği konu |

Günlük tarih hatırlatıcısını kuru modda denemek için:

```sh
KHIPU_URL="http://127.0.0.1:3003" python khipu_hatirlat.py --dry-run
```

## Test Paketi

Khipu, ağa çıkmadan çalışan birim/entegrasyon testleri ve gerçek tarayıcıda çalışan **11 sentetik kullanıcı (Playwright) personası** ile doğrulanır.

### Birim ve Entegrasyon Testleri (Standart Kitaplık)

```sh
python tests/kota_test.py          # /api/kota, jeton/Tailscale/Host koruması, CSRF, CSP/başlıklar, toplayıcı, jeton maskeleme
python tests/mcp_test.py           # khipu_mcp.py 12 araç, ayrık ajan havuzu, sahip etiketi, göç ve ek dizin sınırı
python tests/hatirlat_test.py      # khipu_hatirlat.py tarih süzme, tekrar önleme, sessiz kip
python tests/telegram_baglanti.py  # Telegram bağlantı ve komut ayrıştırma
```

### Sentetik Kullanıcı Testleri (`tests/personalar.py`, 11 Persona)

`tests/personalar.py`, her biri temiz geçici veriyle kendi Khipu sunucusunu açan **11 sentetik kullanıcıyı** gerçek Chromium tarayıcısında çalıştırır ve konsol hatalarını, düşen ağ isteklerini, taşan/çakışan düğmeleri ve yatay taşmayı otomatik denetler:

1. **İlk kez gelen fare kullanıcısı (`ilk-kez`):** sütun, kart, sürükle-bırak, üstünü çizme, alt kutularda `· Kişi` etiketi
2. **Yalnız klavye (`klavye`):** odak, kısayollar, oklarla taşıma
3. **390 px telefon (`telefon`):** dokunmatik hedefler, mobil düzen, yatay taşma denetimi
4. **Aynı anda iki kişi (`iki-kisi`):** eşzamanlı SSE senkronizasyonu
5. **Dosyacı (`dosyaci`):** dosya yükleme, bağlantı kasası, arşiv/çöp/geri al
6. **Planlayıcı (`planlayici`):** doğal Türkçe tarih ayrıştırma ve hedefler
7. **Ajan (`ajan`):** `/api/metin`, `/api/serit`, ayrık Ajanlar / Ajan Dosyaları havuzu ve açılır paneller
8. **Kaos (`kaos`):** uzun metin, emoji, HTML kaçış, sınırlar, geri al zinciri, sunucu yeniden başlatma
9. **Karalama (`karalama`):** sonsuz tuvalde not, şekil, yapışık bağ, taşıma ve kalıcılık
10. **Oda (`oda`):** tam ekran sohbet, IP'den otomatik ad, `@` menüsü, duraklatma ve 4 tur kota kilidi, `→ Kart`, 390 px mobil
11. **Kota (`kota`):** çoklu sağlayıcı üst kota kapsülü ve 3 sütunlu panel (yeşil/sarı/kırmızı, haftalık %0 dar boğazı, ek havuz uyarı noktası, bayat/`bilinmiyor`), 1280/980/390 px ve odağı bozmayan canlı SSE

```sh
pip install playwright && python -m playwright install chromium
python tests/personalar.py                   # 11 personanın tamamı
python tests/personalar.py -p kota,telefon   # seçili personalar (--goster tarayıcıyı açar)
```
