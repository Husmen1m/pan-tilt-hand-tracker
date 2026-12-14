"""Pan-tilt kapali cevrim PD kontrolcusu ve otonom arama durum makinesi."""

from dataclasses import dataclass
from enum import Enum
import math

from config import TrackerConfig


class TrackerMode(Enum):
    """Sistemin calisma durumlari."""

    STARTUP = "STARTUP"
    TRACKING = "TRACKING"
    HOLD = "HOLD"
    MOVING_TO_SEARCH_START = "MOVING_TO_SEARCH_START"
    SEARCHING = "SEARCHING"


@dataclass
class ControlOutput:
    """Her kare icin kontrolcu ciktisi."""

    pan: float
    tilt: float
    mode: TrackerMode
    in_deadzone: bool
    error_x: float
    error_y: float


class PanTiltController:
    """Donanim bagimsiz pan-tilt takip ve etrafi tarama kontrolcusu."""

    def __init__(self, config: TrackerConfig) -> None:
        self.config = config
        self.pan = self._clamp(config.start_pan, config.pan_min, config.pan_max)
        self.tilt = self._clamp(config.start_tilt, config.tilt_min, config.tilt_max)
        self.mode = TrackerMode.STARTUP

        self._startup_elapsed = 0.0
        self._lost_elapsed = 0.0

        self._smooth_x: float | None = None
        self._smooth_y: float | None = None
        self._prev_err_x: float | None = None
        self._prev_err_y: float | None = None

        self._waypoints: list[tuple[float, float]] = []
        self._waypoint_idx = 0
        self._corner_pause_remaining = 0.0

    @staticmethod
    def _clamp(value: float, min_val: float, max_val: float) -> float:
        return max(min_val, min(max_val, value))

    def _reset_tracking_filters(self) -> None:
        self._smooth_x = None
        self._smooth_y = None
        self._prev_err_x = None
        self._prev_err_y = None

    def home(self) -> None:
        """Kamerayi 90, 90 tam karsi baslangic konumuna alir."""
        self.pan = self._clamp(self.config.start_pan, self.config.pan_min, self.config.pan_max)
        self.tilt = self._clamp(self.config.start_tilt, self.config.tilt_min, self.config.tilt_max)
        self.mode = TrackerMode.STARTUP
        self._startup_elapsed = 0.0
        self._lost_elapsed = 0.0
        self._reset_tracking_filters()
        self._waypoints.clear()
        self._waypoint_idx = 0
        self._corner_pause_remaining = 0.0

    def start_search(self) -> None:
        """Arama baslangic noktasina giderek tarama dongusunu baslatir."""
        self.mode = TrackerMode.MOVING_TO_SEARCH_START
        self._lost_elapsed = 0.0
        self._reset_tracking_filters()
        self._waypoints.clear()
        self._waypoint_idx = 0
        self._corner_pause_remaining = 0.0

    def toggle_invert_pan(self) -> bool:
        """Yatay (pan) servo yonunu ters cevirir."""
        self.config.invert_pan = not self.config.invert_pan
        return self.config.invert_pan

    def toggle_invert_tilt(self) -> bool:
        """Dikey (tilt) servo yonunu ters cevirir."""
        self.config.invert_tilt = not self.config.invert_tilt
        return self.config.invert_tilt

    def _step_toward(
        self,
        target_pan: float,
        target_tilt: float,
        speed_deg_per_sec: float,
        dt: float,
    ) -> bool:
        """Mevcut acidan hedef aciya sabit hizla yumusak ilerler; varinca True doner."""
        dp = target_pan - self.pan
        dtilt = target_tilt - self.tilt
        dist = math.hypot(dp, dtilt)
        max_step = max(0.0, speed_deg_per_sec * dt)

        if dist <= max(0.5, max_step):
            self.pan = target_pan
            self.tilt = target_tilt
            return True

        scale = max_step / dist
        self.pan = self._clamp(self.pan + dp * scale, self.config.pan_min, self.config.pan_max)
        self.tilt = self._clamp(self.tilt + dtilt * scale, self.config.tilt_min, self.config.tilt_max)
        return False

    def _build_search_waypoints(
        self,
        start_pan: float,
        start_tilt: float,
    ) -> list[tuple[float, float]]:
        """Baslangic noktasindan baslayan zikzak (raster) arama noktalari uretir."""
        p_low = self._clamp(
            min(self.config.search_pan_min, self.config.search_pan_max),
            self.config.pan_min,
            self.config.pan_max,
        )
        p_high = self._clamp(
            max(self.config.search_pan_min, self.config.search_pan_max),
            self.config.pan_min,
            self.config.pan_max,
        )
        rows = [
            self._clamp(r, self.config.tilt_min, self.config.tilt_max)
            for r in self.config.search_tilt_rows
        ]
        if not rows:
            rows = [start_tilt]

        waypoints: list[tuple[float, float]] = []
        cur_pan = start_pan
        cur_tilt = start_tilt

        for row_tilt in rows:
            if abs(row_tilt - cur_tilt) > 0.1:
                waypoints.append((cur_pan, row_tilt))
                cur_tilt = row_tilt

            target_pan = p_high if abs(cur_pan - p_low) <= abs(cur_pan - p_high) else p_low
            if abs(target_pan - cur_pan) > 0.1:
                waypoints.append((target_pan, cur_tilt))
                cur_pan = target_pan

        return waypoints

    def _update_tracking(self, hand_pos: tuple[float, float], dt: float) -> ControlOutput:
        hx = self._clamp(hand_pos[0], 0.0, 1.0)
        hy = self._clamp(hand_pos[1], 0.0, 1.0)

        if self.mode != TrackerMode.TRACKING or self._smooth_x is None or self._smooth_y is None:
            self.mode = TrackerMode.TRACKING
            self._smooth_x = hx
            self._smooth_y = hy
            self._prev_err_x = None
            self._prev_err_y = None
        else:
            alpha = self._clamp(self.config.target_smoothing_alpha, 0.05, 1.0)
            self._smooth_x = alpha * hx + (1.0 - alpha) * self._smooth_x
            self._smooth_y = alpha * hy + (1.0 - alpha) * self._smooth_y

        self._lost_elapsed = 0.0
        self._waypoints.clear()
        self._waypoint_idx = 0
        self._corner_pause_remaining = 0.0

        err_x = self._smooth_x - 0.5
        err_y = self._smooth_y - 0.5

        eff_x = (
            0.0
            if abs(err_x) <= self.config.deadzone_x
            else math.copysign(abs(err_x) - self.config.deadzone_x, err_x)
        )
        eff_y = (
            0.0
            if abs(err_y) <= self.config.deadzone_y
            else math.copysign(abs(err_y) - self.config.deadzone_y, err_y)
        )
        in_deadzone = eff_x == 0.0 and eff_y == 0.0

        d_err_x = 0.0 if self._prev_err_x is None else (err_x - self._prev_err_x) / dt
        d_err_y = 0.0 if self._prev_err_y is None else (err_y - self._prev_err_y) / dt
        self._prev_err_x = err_x
        self._prev_err_y = err_y

        max_spd = self.config.max_track_speed_deg_per_sec
        vel_x = self._clamp(
            self.config.kp_pan * eff_x + self.config.kd_pan * (d_err_x if eff_x != 0.0 else 0.0),
            -max_spd,
            max_spd,
        )
        vel_y = self._clamp(
            self.config.kp_tilt * eff_y + self.config.kd_tilt * (d_err_y if eff_y != 0.0 else 0.0),
            -max_spd,
            max_spd,
        )

        pan_sign = 1.0 if self.config.invert_pan else -1.0
        tilt_sign = -1.0 if self.config.invert_tilt else 1.0

        self.pan = self._clamp(
            self.pan + pan_sign * vel_x * dt,
            self.config.pan_min,
            self.config.pan_max,
        )
        self.tilt = self._clamp(
            self.tilt + tilt_sign * vel_y * dt,
            self.config.tilt_min,
            self.config.tilt_max,
        )

        return ControlOutput(
            pan=self.pan,
            tilt=self.tilt,
            mode=self.mode,
            in_deadzone=in_deadzone,
            error_x=err_x,
            error_y=err_y,
        )

    def _update_no_hand(self, dt: float) -> ControlOutput:
        self._reset_tracking_filters()

        if self.mode == TrackerMode.TRACKING:
            self.mode = TrackerMode.HOLD
            self._lost_elapsed = 0.0

        if self.mode == TrackerMode.HOLD:
            self._lost_elapsed += dt
            if self._lost_elapsed >= self.config.hand_lost_timeout_sec:
                self.start_search()
            return ControlOutput(self.pan, self.tilt, self.mode, False, 0.0, 0.0)

        if self.mode == TrackerMode.MOVING_TO_SEARCH_START:
            start_pan = self._clamp(
                self.config.search_start_pan,
                self.config.pan_min,
                self.config.pan_max,
            )
            start_tilt = self._clamp(
                self.config.search_start_tilt,
                self.config.tilt_min,
                self.config.tilt_max,
            )
            arrived = self._step_toward(
                start_pan,
                start_tilt,
                self.config.search_move_to_start_speed,
                dt,
            )
            if arrived:
                self._waypoints = self._build_search_waypoints(start_pan, start_tilt)
                self._waypoint_idx = 0
                self._corner_pause_remaining = 0.0
                self.mode = TrackerMode.SEARCHING
            return ControlOutput(self.pan, self.tilt, self.mode, False, 0.0, 0.0)

        if self.mode == TrackerMode.SEARCHING:
            if not self._waypoints:
                return ControlOutput(self.pan, self.tilt, self.mode, False, 0.0, 0.0)

            if self._corner_pause_remaining > 0.0:
                self._corner_pause_remaining = max(0.0, self._corner_pause_remaining - dt)
                return ControlOutput(self.pan, self.tilt, self.mode, False, 0.0, 0.0)

            wp_pan, wp_tilt = self._waypoints[self._waypoint_idx]
            arrived = self._step_toward(
                wp_pan,
                wp_tilt,
                self.config.search_sweep_speed,
                dt,
            )
            if arrived:
                self._waypoint_idx += 1
                if self._waypoint_idx >= len(self._waypoints):
                    self.start_search()
                else:
                    self._corner_pause_remaining = self.config.search_corner_pause_sec
            return ControlOutput(self.pan, self.tilt, self.mode, False, 0.0, 0.0)

        return ControlOutput(self.pan, self.tilt, self.mode, False, 0.0, 0.0)

    def update(self, hand_pos: tuple[float, float] | None, dt: float) -> ControlOutput:
        """Bir karelik zaman adiminda kontrol ve durum makinesini gunceller."""
        dt_clamped = max(0.001, min(dt, 0.15))

        if self.mode == TrackerMode.STARTUP:
            self._startup_elapsed += dt_clamped
            if self._startup_elapsed < self.config.startup_hold_sec:
                return ControlOutput(
                    pan=self.pan,
                    tilt=self.tilt,
                    mode=TrackerMode.STARTUP,
                    in_deadzone=True,
                    error_x=0.0,
                    error_y=0.0,
                )
            # Baslangic suresi doldu: el varsa takibe gec, yoksa arama baslangicina git
            if hand_pos is None:
                self.start_search()
                return ControlOutput(self.pan, self.tilt, self.mode, False, 0.0, 0.0)

        if hand_pos is not None:
            return self._update_tracking(hand_pos, dt_clamped)

        return self._update_no_hand(dt_clamped)
