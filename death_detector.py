"""
DS2 Permadeath Mod — Rilevamento Morte v2
============================================
Cattura lo schermo e rileva la schermata "YOU DIED" di Dark Souls 2.

v2: Logica riscritta per maggiore affidabilità:
  - Analizza SOLO il centro dello schermo (evita HUD)
  - Soglie rilassate per catturare tutte le varianti della death screen
  - Modalità debug per troubleshooting
"""

import time
import logging
import threading
from typing import Callable, Optional

import numpy as np

logger = logging.getLogger(__name__)

# ── Soglie HSV per il rosso ──────────────────────────────────────────────────
# "YOU DIED" in DS2 è rosso scuro/sangue. Il rosso in HSV si divide in due range.
RED_LOWER_1 = np.array([0, 70, 30], dtype=np.uint8)
RED_UPPER_1 = np.array([10, 255, 255], dtype=np.uint8)
RED_LOWER_2 = np.array([170, 70, 30], dtype=np.uint8)
RED_UPPER_2 = np.array([180, 255, 255], dtype=np.uint8)


class DeathDetector:
    """
    Rileva la schermata "YOU DIED" di Dark Souls 2 tramite cattura schermo.

    Logica di rilevamento (v2):
    1. Cattura lo schermo a ~10 FPS
    2. Ritaglia SOLO la zona centrale (30% altezza, 50% larghezza)
       → evita completamente HUD (HP in alto-sx, items in basso-sx, stamina in basso-dx)
    3. Controlla che la zona centrale sia molto scura (media luminosità < 50)
    4. Cerca pixel rossi nella zona centrale (la scritta "YOU DIED")
    5. Se trovati: conferma su N frame consecutivi
    """

    def __init__(
        self,
        on_death: Optional[Callable] = None,
        capture_fps: int = 10,
        consecutive_frames: int = 3,
        darkness_threshold: int = 55,
        red_ratio_min: float = 0.003,
        red_ratio_max: float = 0.25,
        match_threshold: float = 0.70,
        debug: bool = False,
        process_name: str = "DarkSoulsII.exe",
    ):
        self.on_death = on_death
        self.capture_fps = capture_fps
        self.consecutive_frames = consecutive_frames
        self.darkness_threshold = darkness_threshold
        self.red_ratio_min = red_ratio_min
        self.red_ratio_max = red_ratio_max
        self.match_threshold = match_threshold
        self.debug = debug
        self.process_name = process_name

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._death_frame_count = 0
        self._capture_engine = None
        self._cv2 = None
        self._template = None

        # Debug stats
        self.last_brightness = 0.0
        self.last_red_ratio = 0.0
        self.last_match_score = 0.0
        self.last_detection = False
        self.total_frames = 0

    def _init_capture(self):
        """Inizializza il motore di cattura schermo."""
        # Prova dxcam prima (migliore per fullscreen esclusivo)
        try:
            import dxcam
            self._capture_engine = "dxcam"
            self._dxcam_camera = dxcam.create()
            logger.info("✅ Motore di cattura: DXcam (ottimale per fullscreen)")
            return
        except ImportError:
            logger.debug("DXcam non installato, provo MSS...")
        except Exception as e:
            logger.warning(f"DXcam errore: {e}, provo MSS...")

        # Fallback: mss
        try:
            import mss
            self._capture_engine = "mss"
            self._mss = mss.mss()
            logger.info("✅ Motore di cattura: MSS (borderless/windowed)")
            return
        except ImportError:
            pass

        raise RuntimeError(
            "Nessun motore di cattura disponibile!\n"
            "Installa: pip install mss"
        )

    def _init_cv2(self):
        """Inizializza OpenCV."""
        try:
            import cv2
            self._cv2 = cv2
        except ImportError:
            raise RuntimeError("OpenCV non disponibile! pip install opencv-python-headless")

    def get_game_window_rect(self) -> Optional[dict]:
        """Ottiene le coordinate della finestra di gioco per la cattura mirata."""
        import ctypes
        from ctypes import wintypes
        
        hwnd = ctypes.windll.user32.FindWindowW(None, "DARK SOULS II")
        if not hwnd:
            return None
            
        rect = ctypes.wintypes.RECT()
        if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            # Controlla se la finestra è ridotta a icona
            if ctypes.windll.user32.IsIconic(hwnd):
                return None
                
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            
            # Evita rettangoli invalidi
            if w <= 100 or h <= 100:
                return None
                
            return {
                "top": rect.top,
                "left": rect.left,
                "width": w,
                "height": h
            }
        return None

    def _capture_frame(self) -> Optional[np.ndarray]:
        """Cattura un frame dallo schermo. Ritorna BGR array o None."""
        try:
            if self._capture_engine == "dxcam":
                frame = self._dxcam_camera.grab()
                if frame is not None:
                    return self._cv2.cvtColor(frame, self._cv2.COLOR_RGB2BGR)
                return None

            elif self._capture_engine == "mss":
                rect = self.get_game_window_rect()
                if rect is not None:
                    # Cattura mirata della finestra di gioco
                    screenshot = self._mss.grab(rect)
                else:
                    # Fallback al monitor primario
                    monitor = self._mss.monitors[1]
                    screenshot = self._mss.grab(monitor)
                    
                frame = np.array(screenshot)
                return self._cv2.cvtColor(frame, self._cv2.COLOR_BGRA2BGR)

        except Exception as e:
            logger.debug(f"Errore cattura: {e}")
            return None

    def analyze_frame(self, frame: np.ndarray) -> bool:
        """
        Analizza un frame per la schermata "SEI MORTO" / "YOU DIED".
        
        Ridimensiona il frame a 686px di larghezza per uniformare tutte le risoluzioni,
        estrae la maschera del rosso e la confronta con il template salvato
        tramite cv2.matchTemplate.
        """
        cv2 = self._cv2
        h, w = frame.shape[:2]

        # 1. Ridimensiona il frame a larghezza standard 686 (preserva aspect ratio)
        target_w = 686
        target_h = int(h * (target_w / w))
        resized = cv2.resize(frame, (target_w, target_h))

        # 2. Ritaglia la zona inferiore-centrale (40% - 85% altezza, 15% - 85% larghezza)
        # dove appare la scritta di morte
        y1, y2 = int(target_h * 0.40), int(target_h * 0.85)
        x1, x2 = int(target_w * 0.15), int(target_w * 0.85)
        center = resized[y1:y2, x1:x2]

        # 3. La zona centrale deve essere scura (luminosità media <= darkness_threshold)
        gray_center = cv2.cvtColor(center, cv2.COLOR_BGR2GRAY)
        avg_brightness = float(np.mean(gray_center))
        self.last_brightness = avg_brightness

        if avg_brightness > self.darkness_threshold:
            self.last_detection = False
            self.last_red_ratio = 0.0
            return False

        # 4. Estrae la maschera del rosso (HSV)
        hsv = cv2.cvtColor(center, cv2.COLOR_BGR2HSV)
        RED_LOWER_1 = np.array([0, 70, 30], dtype=np.uint8)
        RED_UPPER_1 = np.array([10, 255, 255], dtype=np.uint8)
        RED_LOWER_2 = np.array([170, 70, 30], dtype=np.uint8)
        RED_UPPER_2 = np.array([180, 255, 255], dtype=np.uint8)
        red_mask_game = cv2.inRange(hsv, RED_LOWER_1, RED_UPPER_1) | cv2.inRange(hsv, RED_LOWER_2, RED_UPPER_2)

        # Rapporto pixel rossi per debug
        total_px = center.shape[0] * center.shape[1]
        red_px = int(np.count_nonzero(red_mask_game))
        red_ratio = red_px / total_px if total_px > 0 else 0
        self.last_red_ratio = red_ratio

        # 5. Template Matching
        if self._template is None:
            self.last_detection = False
            return False

        # Se la maschera di gioco è più piccola del template (caso anomalo), evita crash
        if red_mask_game.shape[0] < self._template.shape[0] or red_mask_game.shape[1] < self._template.shape[1]:
            self.last_detection = False
            return False

        res = cv2.matchTemplate(red_mask_game, self._template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, _ = cv2.minMaxLoc(res)
        self.last_match_score = float(max_val)

        is_death = max_val >= self.match_threshold

        if is_death:
            logger.info(
                f"🔴 Rilevata possibile morte! Match score={max_val:.4f} (Soglia: >= {self.match_threshold}), "
                f"brightness={avg_brightness:.1f}, red_ratio={red_ratio:.4f}"
            )

        self.last_detection = is_death
        return is_death

    def is_game_active(self) -> bool:
        """Controlla se il gioco è la finestra attiva in primo piano (evita falsi positivi)."""
        import ctypes
        import os
        try:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if not hwnd:
                return False
            pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == 0:
                return False
            
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            h_process = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if not h_process:
                return False
            
            try:
                buf = ctypes.create_unicode_buffer(260)
                size = ctypes.c_ulong(260)
                if ctypes.windll.kernel32.QueryFullProcessImageNameW(h_process, 0, buf, ctypes.byref(size)):
                    exe_name = os.path.basename(buf.value)
                    return exe_name.lower() == self.process_name.lower()
            finally:
                ctypes.windll.kernel32.CloseHandle(h_process)
        except Exception as e:
            logger.debug(f"Errore controllo finestra attiva: {e}")
            # In caso di errore, ritorna True per non bloccare
            return True
        return False

    def _detection_loop(self):
        """Loop principale di rilevamento."""
        logger.info("▶ Loop di rilevamento avviato")
        frame_interval = 1.0 / self.capture_fps
        self._death_frame_count = 0
        self.total_frames = 0

        while not self._stop_event.is_set():
            start_time = time.time()
            self.total_frames += 1

            # Evita falsi positivi se il gioco non è la finestra attiva
            if not self.is_game_active():
                self._stop_event.wait(frame_interval)
                continue

            frame = self._capture_frame()
            if frame is None:
                # Frame nullo — potrebbe essere fullscreen esclusivo
                if self.total_frames % 50 == 0:
                    logger.warning(
                        "⚠ Cattura schermo restituisce frame vuoti. "
                        "Prova a usare Borderless Windowed."
                    )
                self._stop_event.wait(frame_interval)
                continue

            # Controlla se lo schermo è tutto nero (cattura fallita)
            if np.mean(frame) < 2:
                if self.total_frames % 50 == 0:
                    logger.warning(
                        "⚠ Frame completamente nero — la cattura potrebbe non "
                        "funzionare in Fullscreen esclusivo."
                    )
                self._stop_event.wait(frame_interval)
                continue

            is_death = self.analyze_frame(frame)

            if is_death:
                self._death_frame_count += 1
                logger.info(
                    f"☠ Frame morte #{self._death_frame_count}/"
                    f"{self.consecutive_frames}"
                )

                if self._death_frame_count >= self.consecutive_frames:
                    logger.info("💀💀💀 MORTE CONFERMATA!")
                    self._death_frame_count = 0
                    if self.on_death:
                        self.on_death()
                    # Pausa lunga per evitare trigger multipli
                    self._stop_event.wait(15.0)
                    continue
            else:
                if self._death_frame_count > 0:
                    logger.debug(
                        f"Reset contatore (era a {self._death_frame_count}). "
                        f"brightness={self.last_brightness:.1f}, "
                        f"red={self.last_red_ratio:.4f}"
                    )
                self._death_frame_count = 0

            # Log periodico debug
            if self.debug and self.total_frames % 30 == 0:
                logger.info(
                    f"[DEBUG] frame={self.total_frames}, "
                    f"brightness={self.last_brightness:.1f}, "
                    f"red_ratio={self.last_red_ratio:.5f}"
                )

            elapsed = time.time() - start_time
            sleep_time = max(0, frame_interval - elapsed)
            if sleep_time > 0:
                self._stop_event.wait(sleep_time)

        logger.info("⏹ Loop di rilevamento fermato")

    def _extract_template_from_screenshot(self, image_path: str) -> Optional[np.ndarray]:
        """Estrae la maschera del rosso dal testo 'SEI MORTO' di uno screenshot."""
        cv2 = self._cv2
        img = cv2.imread(image_path)
        if img is None:
            return None
            
        h, w = img.shape[:2]
        # Ridimensiona a larghezza standard 686 (per uniformare tutte le risoluzioni)
        target_w = 686
        target_h = int(h * (target_w / w))
        resized = cv2.resize(img, (target_w, target_h))
        
        # Ritaglia la zona in cui appare il testo (40% - 85% altezza, 15% - 85% larghezza)
        y1, y2 = int(target_h * 0.40), int(target_h * 0.85)
        x1, x2 = int(target_w * 0.15), int(target_w * 0.85)
        center = resized[y1:y2, x1:x2]
        
        hsv = cv2.cvtColor(center, cv2.COLOR_BGR2HSV)
        RED_LOWER_1 = np.array([0, 70, 30], dtype=np.uint8)
        RED_UPPER_1 = np.array([10, 255, 255], dtype=np.uint8)
        RED_LOWER_2 = np.array([170, 70, 30], dtype=np.uint8)
        RED_UPPER_2 = np.array([180, 255, 255], dtype=np.uint8)
        red_mask = cv2.inRange(hsv, RED_LOWER_1, RED_UPPER_1) | cv2.inRange(hsv, RED_LOWER_2, RED_UPPER_2)
        
        # Trova i contorni delle lettere per fare un crop stretto della scritta
        contours, _ = cv2.findContours(red_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        bounding_boxes = []
        for cnt in contours:
            cx, cy, cw, ch = cv2.boundingRect(cnt)
            # Filtra i contorni piccoli/rumore
            if cw >= 2 and ch >= 5:
                bounding_boxes.append((cx, cy, cw, ch))
                
        if not bounding_boxes:
            return None
            
        # Determina il rettangolo contenitore di tutti i caratteri
        min_x = min(box[0] for box in bounding_boxes)
        max_x = max(box[0] + box[2] for box in bounding_boxes)
        min_y = min(box[1] for box in bounding_boxes)
        max_y = max(box[1] + box[3] for box in bounding_boxes)
        
        # Aggiunge un piccolo padding
        pad = 2
        min_x = max(0, min_x - pad)
        max_x = min(red_mask.shape[1], max_x + pad)
        min_y = max(0, min_y - pad)
        max_y = min(red_mask.shape[0], max_y + pad)
        
        template_mask = red_mask[min_y:max_y, min_x:max_x]
        return template_mask

    def _load_template(self):
        """Carica il template per la scritta 'SEI MORTO'."""
        import base64
        import os
        
        cv2 = self._cv2
        
        # 1. Prova a caricare da screenshot locale dell'utente
        for filename in ["death_screen.jpg", "death_screen.png"]:
            path = os.path.join(os.path.dirname(__file__), filename)
            if os.path.exists(path):
                try:
                    template_mask = self._extract_template_from_screenshot(path)
                    if template_mask is not None:
                        logger.info(f"✅ Caricato template personalizzato da: {filename} ({template_mask.shape[1]}x{template_mask.shape[0]})")
                        self._template = template_mask
                        # Salva copia della maschera per debug diagnostico
                        cv2.imwrite("sei_morto_template_mask.png", template_mask)
                        return
                except Exception as e:
                    logger.warning(f"Errore nell'estrazione del template da {filename}: {e}")
                    
        # 2. Fallback: carica il template predefinito (base64)
        try:
            SEI_MORTO_BASE64 = (
                "iVBORw0KGgoAAAANSUhEUgAAAOkAAAA0CAAAAABK/EDOAAAFhklEQVRoBeXBW47E2JUEMMb"
                "+Fx1zrl6ZqpTcmC8baDL+LeLfIv4t4q5G/BfVIf4/inhUQtzUJpZ6Eoe6xF+1i1e1i49aopb"
                "4qD/ipv6jiEOJTYlNPYlDneJXbeJF7eKjxKFGXOojtcRHPUgdInYldkXsaolDjbjUEo9qiRe"
                "1xEeJLzXiUktsaolDjdjVEptaInYlDiV2tcSpiEuNeFEjXtQSlyK+1YhLjdjVErsiDjXiVER"
                "sSlwqdjXio8SlRryoJR7VEpci7mrEqUYcasSuxKWIS4nYlLhU7GrER4lLjXhRSzyqJU5F/FX"
                "EqUYcaolNxUcRHxWxlHhSI75UXGrEi1riUS1xKuKvGnGoEacasan4KOJLI5YSj4p4UyNe1CY"
                "e1CYORfwq4lAjTjXiQRF3sZR4VMSrIt7UEg9qE4ciftWIXY24FPGgiLtYinhSxKsi3tQSD2q"
                "JQxFPitjViEsRD4q4i6WIJ0W8KuJNbeJHbeJQxJMasakRlyIeFHEXSxFPinhVxJvaxI/axK5"
                "GPKkRuyIuRTwo4i6WIp4U8aqIN7WJH02N2NWIJzViV8SliAdF3MVSIx4U8aqIFxU14q+mRmx"
                "qxLMasSniUsSDIu5iqSV+FfGqiDeNGvFXo4hNjXhWIzZFnGrEgyLuYlNL/CjiVRFvGoq4q1D"
                "EpkY8qxGbIk5FPCniLja1ib+KeFXEm4YacdOgiE0RL2rEpohTEU+KuItN7eKPIk6NuyJeVKg"
                "RNw2K2NSIZ7XEqBGHIh4VcRe72sVdEbsSd0W8aIwa8aOIpZZ4USNGjdgV8ayIuzjULm5qxKg"
                "RmyJeFHEXhzrEt7qLmyJeNEaN+NIYRSy1xIsaMWoJasSbIu7iVIf4UktqF3dFvGgsNeJSMYa"
                "oqkVNWLUl3hXxF181C4+asRSxF0RLxpLjbg0liKWWuJFjRj1Jd4VcRdfaheXInYl7op40Vhq"
                "iUPFUsRSS7yoEaNGqCVeFXEX32oXpyJOjbsiXjQ2NeLQ2BSx1BIvasSoEdSIV0XcxU1t4lTE"
                "qXFXxIvGpkYcGpsillriRY1Yihg14k0Rd3FXmzgU8aqIF41NLbFp7IpYaokXNWIpYtSIN0Xc"
                "xV1t4lDEqyJeNHY1YtNYFbHUEi9qxKgRo5Z4UcRd/FFLHIp4VcSLxq6WWBq7IjY14lktMWrE"
                "UiNeFHEXf9WIQxGvinjRONSI0TgUsakRz2qJUSM2NeJZEXfxo4hDEa+KeNE41BI0DkVsasSz"
                "GrHUiE2NeFbEXfwo4lDEqyL+US2h4lDEppZ4VCOWGrGpJR4VcRc/ijgU8aqIf1YjNE41YlMj"
                "HtWIpUbsasSjIu7iVIR4V8VHER4241IibIi61xKk28UctcROUOBVxqk1casSuRjyqEZcSH7X"
                "ER434VsSllrjUEn/UEjdBEbsiLrWLXS2xq138qiUuJT5qEx814qPER23io5a4qV18i1HEUs"
                "SpvkQdYlOn+KsOcWpc6hKXWmJXxEcdakaMGoarjXhRSzyqJU5F/FHGqEZcaolvJXY14lmJSw"
                "34qE181IgPHfElNkUU8VGXoHaxq1P8VYd4Upf4UiPUiG/1EZfaxKVO8SV2tcT/iIoHjV9F/"
                "KP4t4t/i/wA6GCVTZLJ68AAAAABJRU5ErkJggg=="
            )
            img_data = base64.b64decode(SEI_MORTO_BASE64)
            np_arr = np.frombuffer(img_data, np.uint8)
            template_mask = cv2.imdecode(np_arr, cv2.IMREAD_GRAYSCALE)
            if template_mask is not None:
                logger.info(f"ℹ️ Caricato template predefinito base64 'SEI MORTO' ({template_mask.shape[1]}x{template_mask.shape[0]})")
                self._template = template_mask
                cv2.imwrite("sei_morto_template_mask.png", template_mask)
                return
        except Exception as e:
            logger.error(f"Errore nel caricamento del template base64: {e}")
            
        raise RuntimeError("Impossibile caricare o generare un template per il rilevamento morte!")

    def start(self):
        """Avvia il rilevamento in un thread separato."""
        if self._running:
            return

        self._init_cv2()
        self._init_capture()
        self._load_template()

        self._stop_event.clear()
        self._running = True
        self._death_frame_count = 0
        self._thread = threading.Thread(
            target=self._detection_loop, daemon=True, name="DeathDetector"
        )
        self._thread.start()

    def stop(self):
        """Ferma il rilevamento."""
        if not self._running:
            return

        self._stop_event.set()
        self._running = False

        if self._thread and self._thread.is_alive():
            if threading.current_thread() != self._thread:
                self._thread.join(timeout=5.0)

        if self._capture_engine == "dxcam" and hasattr(self, "_dxcam_camera"):
            try:
                self._dxcam_camera.release()
            except Exception:
                pass

        if self._capture_engine == "mss" and hasattr(self, "_mss"):
            try:
                self._mss.close()
            except Exception:
                pass

        self._capture_engine = None
        self._death_frame_count = 0

    @property
    def is_running(self) -> bool:
        return self._running
