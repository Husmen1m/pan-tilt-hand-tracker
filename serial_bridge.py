"""Arduino Uno R3 ile USB seri haberlesme koprusu ve port otomatik algilama."""

import time

import serial
from serial.tools import list_ports

from config import TrackerConfig


KNOWN_USB_SERIAL_VIDS = {
    0x2341,  # Arduino SA
    0x2A03,  # Arduino.org
    0x1A86,  # CH340 / CH341 klon Uno
    0x0403,  # FTDI
    0x10C4,  # CP210x
}

USB_SERIAL_KEYWORDS = (
    "arduino",
    "ch340",
    "usb serial",
    "usb-serial",
    "uno",
    "ftdi",
    "cp210",
)


def format_command(pan: float, tilt: float) -> str:
    """Pan/tilt acilarini Arduino seri protokol formatina cevirir."""
    return f"P{int(round(pan))},T{int(round(tilt))}\n"


class ArduinoSerialBridge:
    """Arduino'ya tekil ve hiz sinirli servo aci komutlari gonderen kopru."""

    def __init__(
        self,
        port: str | None = None,
        baud_rate: int = 115200,
        min_interval_sec: float = 0.03,
        simulate: bool = False,
        home_pan: float = 90.0,
        home_tilt: float = 90.0,
    ) -> None:
        self.port = port
        self.baud_rate = baud_rate
        self.min_interval_sec = min_interval_sec
        self.simulate = simulate
        self.home_pan = int(round(home_pan))
        self.home_tilt = int(round(home_tilt))

        self._serial: serial.Serial | None = None
        self._connected = False
        self.active_port: str | None = None
        self._last_sent: tuple[int, int] | None = None
        self._last_send_time = 0.0

    @classmethod
    def from_config(cls, config: TrackerConfig, simulate: bool = False) -> "ArduinoSerialBridge":
        return cls(
            port=config.serial_port,
            baud_rate=config.baud_rate,
            min_interval_sec=config.serial_min_interval_sec,
            simulate=simulate,
            home_pan=config.start_pan,
            home_tilt=config.start_tilt,
        )

    @staticmethod
    def _is_bluetooth_port(port_info) -> bool:
        desc = (port_info.description or "").lower()
        hwid = (port_info.hwid or "").lower()
        return "bluetooth" in desc or "bthenum" in hwid

    @classmethod
    def _rank_port(cls, port_info) -> int:
        score = 0
        if getattr(port_info, "vid", None) in KNOWN_USB_SERIAL_VIDS:
            score += 10
        desc = (port_info.description or "").lower()
        if any(kw in desc for kw in USB_SERIAL_KEYWORDS):
            score += 5
        if "usb" in (port_info.hwid or "").lower():
            score += 2
        return score

    @classmethod
    def list_candidate_ports(cls) -> list:
        """Bluetooth portlarini dislayarak aday seri portlari oncelik sirasina gore listeler."""
        ports = [p for p in list_ports.comports() if not cls._is_bluetooth_port(p)]
        ports.sort(key=cls._rank_port, reverse=True)
        return ports

    def _wait_for_ready_or_ping(self, ser: serial.Serial, timeout_sec: float = 2.5) -> bool:
        deadline = time.monotonic() + timeout_sec
        ping_sent = False

        while time.monotonic() < deadline:
            if ser.in_waiting > 0:
                raw = ser.readline()
                line = raw.decode("ascii", errors="ignore").strip()
                if line.startswith("READY") or line.startswith("PONG"):
                    return True
            elif not ping_sent and (deadline - time.monotonic()) < 0.8:
                ser.write(b"PING\n")
                ser.flush()
                ping_sent = True
            time.sleep(0.03)
        return False

    def _probe_port(self, device: str) -> bool:
        try:
            with serial.Serial(device, self.baud_rate, timeout=0.2, write_timeout=0.5) as ser:
                return self._wait_for_ready_or_ping(ser, timeout_sec=2.5)
        except (serial.SerialException, OSError):
            return False

    def find_arduino_port(self) -> str | None:
        """Uygun USB seri portlarinda Arduino el sikismasini (READY/PONG) dener."""
        candidates = self.list_candidate_ports()
        for candidate in candidates:
            if self._probe_port(candidate.device):
                return candidate.device
        return None

    def connect(self) -> bool:
        """Arduino'ya baglanir veya simulasyon modunu baslatir."""
        if self.simulate:
            self._connected = True
            self.active_port = "SIM"
            print("[SERI] Simulasyon modu aktif (Arduino baglantisi olmadan calisiyor).")
            return True

        target_port = self.port
        if target_port is None:
            print("[SERI] Arduino otomatik araniyor...")
            target_port = self.find_arduino_port()
            if target_port is None:
                all_ports = [(p.device, p.description) for p in list_ports.comports()]
                print("[HATA] Arduino Uno R3 bulunamadi!")
                print(f"       Bulunan portlar: {all_ports if all_ports else 'Hicbiri'}")
                print("       Cozum: USB kablosunu kontrol edin, portu '--port COMx' ile belirtin")
                print("       veya kamerayi test etmek icin '--simulate' parametresini kullanin.")
                return False

        try:
            ser = serial.Serial(target_port, self.baud_rate, timeout=0.2, write_timeout=0.5)
        except (serial.SerialException, OSError) as exc:
            print(f"[HATA] {target_port} portu acilamadi: {exc}")
            return False

        # Arduino Uno acilista DTR sinyali ile resetlenir; READY beklenir
        ready = self._wait_for_ready_or_ping(ser, timeout_sec=2.5)
        if not ready:
            print(f"[UYARI] {target_port} acildi ancak READY yaniti alinamadi; devam ediliyor.")

        self._serial = ser
        self._connected = True
        self.active_port = target_port
        self._last_sent = None
        self._last_send_time = 0.0
        print(f"[SERI] Baglandi: {target_port} @ {self.baud_rate} baud")
        return True

    def send_angles(self, pan: float, tilt: float, force: bool = False) -> bool:
        """Yalnizca degisen pan/tilt degerlerini hiz sinirli sekilde gonderir."""
        if not self._connected:
            return False

        pan_i = int(round(pan))
        tilt_i = int(round(tilt))
        now = time.monotonic()

        if not force:
            if self._last_sent == (pan_i, tilt_i):
                return False
            if (now - self._last_send_time) < self.min_interval_sec:
                return False

        cmd = format_command(pan_i, tilt_i)
        self._last_sent = (pan_i, tilt_i)
        self._last_send_time = now

        if self.simulate:
            return True

        if self._serial is None:
            return False

        try:
            self._serial.write(cmd.encode("ascii"))
            return True
        except (serial.SerialException, OSError) as exc:
            print(f"[HATA] Seri yazma hatasi: {exc}")
            return False

    def send_home(self) -> bool:
        """Arduino'ya H (90,90 merkez) komutunu gonderir."""
        if not self._connected:
            return False

        self._last_sent = (self.home_pan, self.home_tilt)
        self._last_send_time = time.monotonic()

        if self.simulate:
            return True

        if self._serial is None:
            return False

        try:
            self._serial.write(b"H\n")
            self._serial.flush()
            return True
        except (serial.SerialException, OSError) as exc:
            print(f"[HATA] Home komutu gonderilemedi: {exc}")
            return False

    def close(self, home_on_exit: bool = True) -> None:
        """Cikista servolari guvenli sekilde merkeze alip portu kapatir."""
        if not self._connected:
            return

        if home_on_exit:
            self.send_home()
            if not self.simulate:
                time.sleep(0.15)

        if self._serial is not None:
            try:
                self._serial.flush()
                self._serial.close()
            except (serial.SerialException, OSError):
                pass
            self._serial = None

        self._connected = False
