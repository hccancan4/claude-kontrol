# Capacitor APK Build Talimatları

## Gerekli Yazılımlar (sadece ilk seferde)

1. **Java JDK 17 veya üstü**
   - İndir: https://adoptium.net/
   - Kurulumu doğrula: `java -version`

2. **Android Studio** (en kolay yol)
   - İndir: https://developer.android.com/studio
   - Kurulum sırasında Android SDK + emulator otomatik gelir.

## APK Üretmek

```powershell
cd "C:\Users\PC\OneDrive\Masaüstü\claude-kontrol\capacitor-app"
npx cap sync android
npx cap open android
```

Son komut **Android Studio**'yu açar. İlk açılışta Gradle bağımlılıkları indirir (5-15 dk).

Açıldıktan sonra:
1. Üst menüden **Build → Generate Signed Bundle / APK**
2. **APK** seç → Next
3. **Yeni keystore oluştur** (ilk seferde):
   - Path: `claude-kontrol.keystore` gibi bir dosya
   - Password: kendi şifren (kaybetme!)
   - Alias: `kontrol`
   - Validity: 25 yıl
4. **release** build variant seç → Finish
5. Birkaç dakika sonra `app/release/app-release.apk` üretir
6. Telefona kopyala, kur

## FCM Push Notification Setup (Opsiyonel)

Eğer "uygulama kapalıyken bildirim" istiyorsan:

1. https://console.firebase.google.com → "Add Project"
2. Project oluştur → Android app ekle
3. Package: `app.claude.kontrol`
4. **google-services.json** dosyasını indir
5. `capacitor-app/android/app/` klasörüne yapıştır
6. `npx cap sync android` → `npx cap open android` → tekrar build

Backend'e (Python) bir gün bir cron job ekleyip "5 saatlik pencereye yaklaştın" gibi push gönderebiliriz, ama bu opsiyonel.

## Frontend → Native Plugin Erişimi

`chat.html` zaten Capacitor'ı algılıyor:
```js
const inCapacitor = !!(window.Capacitor && window.Capacitor.isNativePlatform());
```

Capacitor olmadığında web fallback'e düşer (örn. `navigator.share`, `navigator.vibrate`).

## Yeni APK Yayımlamak

Web tarafında değişiklik yaptın → APK'ya GEREK YOK (server URL'i yüklendiği için anlık yansır).

Sadece şunlarda yeni APK gerekir:
- Logo / app adı / package id değiştirdiğinde
- Native plugin ekledin/sildin
- Capacitor sürümü güncellediğinde
- Yeni izin istediğinde (kamera vs.)
