# Dataset Studio ekip kurulumu

Tek proje, tek özel ekip. Yerel SQLite ve klasik PostgreSQL kurulumları bağımsız kalır. Dataset Studio projesine altı migration uygulandı. Dört migration ile çalışan diğer kurulumlarda bu sürümden önce sırasıyla `20261226213606_review_workflow.sql` ve `20261226214057_review_provenance.sql` dosyalarını uygula. Bu güncelleme mevcut RPC imzasını ve erişim kısıtlarını korur, tekrar yükleme denetimi ve yönetici onaylı paket desteği ekler. Önceden uygulanan migration dosyalarını yeniden çalıştırma. Yeni boş bir proje için yalnızca `supabase/migrations` altındaki SQL dosyalarını zaman sırasıyla uygula. `deploy/bootstrap.py` klasik mod içindir.

### Yönetici onayı ve yayın doğrulaması

Özel JSON dosyasını Python sunucusu okur. Tarayıcı yalnızca karar ve kontrol kutularını gönderir. Sunucu, onaylayanın yönetici kimliğiyle eşleştiği ve aynı kaydı hazırladığı onayları sayar. Supabase, bu sayıyı sunucudan gelen sürüm özetinde saklar. Yayın sırasında kayıt revizyonu ilerlemez ve sayaç değişemez. RLS politikası paketin sayısını ve onay türünü kayıtlı revizyonla karşılaştırır. Eski özetlerde eksik sayaç sıfır sayılır.

## İlk yönetici ve güvenli bağlantı

1. Supabase Table Editor'da şema menüsünden **studio_cloud** seç. Sekiz tablo bu özel şemadadır. Data API'ye açma.
2. Bu proje için yönetici hesabınla SQL Editor'da aşağıdaki komutu çalıştır. Her çalıştırma yeni sunucu erişimi oluşturur. Yalnızca yeni bir sunucu kurarken veya ilk kodun süresi dolduğunda kullan.

```sql
select studio_cloud.new_installation();
```

3. Sunucuya özel ortam değişkenlerini ayarla. Yerel geliştirme için Git dışında kalan, yalnızca kendi hesabının okuyabildiği `.env` dosyasını kullanabilirsin. URL ve publishable key değerlerini aynı projenin Connect ve API Keys ekranından al. Son değişken SQL sonucundaki aynı adlı değerdir.

```dotenv
STUDIO_BACKEND=supabase
STUDIO_SUPABASE_URL=https://PROJECT_REF.supabase.co
STUDIO_SUPABASE_PUBLISHABLE_KEY=YOUR_PUBLISHABLE_KEY
STUDIO_SUPABASE_SERVER_TOKEN=YOUR_SERVER_TOKEN
```

4. `STUDIO_DATABASE_URL` tanımlama. Veritabanı parolası veya service_role anahtarı gerekmez. Sunucu anahtarını, kurulum kodunu ve .env dosyasını ekiple paylaşma. Sunucu anahtarlarının yalnızca SHA-256 özetleri tutulur. Kullanılmayan kurulumların özetlerini yönetici olarak `studio_cloud.server_keys` tablosundan kaldır.
5. `python run.py` ile başlat. İlk kullanıcı için SQL sonucundaki **STUDIO_SETUP_CODE** değerini davet kodu olarak kullan. Kod 24 saat geçerli. **Davet koduyla katıl** ekranına ad, e-posta, parola ve kodu gir. E-postanı doğrula. Ardından giriş ekranında **İlk giriş** bölümüne isim ve aynı kodu girerek oturum aç. İlk yönetici oluşturulduğunda kalan yönetici kodları geçersizleşir. Kurulum kodunu sunucu ortamına eklemek gerekmez.
6. Yönetici **Ekip** sayfasından hazırlayan, inceleyen ve AI mühendisi rolleri için tek kullanımlık davet oluşturabilir, rolü değiştirebilir veya kişiyi pasife alabilir. Doğrulanmış e-posta tek başına veri erişimi sağlamaz.

## Sunucu

Ortak kullanımda tek FastAPI işlemini özel bir HTTPS ağ geçidi arkasında çalıştır. STUDIO_ORIGIN değerini gerçek HTTPS adresine ayarla, Host başlığını koru ve Auth URL Configuration alanında Site URL olarak aynı adresi kullan. Yerel deneme adresi varsayılan olarak http://127.0.0.1:8765 olur. Supabase oturum belirteçleri sunucu belleğinde tutulur. Yeniden başlatmada giriş gerekir. Çoklu işlem dağıtımından önce ortak bir oturum deposu gerekir.

## Veri akışı

- studio-raw orijinal dosyaları, studio-processed kayıtların revizyonlarını, studio-approved onaylı ZIP'leri saklar. Üç alan da özeldir. Her düzenlemede işlenmiş bir kopya oluşur. Kota takibi yap.
- FastAPI kullanıcı adına Auth oturumuyla işlem yapar. Veritabanı işlemleri sunucu anahtarı ve geçerli kullanıcı oturumu gerektirir. RPC üzerinden işlenen değişiklikler için hem rol hem revizyon kontrol edilir.
- Hazırlayan ve inceleyen ham ve işlenmiş verilere erişebilir. AI mühendisi yalnızca onaylı paketleri indirir. Yönetici tüm dosya türlerine erişebilir. Hazırlayan kendi kaydını onaylayamaz.
- İstemci tarafından yüklenen materyalin izinleri ve akademik doğruluğu ekip sorumluluğundadır. Yedekleme, saklama süreleri, SMTP, alan adı ve üretim barındırma ayrıca planlanmalıdır.
