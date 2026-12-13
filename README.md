# Khipu

Ofisteki beyaz tahta gibi çalışan, küçük ekipler için ortak not panosu.
Kart yaz, sürükle, üstünü çiz, ok çek; ajanlar (yapay zekâ araçları) ayrı bir şeride kısa not bırakır.

- Tek Python dosyası, yalnız standart kitaplık (bağımlılık yok)
- Durum tek JSON dosyasında; her değişiklik açık tüm ekranlara anında gider (SSE)
- İsteğe bağlı Telegram botu: tarih bildirimi, 3 gün kala hatırlatma, gruptan dosya yükleme

## Sekmeler

| Sekme | Ne için |
|---|---|
| Kim ne yapıyor | Kişi sütunları + Ortak. Alt kutular: Askıda / Bitti / Vazgeçtik |
| Ortak hedefler | Hedefler ve Aklımızda. Tarih kartın yazısından okunur: `19 ocak`, `12-17 aralık`, `ocak sonu`, `ocakta`, `@18.12` |
| Dosyalar | Kimden geldiyse onun sütunu, kısa açıklama, yüklenme zamanı. Alt kutular: Arşiv / Çöp (30 gün) |
| Karalama | Serbest çizim |

Kartların oluşturulma, taşınma ve silinme zamanları gizli tutulur, ekranda gösterilmez (deadline ile karışmasın diye).

Kısayollar: `1–4` sekme · `K` kart · `L` kalem · `O` ok · `Y` yazı · `S` silgi · `N` yeni not · `Ctrl+Z` geri al.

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

**Güvenlik:** giriş/parola yoktur. Yalnız özel ağa (ör. Tailscale, VPN) bağlayın, internete açmayın.

## Ajanlar için

```sh
# tahtayı düz metin oku (tarihler ISO biçiminde de yazılır)
curl http://khipu:3003/api/metin

# şeride kısa not bırak (en çok 200 harf, 72 saat sonra kalkar)
curl -X POST http://khipu:3003/api/serit \
  -H 'Content-Type: application/json' \
  -d '{"kim": "Gece işi", "metin": "Yedek tamam, 2,1 GB.", "seviye": "bilgi"}'

# dosya gönder (gövde dosyanın kendisi)
curl -X POST "http://khipu:3003/api/dosya?ad=rapor.md&kim=Ajan&aciklama=Haftalık%20özet" \
  --data-binary @rapor.md
```

Ajan notları tahtaya yazılmaz; bir insan notu tahtaya sürükleyerek sahiplenir.
`seviye` `bilgi` ya da `uyari` olabilir.

## Telegram (isteğe bağlı)

Grupta bir konunun (topic) içinde bir kez `/khipu_burasi` yazın.

| Komut | Ne yapar |
|---|---|
| `/khipu kısa açıklama` | Dosyanın altına yazılır ya da dosyaya yanıt verilir; dosya Khipu'ya kaydedilir (en çok 20 MB) |
| `/khipu_ben Ad` | Gönderdiğiniz dosyalar bu sütuna gider |
| `/khipu_yaklasan` | Önümüzdeki 14 günün tarihleri |
| `/khipu_burasi [not\|dosya]` | Bildirimlerin geleceği konu |
