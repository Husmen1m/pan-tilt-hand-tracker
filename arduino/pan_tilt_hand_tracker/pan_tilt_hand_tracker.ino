#include <Servo.h>

// Donanim pinleri (Arduino Uno R3)
constexpr uint8_t PAN_PIN = 9;   // Alt servo (yatay eksen)
constexpr uint8_t TILT_PIN = 10; // Ust servo (dikey eksen)

// Acilis ve merkez konumu (tam karsiya bakis)
constexpr int START_PAN = 90;
constexpr int START_TILT = 90;

// Mekanik guvenlik sinirlari (derece)
constexpr int PAN_MIN = 10;
constexpr int PAN_MAX = 170;
constexpr int TILT_MIN = 30;
constexpr int TILT_MAX = 150;

// Adimlama hiz sinirlari (ms/derece)
constexpr unsigned long STEP_INTERVAL_MS_DEFAULT = 10; // ~100 derece/sn max
constexpr unsigned long STEP_INTERVAL_MS_MIN = 4;
constexpr unsigned long STEP_INTERVAL_MS_MAX = 50;

// Seri haberlesme tamponu (heap fragmantasyonunu onlemek icin sabit dizi)
constexpr size_t RX_BUF_SIZE = 32;

Servo panServo;
Servo tiltServo;

int currentPan = START_PAN;
int currentTilt = START_TILT;
int targetPan = START_PAN;
int targetTilt = START_TILT;

unsigned long stepIntervalMs = STEP_INTERVAL_MS_DEFAULT;
unsigned long lastStepMs = 0;

char rxBuf[RX_BUF_SIZE];
size_t rxIndex = 0;

int clampInt(int value, int minVal, int maxVal) {
  if (value < minVal) {
    return minVal;
  }
  if (value > maxVal) {
    return maxVal;
  }
  return value;
}

void processCommand(const char* cmd) {
  if (cmd[0] == '\0') {
    return;
  }

  // H: Merkez konuma (90, 90) don
  if (cmd[0] == 'H' && cmd[1] == '\0') {
    targetPan = START_PAN;
    targetTilt = START_TILT;
    return;
  }

  // PING: Baglanti ve mevcut aci dogrulamasi
  if (strcmp(cmd, "PING") == 0) {
    Serial.print(F("PONG "));
    Serial.print(currentPan);
    Serial.print(',');
    Serial.println(currentTilt);
    return;
  }

  // D<ms>: Servo adim gecikmesini (ms) ayarla
  if (cmd[0] == 'D') {
    long val = atol(cmd + 1);
    if (val > 0) {
      stepIntervalMs = (unsigned long)clampInt((int)val, (int)STEP_INTERVAL_MS_MIN, (int)STEP_INTERVAL_MS_MAX);
    }
    return;
  }

  // P<pan>,T<tilt>: Hedef pan/tilt acilarini guncelle
  if (cmd[0] == 'P') {
    const char* tPtr = strchr(cmd, 'T');
    if (tPtr == nullptr) {
      return;
    }
    int parsedPan = atoi(cmd + 1);
    int parsedTilt = atoi(tPtr + 1);
    targetPan = clampInt(parsedPan, PAN_MIN, PAN_MAX);
    targetTilt = clampInt(parsedTilt, TILT_MIN, TILT_MAX);
  }
}

void readSerialCommands() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r') {
      continue;
    }
    if (c == '\n') {
      rxBuf[rxIndex] = '\0';
      processCommand(rxBuf);
      rxIndex = 0;
    } else if (rxIndex < RX_BUF_SIZE - 1) {
      rxBuf[rxIndex++] = c;
    } else {
      // Tampon tasti: bozuk satiri temizle
      rxIndex = 0;
    }
  }
}

void stepServos() {
  unsigned long now = millis();
  if (now - lastStepMs < stepIntervalMs) {
    return;
  }
  lastStepMs = now;

  if (currentPan < targetPan) {
    currentPan++;
    panServo.write(currentPan);
  } else if (currentPan > targetPan) {
    currentPan--;
    panServo.write(currentPan);
  }

  if (currentTilt < targetTilt) {
    currentTilt++;
    tiltServo.write(currentTilt);
  } else if (currentTilt > targetTilt) {
    currentTilt--;
    tiltServo.write(currentTilt);
  }
}

void setup() {
  Serial.begin(115200);

  currentPan = START_PAN;
  currentTilt = START_TILT;
  targetPan = START_PAN;
  targetTilt = START_TILT;

  // Ilk acilista sicramayi onlemek icin attach() oncesi 90,90 yazilir
  panServo.write(START_PAN);
  tiltServo.write(START_TILT);
  panServo.attach(PAN_PIN);
  tiltServo.attach(TILT_PIN);

  lastStepMs = millis();

  Serial.print(F("READY "));
  Serial.print(START_PAN);
  Serial.print(',');
  Serial.println(START_TILT);
}

void loop() {
  readSerialCommands();
  stepServos();
}
