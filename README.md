# Pan-Tilt El Takip ve Otonom Arama Sistemi (Arduino Uno R3 + SG90)

Bu proje; bir **Arduino Uno R3**, 2 adet **SG90 180° servo** ile kurulmuş pan-tilt kiti ve pan-tilt üzerine bağlı bir **kamera** kullanarak elinizi gerçek zamanlı takip eder.

- **Açılışta tam karşıya bakar:** Sistem açıldığında her iki servo doğrudan **`90°, 90°`** merkez konumuna geçer ve kısa süre bekler.
- **El algılandığında takip eder:** MediaPipe `HandLandmarker` ile avuç merkezini tespit eder ve kapalı çevrim PD kontrolcüsü ile elinizi kadrajın merkezinde tutacak şekilde pan/tilt açılarını yumuşakça günceller.
- **El yoksa belli noktadan başlayarak etrafı arar:** Eliniz kadrajdan çıkıp bekleme süresi (`2.0 sn`) dolduğunda, kamera önce belirlenen arama başlangıç noktasına (varsayılan `Pan=30°, Tilt=80°`) gider ve buradan başlayarak farklı dikey satırlarda zikzak tarama yapar. Tarama sırasında eliniz tekrar görülürse aramayı anında kesip takibe döner.

---

## 1. Donanım ve Pin Bağlantıları (Arduino Uno R3)

SG90 servo motorların standart kablo renkleri:
- **Turuncu / Sarı:** Sinyal (PWM)
- **Kırmızı:** +5V Besleme (VCC)
- **Kahverengi / Siyah:** Toprak (GND)

| Bileşen | Servo Kablosu | Arduino Uno R3 Pini | Açıklama |
| :--- | :--- | :--- | :--- |
| **Alt Servo (Pan - Yatay)** | Turuncu / Sarı | **D9** | Sağa - sola dönüş |
| **Üst Servo (Tilt - Dikey)** | Turuncu / Sarı | **D10** | Yukarı - aşağı eğim |
| **Her İki Servo (+5V)** | Kırmızı | Harici 5V 2A (+) *veya* Uno `5V` + `ICSP 5V` | Aşağıdaki güç notuna bakın |
| **Her İki Servo (GND)** | Kahverengi / Siyah | **GND** (Ortak Toprak) | Harici kaynak kullanılırsa Uno GND ile birleştirilmelidir |

> **Önemli Güç Notu:** İki adet SG90 servo aynı anda hareket ettiğinde veya zorlandığında yüksek ani akım çekebilir.
> - **Önerilen (Kararlı):** Servoların kırmızı (+5V) ve kahverengi (GND) hatlarını harici **5V 2A** bir güç kaynağına bağlayın ve harici kaynağın **GND** hattını mutlaka Arduino Uno'nun **GND** pinine bağlayın (ortak GND olmadan servolar titrer veya çalışmaz).
> - **Hızlı Masaüstü Testi:** Yüksüz testlerde erkek-dişi jumper kablolarla bir servonun +5V'unu Arduino `5V` pinine, diğerini ICSP başlığındaki `5V (2. pin)` veya breadboard üzerinden `5V` hattına; toprakları da Uno üzerindeki iki ayrı `GND` pinine bağlayabilirsiniz. Servo hareket ederken Arduino resetlenip kapanıyorsa harici 5V besleme kullanın.

---

## 2. Arduino Kodunu Yükleme

1. **Arduino IDE** programını açın.
2. `Dosya > Aç` menüsünden şu dosyayı seçin:
   `arduino/pan_tilt_hand_tracker/pan_tilt_hand_tracker.ino`
3. Üst menüden:
   - **Kart:** `Arduino Uno`
   - **Port:** Arduino'nuzun bağlı olduğu COM portunu seçin.
4. **Yükle (Upload)** butonuna basın.
5. (İsteğe bağlı) `Seri Port Ekranı`nı **115200 baud** ile açtığınızda `READY 90,90` çıktısını ve servoların `90°, 90°` tam karşıya geçtiğini görebilirsiniz.

---

## 3. Bilgisayar (Python) Kurulumu ve Çalıştırma

### Bağımlılıklar
Proje `Python 3.10+` ile uyumludur. Gerekli kütüphaneler:
```powershell
pip install -r requirements.txt
```
*(MediaPipe el modeli `models/hand_landmarker.task` klasör içinde mevcuttur; eksikse ilk çalıştırmada otomatik indirilir.)*

### Çalıştırma Komutları

- **Otomatik COM port algılama (Önerilen):**
  ```powershell
  python main.py
  ```
- **Belirli bir COM port ile başlatma:**
  ```powershell
  python main.py --port COM5
  ```
- **Farklı bir kamera seçme (örn. harici USB kamera 1 numaralı indeksteyse):**
  ```powershell
  python main.py --camera 1
  ```
- **Arama başlangıç noktasını komut satırından değiştirme (örn. Pan=40°, Tilt=75°):**
  ```powershell
  python main.py --start-pan 40 --start-tilt 75
  ```
- **Arduino bağlı değilken sadece kamera ve takip/arama algoritmasını test etme:**
  ```powershell
  python main.py --simulate
  ```

---

## 4. Canlı Kalibrasyon ve Klavye Kısayolları

Program çalışırken kamera penceresi seçiliyken şu tuşları kullanabilirsiniz:

| Tuş | İşlev |
| :--- | :--- |
| **`X`** | Yatay (**Pan**) servo yönünü ters çevirir (el sağa gidince kamera sola gidiyorsa basın) |
| **`Y`** | Dikey (**Tilt**) servo yönünü ters çevirir (el yukarı çıkınca kamera aşağı iniyorsa basın) |
| **`F`** | Kamera görüntüsünü yatay aynalar (`flip`) |
| **`H`** | Kamerayı hemen `90°, 90°` tam karşı merkez konumuna alır |
| **`R`** | Bekleme süresini beklemeden arama başlangıç noktasından taramayı hemen başlatır |
| **`Q`** veya **`ESC`** | Servoları `90°, 90°` merkez konumuna alıp programdan güvenli çıkış yapar |

Kalıcı yön veya hız ayarı yapmak için `config.py` dosyasındaki `invert_pan`, `invert_tilt`, `search_start_pan`, `search_start_tilt`, `search_tilt_rows`, `kp_pan` ve `kp_tilt` değerlerini düzenleyebilirsiniz.
