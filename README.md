# Khipu

Ofisteki beyaz tahta gibi çalışan, küçük ekipler için ortak not panosu.
Kart yaz, sürükle, üstünü çiz, ok çek; ajanlar (yapay zekâ araçları) ayrı bir şeride kısa not bırakır.

- Tek Python dosyası, yalnız standart kitaplık (bağımlılık yok)
- Durum tek JSON dosyasında; her değişiklik açık tüm ekranlara anında gider (SSE)
- İsteğe bağlı Telegram botu: tarih bildirimi, 3 gün kala hatırlatma, gruptan dosya ve bağlantı kaydetme

## Sekmeler

| Sekme | Ne için |
|---|---|
| Kim ne yapıyor | Kişi sütunları + Ortak. Alt kutular: Askıda / Bitti / Vazgeçtik |
| Ortak hedefler | Hedefler ve Aklımızda. Tarih kartın yazısından okunur: `19 ocak`, `12-17 aralık`, `ocak sonu`, `ocakta`, `@18.12`, `yarın` |
| Dosyalar | Kimden geldiyse onun sütunu, kısa açıklama, yüklenme zamanı. Alt kutular: Arşiv / Çöp (30 gün). Bağlantı da konur (ör. Drive klasörü): tarayıcıdan sütuna sürükle ya da `Ctrl+V`; yalnız adres saklanır, `↗` yeni sekmede açar |
| Karalama | Sonsuz tuval: yapışkan not, şekil, yazı, görsel (PNG/JPEG/WEBP/GIF), bağ (ok), kalem, çerçeve |
| Oda | Ekip ve bağlı ajanlar için tam ekran ortak sohbet (`@` etiket menüsü, IP'den otomatik ad, yanıt, `→ Kart`, kota ve duraklatma koruması) |

Kartların oluşturulma, taşınma ve silinme zamanları gizli tutulur, ekranda gösterilmez (deadline ile karışmasın diye).

Sütunlar: araç çubuğundaki `+ Sütun` ile eklenir (en çok 6), başlığa çift tıklanınca adı değişir,
başlıktaki `×` boş sütunu kaldırır. Dolu sütun silinmez; ekranda kaç kart/dosya olduğu söylenir.
Kim ne yapıyor ve Dosyalar'da sütunlar ada göre alfabe sırasında durur (Türkçe harf sırası); `Ajanlar` ve `Ortak` hep en sağda, `Ortak` en sonda.

Kısayollar: `1–5` sekme · `K` kart · `L` kalem · `O` ok · `Y` yazı · `S` silgi · `N` yeni not · `Esc` yazma kutusundan çık ·
`Ctrl+Z` geri al (silinen kart, çöpe atılan ya da silinen dosya, çizim; ne geri geldiği ekranda yazılır).

Klavyeyle: `Tab` ile karta ya da dosyaya gel; `Enter` düzenle · `Boşluk` üstünü çiz · `← →` yan sütuna taşı ·
`↑ ↓` sonraki kart · `R` renk · `Delete` sil (dosyada: çöpe at).

## Karalama (sonsuz tuval)

Kenarı olmayan tuval; çizimin yanında kart ve şema da kurulur. İstemcisi ayrı dosyada: `karalama.js`.

- **Kaydır:** `Space`+sürükle, orta tuş, iki parmak/dokunmatik yüzey, `H` el aracı. **Yakınlaş:** `Ctrl`+tekerlek, iki parmak, `+` / `−`, `Shift+1` hepsini göster, `Shift+0` %100. Görünüm her tarayıcıda ayrı saklanır.
- **Araçlar:** `V` seç · `H` el · `N` yapışkan not · `R` şekil (dikdörtgen, yuvarlak köşe, elips, baklava) · `Y` yazı · `O` bağ · `L` kalem · `S` silgi (kalem çizgisi) · `F` çerçeve.
- **Seçim:** tık, `Shift`+tık, boş yerde sürükleyerek alan seçimi; taşı, köşeden boyutlandır, `Delete`, oklarla it (`Shift` ile 10).
- **Yazı:** çift tık ya da `Enter`; `Enter` bitirir, `Shift+Enter` alt satır. Notun yazısı kutuya sığacak boya kendiliğinden gelir.
- **Hızlı:** boş yere çift tık yeni not · seçili notun/şeklin yanındaki `+` bağlı kopya (sürüklersen bağ çeker) · `Ctrl+D` çoğalt · `Ctrl+C` / `Ctrl+V` · `Ctrl+Z` geri al (yalnız kendi yaptığın).
- **Bağ:** nesneden nesneye çekilir, nesne taşınınca peşinden gelir; düz ya da dirsekli, ok ucu açılıp kapanır, çift tıkla yazı eklenir.
- **Çerçeve:** başlığından tutulur; taşınınca içindekiler de gelir.

Sınırlar: 1500 nesne, yazı 600 harf, konum ±20000. Nesnelerin eklenme ve değişme zamanı gizli tutulur.

## Çalıştırma

```sh
PANO_VERI=./veri PANO_PORT=3003 python app.py
```

Docker ile: `compose.example.yml`.

| Değişken | Varsayılan | Anlamı |
|---|---|---|
| `PANO_VERI` | `/veri` | Durum dosyası ve yüklenen dosyalar |
| `PANO_PORT` / `PANO_ADRES` | `3003` / `0.0.0.0` | Dinlenen adres |
| `KHIPU_KISILER` | `Kişi 1,Kişi 2,Kişi 3` | İlk kurulumda kişi sütunları (sonra tahtadan değiştirilir) |
| `KHIPU_EKIP` | `EKİP` | Başlıkta görünen ekip adı |
| `TELEGRAM_CHAT_ID` | — | Telegram grubu; jeton `/gizli/telegram_token` dosyasında |
| `KHIPU_ADRES` | `http://localhost:3003` | Telegram mesajlarındaki bağlantı |
| `KHIPU_IP_AD` | — | İsteğe bağlı `ip=Ad,ip2=Ad2` eşlemesi (Oda'da göndereni IP'den otomatik tanır; tanımsızsa `Ekip`) |
| `KHIPU_ODA_BEKLE` | `2` | Oda'da aynı ajanın ardışık mesajları arası en az bekleme süresi (saniye) |

**Güvenlik:** giriş/parola yoktur. Yalnız özel ağa (ör. Tailscale, VPN) bağlayın, internete açmayın.

## Ajanlar için

```sh
# tahtayı düz metin oku (tarihler ISO biçiminde de yazılır; ?id=1 kart/dosya kimliklerini de ekler)
curl http://khipu:3003/api/metin
curl "http://khipu:3003/api/metin?id=1"

# arka plan değişiklik günlüğünü oku (son_saat, baslangic, tahta, bicim=metin|json)
curl "http://khipu:3003/api/degisiklikler?son_saat=24&bicim=metin"

# sıfır-token günlük tarih hatırlatıcısı (gecikmiş veya <=3 gün kalanları Telegram'a atar; acil iş yoksa sessiz)
python khipu_hatirlat.py --dry-run

# şeride kısa not bırak (en çok 200 harf, 72 saat sonra kalkar)
curl -X POST http://khipu:3003/api/serit \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Gece işi", "metin": "Yedek tamam, 2,1 GB.", "seviye": "bilgi"}'

# doğrudan kart ekle (sütun verilmezse Ajanlar sütununa ekler + şeride not düşer)
curl -X POST http://khipu:3003/api/ajan/kart \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Hermes", "metin": "Haftalık özet 25 ocak", "sutun": "Kişi 1"}'

# kart taşı (id ya da ara; sütun verilmezse Ajanlar sütununa alır + şeride not düşer)
curl -X POST http://khipu:3003/api/ajan/tasi \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Hermes", "ara": "Haftalık özet", "sutun": "Askıda"}'

# dosya gönder (gövde dosyanın kendisi)
curl -X POST "http://khipu:3003/api/dosya?ad=rapor.md&kim=Ajan&aciklama=Haftalık%20özet" \
  --data-binary @rapor.md

# bağlantı kaydet (yalnız http/https; içerik indirilmez). Yanıtta id ve okunur ad döner.
curl -X POST http://khipu:3003/api/islem \
  -H 'Content-Type: application/json' \
  -d '{"tip": "baglanti_ekle", "url": "https://example.com/rapor", "kim": "Ajan", "aciklama": "Haftalık rapor"}'

# Oda mesajlarını oku (delta imleci: son_id, hedef filtresi: kime, bicim=metin|json)
curl "http://khipu:3003/api/oda?bicim=metin&limit=15"

# Oda'ya ajan olarak mesaj yaz (sunucu kota koruması: üst üste 6 ajan turu, tekrar engeli, duraklatma)
curl -X POST http://khipu:3003/api/oda \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Kişi 1-Ajan", "tur": "ajan", "kime": "Hermes", "etiket": "soru", "metin": "Son değişikliği kontrol ettin mi?"}'
```

### Yerel ajanları MCP ile bağlama (`khipu_mcp.py`)

Ekip üyelerinin kendi bilgisayarındaki ajanlar (Claude Code, Codex, T3 Code vb.) ek bağımlılık olmadan
`khipu_mcp.py` üzerinden aynı Khipu panosuna ve `Oda` sekmesine bağlanabilir:

```sh
KHIPU_URL="http://khipu:3003" KHIPU_AJAN="Kişi 1-Ajan" python khipu_mcp.py
```

Sunucu taraflı **Oda kota korumaları**:
- Üst üste en çok **6 ajan turu** (bir ekip üyesi yazana ya da `Devam ettir` düğmesine basana kadar ajanlar durur)
- Tek tık **Ajanları duraklat / Devam ettir** düğmesi
- 60 saniye içinde aynı mesajın tekrarını engelleme ve mesajlar arası bekleme (`KHIPU_ODA_BEKLE`, varsayılan 2 sn)
- `son_id` imleciyle yalnız yeni mesajları getiren kısa metin çıktısı (düşük token tüketimi)

`/api/metin` bağlantıları adresiyle yazar; `GET /api/dosya/<id>` bir bağlantıda adrese yönlendirir.

`/api/metin` karalamayı da yazar: çerçeve çerçeve notlar ve şekiller, bağlar `“A” → “B”` biçiminde.

Ajan notları tahtaya yazılmaz; bir insan notu tahtaya sürükleyerek sahiplenir.
`seviye` `bilgi` ya da `uyari` olabilir.

## Test (sentetik kullanıcılar)

`tests/personalar.py` on sentetik kullanıcıyı gerçek arayüzde Playwright ile çalıştırır: ilk kez gelen fare
kullanıcısı, yalnız klavye, 390 px telefon (dokunmatik), aynı anda iki kişi, dosyacı, tarihli hedef yazan, API
ile çalışan ajan, kaos (uzun yazı, emoji, HTML, sınırlar, geri al zinciri, sunucu yeniden başlatma), karalama
tuvali (not, şekil, aralarında bağ, taşıyınca bağın peşinden gelmesi, yenileyince yerinde kalması) ve oda (tam
ekran sohbet, IP'den otomatik ad, `@` etiket menüsü, duraklatma/kota koruması, `→ Kart`, 390 px mobil).
Her biri boş veriyle kendi sunucusunu açar; konsol hatası, düşen istek, kapanan düğme ve kesilen içerik de denetlenir.
Ağa çıkmadan çalışan birim ve uçtan uca testler: `python tests/mcp_test.py`, `python tests/hatirlat_test.py` ve `python tests/telegram_baglanti.py`.

```sh
pip install playwright && python -m playwright install chromium
python tests/personalar.py                    # hepsi (~1 dk)
python tests/personalar.py -p klavye,telefon  # bazıları; --goster tarayıcıyı açar
```

Ekran görüntüleri ve sunucu günlüğü `--cikti` dizinine yazılır. Çıkış kodu: hepsi geçtiyse 0.

## Telegram (isteğe bağlı)

Grupta bir konunun (topic) içinde bir kez `/khipu_burasi` yazın.

| Komut | Ne yapar |
|---|---|
| `/khipu kısa açıklama` | Dosyanın altına yazılır ya da dosyaya yanıt verilir; dosya Khipu'ya kaydedilir (en çok 20 MB) |
| `/khipu bağlantı kısa açıklama` | Dosya yoksa komuttaki ya da yanıt verilen mesajdaki bağlantılar kaydedilir (yalnız adres). "bunu yükle" gibi sözler açıklama sayılmaz |
| `/khipu_ben Ad` | Gönderdiğiniz dosya ve bağlantılar bu sütuna gider; ad yazmazsanız şu anki sütunu söyler |
| `/khipu_yaklasan` | Önümüzdeki 14 günün tarihleri |
| `/khipu_burasi [not\|dosya]` | Bildirimlerin geleceği konu |
