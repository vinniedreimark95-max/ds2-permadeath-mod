"""
DS2 Permadeath Mod — Applicazione Principale
==============================================
GUI tkinter con monitoraggio processo DS2 e orchestrazione
del rilevamento morte + gestione salvataggi.

Utilizzo:
    python main.py
"""

import os
import sys
import time
import logging
import threading
import tkinter as tk
from tkinter import messagebox
from pathlib import Path
from typing import Optional

# Aggiungi la directory corrente al path per gli import
sys.path.insert(0, str(Path(__file__).parent))

# Imposta DPI awareness per evitare problemi di coordinate con lo scaling schermo su Windows
try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1) # PROCESS_SYSTEM_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

from config import Config
from save_manager import SaveManager
from death_detector import DeathDetector

# ── Logging ──────────────────────────────────────────────────────────────────
log_dir = Path(__file__).parent / "logs"
log_dir.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(log_dir / "permadeath.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("DS2Permadeath")


# ── Colori e Stile ───────────────────────────────────────────────────────────
COLORS = {
    "bg_dark": "#0d0d0d",
    "bg_panel": "#1a1a1a",
    "bg_card": "#242424",
    "red": "#c0392b",
    "red_bright": "#e74c3c",
    "red_dark": "#8b0000",
    "gold": "#d4a017",
    "gold_dim": "#8b7d3c",
    "text_primary": "#e8e8e8",
    "text_secondary": "#888888",
    "text_muted": "#555555",
    "green": "#27ae60",
    "green_dark": "#1e8449",
    "border": "#333333",
}

FONT_TITLE = ("Segoe UI", 22, "bold")
FONT_SUBTITLE = ("Segoe UI", 9)
FONT_STATUS = ("Segoe UI", 13)
FONT_BUTTON = ("Segoe UI", 11, "bold")
FONT_INFO = ("Segoe UI", 9)
FONT_SMALL = ("Segoe UI", 8)


def is_process_running(process_name: str) -> bool:
    """Controlla se un processo è in esecuzione (Windows)."""
    try:
        import ctypes
        from ctypes import wintypes

        # Usa CreateToolhelp32Snapshot per enumerare i processi
        TH32CS_SNAPPROCESS = 0x00000002

        class PROCESSENTRY32(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_char * 260),
            ]

        kernel32 = ctypes.windll.kernel32
        snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snapshot == -1:
            return False

        pe32 = PROCESSENTRY32()
        pe32.dwSize = ctypes.sizeof(PROCESSENTRY32)

        if kernel32.Process32First(snapshot, ctypes.byref(pe32)):
            while True:
                name = pe32.szExeFile.decode("utf-8", errors="ignore")
                if name.lower() == process_name.lower():
                    kernel32.CloseHandle(snapshot)
                    return True
                if not kernel32.Process32Next(snapshot, ctypes.byref(pe32)):
                    break

        kernel32.CloseHandle(snapshot)
        return False
    except Exception:
        # Fallback: usa tasklist
        try:
            import subprocess
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {process_name}"],
                capture_output=True, text=True, timeout=5
            )
            return process_name.lower() in result.stdout.lower()
        except Exception:
            return False





class GameOverOverlay:
    """Overlay fullscreen GAME OVER con effetto fade rosso."""

    def __init__(self, parent_root: tk.Tk):
        self._parent = parent_root
        self._window: Optional[tk.Toplevel] = None

    def show(self, message: str = "GAME OVER"):
        """Mostra l'overlay GAME OVER."""
        if self._window is not None:
            return

        self._window = tk.Toplevel(self._parent)
        self._window.attributes("-fullscreen", True)
        self._window.attributes("-topmost", True)
        self._window.configure(bg="black")
        self._window.overrideredirect(True)

        # Container principale
        container = tk.Frame(self._window, bg="black")
        container.place(relx=0.5, rely=0.5, anchor="center")

        # Teschio
        skull = tk.Label(
            container, text="☠", font=("Segoe UI Emoji", 80),
            fg=COLORS["red"], bg="black"
        )
        skull.pack()

        # GAME OVER
        title = tk.Label(
            container, text=message,
            font=("Segoe UI", 52, "bold"),
            fg=COLORS["red_bright"], bg="black"
        )
        title.pack(pady=(10, 5))

        # Sottotitolo
        sub = tk.Label(
            container, text="P E R M A D E A T H",
            font=("Segoe UI", 18), fg=COLORS["red_dark"], bg="black",
        )
        sub.pack()

        # Messaggio salvataggio
        save_msg = tk.Label(
            container, text="Il tuo salvataggio è stato eliminato.",
            font=("Segoe UI", 12), fg=COLORS["text_secondary"], bg="black",
        )
        save_msg.pack(pady=(30, 10))

        # Istruzione chiusura
        close_msg = tk.Label(
            container,
            text="Premi un tasto qualsiasi o clicca per chiudere",
            font=("Segoe UI", 10), fg=COLORS["text_muted"], bg="black",
        )
        close_msg.pack(pady=(20, 0))

        # Chiudi con qualsiasi input
        self._window.bind("<Key>", lambda e: self.hide())
        self._window.bind("<Button-1>", lambda e: self.hide())
        self._window.focus_force()

    def hide(self):
        """Nasconde l'overlay."""
        if self._window:
            self._window.destroy()
            self._window = None

    @property
    def is_visible(self) -> bool:
        return self._window is not None


class PermadeathApp:
    """Applicazione principale della mod Permadeath."""

    def __init__(self):
        self.config = Config.load()
        self.save_manager = SaveManager(self.config)
        self.death_detector: Optional[DeathDetector] = None
        self.overlay: Optional[GameOverOverlay] = None

        # Stato
        self._active = self.config.permadeath_active
        self._ds2_running = False
        self._monitoring = False
        self._death_triggered = False

        # Self-healing all'avvio se la mod si è chiusa inaspettatamente con permadeath attiva
        if self._active:
            if not is_process_running(self.config.process_name):
                logger.info("Rilevata chiusura precedente imprevista con Permadeath attiva. Eseguo ripristino all'avvio...")
                try:
                    self.save_manager.create_backup()
                    success, msg = self.save_manager.switch_to_main()
                    if success:
                        self._active = False
                        self.config.permadeath_active = False
                        self.config.save_config()
                        logger.info("Personaggi principali ripristinati con successo all'avvio.")
                    else:
                        logger.error(f"Errore nel ripristino di emergenza dei personaggi principali all'avvio: {msg}")
                except Exception as e:
                    logger.error(f"Eccezione nel ripristino all'avvio: {e}")

        # GUI
        self.root = tk.Tk()
        self.root.title("DS2 Permadeath")
        self.root.geometry("380x680")
        self.root.minsize(380, 680)
        self.root.configure(bg=COLORS["bg_dark"])
        self.root.resizable(False, False)

        # Icona (usa un carattere Unicode come placeholder)
        try:
            self.root.iconname("DS2 Permadeath")
        except Exception:
            pass

        self.overlay = GameOverOverlay(self.root)
        self._build_ui()
        self._start_process_monitor()

        # Gestisci chiusura finestra
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        logger.info("Applicazione Permadeath avviata")

    def _build_ui(self):
        """Costruisce l'interfaccia grafica."""
        root = self.root

        # ── Header ───────────────────────────────────────────────────────
        header_frame = tk.Frame(root, bg=COLORS["bg_dark"])
        header_frame.pack(fill="x", padx=20, pady=(20, 0))

        title_label = tk.Label(
            header_frame, text="☠  PERMADEATH",
            font=FONT_TITLE, fg=COLORS["red_bright"], bg=COLORS["bg_dark"],
        )
        title_label.pack(anchor="w")

        subtitle = tk.Label(
            header_frame,
            text="Dark Souls II: Scholar of the First Sin",
            font=FONT_SUBTITLE, fg=COLORS["text_secondary"],
            bg=COLORS["bg_dark"],
        )
        subtitle.pack(anchor="w", pady=(2, 0))

        # ── Separatore ───────────────────────────────────────────────────
        sep = tk.Frame(root, bg=COLORS["border"], height=1)
        sep.pack(fill="x", padx=20, pady=(15, 15))

        # ── Status Card ──────────────────────────────────────────────────
        status_card = tk.Frame(root, bg=COLORS["bg_card"], padx=15, pady=12)
        status_card.pack(fill="x", padx=20)

        status_title = tk.Label(
            status_card, text="STATO", font=FONT_SMALL,
            fg=COLORS["text_muted"], bg=COLORS["bg_card"],
        )
        status_title.pack(anchor="w")

        self.status_var = tk.StringVar(value="⏸  In attesa di attivazione...")
        self.status_label = tk.Label(
            status_card, textvariable=self.status_var,
            font=FONT_STATUS, fg=COLORS["text_primary"],
            bg=COLORS["bg_card"], anchor="w", justify="left",
        )
        self.status_label.pack(anchor="w", pady=(5, 0))

        # ── DS2 Process Info ─────────────────────────────────────────────
        ds2_card = tk.Frame(root, bg=COLORS["bg_card"], padx=15, pady=12)
        ds2_card.pack(fill="x", padx=20, pady=(10, 0))

        ds2_title = tk.Label(
            ds2_card, text="DARK SOULS II", font=FONT_SMALL,
            fg=COLORS["text_muted"], bg=COLORS["bg_card"],
        )
        ds2_title.pack(anchor="w")

        self.ds2_status_var = tk.StringVar(value="🔴 Non in esecuzione")
        self.ds2_status_label = tk.Label(
            ds2_card, textvariable=self.ds2_status_var,
            font=FONT_INFO, fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"], anchor="w",
        )
        self.ds2_status_label.pack(anchor="w", pady=(3, 0))

        # ── Save Info ────────────────────────────────────────────────────
        save_card = tk.Frame(root, bg=COLORS["bg_card"], padx=15, pady=12)
        save_card.pack(fill="x", padx=20, pady=(10, 0))

        save_title = tk.Label(
            save_card, text="SALVATAGGIO", font=FONT_SMALL,
            fg=COLORS["text_muted"], bg=COLORS["bg_card"],
        )
        save_title.pack(anchor="w")

        self.save_status_var = tk.StringVar(value="Cercando...")
        self.save_status_label = tk.Label(
            save_card, textvariable=self.save_status_var,
            font=FONT_INFO, fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"], anchor="w", justify="left",
        )
        self.save_status_label.pack(anchor="w", pady=(3, 0))

        # ── Options Card ──────────────────────────────────────────────────
        opts_card = tk.Frame(root, bg=COLORS["bg_card"], padx=15, pady=12)
        opts_card.pack(fill="x", padx=20, pady=(10, 0))

        opts_title = tk.Label(
            opts_card, text="OPZIONI", font=FONT_SMALL,
            fg=COLORS["text_muted"], bg=COLORS["bg_card"],
        )
        opts_title.pack(anchor="w")

        self.borderless_var = tk.BooleanVar(value=self.config.force_borderless)
        
        def on_borderless_toggle():
            self.config.force_borderless = self.borderless_var.get()
            self.config.save_config()
            if self.config.force_borderless and self._ds2_running:
                t = threading.Thread(target=self._force_borderless_loop, daemon=True, name="BorderlessForce")
                t.start()
            
        self.borderless_chk = tk.Checkbutton(
            opts_card,
            text="Forza Borderless Fullscreen (consigliato)",
            variable=self.borderless_var,
            command=on_borderless_toggle,
            font=FONT_INFO,
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            activebackground=COLORS["bg_card"],
            activeforeground=COLORS["text_primary"],
            selectcolor=COLORS["bg_panel"],
            bd=0,
            cursor="hand2"
        )
        self.borderless_chk.pack(anchor="w", pady=(5, 0))

        # Aggiorna info salvataggio
        self._update_save_info()

        # ── Pulsante principale ──────────────────────────────────────────
        btn_frame = tk.Frame(root, bg=COLORS["bg_dark"])
        btn_frame.pack(fill="x", padx=20, pady=(20, 0))

        self.toggle_btn = tk.Button(
            btn_frame,
            text="⚔  ATTIVA PERMADEATH",
            font=FONT_BUTTON,
            fg="white",
            bg=COLORS["red"],
            activebackground=COLORS["red_bright"],
            activeforeground="white",
            relief="flat",
            cursor="hand2",
            padx=20,
            pady=10,
            command=self._toggle_permadeath,
        )
        self.toggle_btn.pack(fill="x")

        # ── Pulsante backup ──────────────────────────────────────────────
        self.backup_btn = tk.Button(
            btn_frame,
            text="📂  Ripristina ultimo backup",
            font=("Segoe UI", 9),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_panel"],
            activebackground=COLORS["bg_card"],
            activeforeground=COLORS["text_primary"],
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=6,
            command=self._restore_last_backup,
        )
        self.backup_btn.pack(fill="x", pady=(8, 0))

        # ── Diagnostics Card ──────────────────────────────────────────────
        self.diag_card = tk.Frame(root, bg=COLORS["bg_card"], padx=15, pady=12)
        self.diag_card.pack(fill="x", padx=20, pady=(10, 0))

        diag_title = tk.Label(
            self.diag_card, text="MONITORAGGIO TEMPO REALE", font=FONT_SMALL,
            fg=COLORS["text_muted"], bg=COLORS["bg_card"],
        )
        diag_title.pack(anchor="w")

        self.brightness_var = tk.StringVar(value="Luminosità area testo: --")
        self.brightness_label = tk.Label(
            self.diag_card, textvariable=self.brightness_var,
            font=FONT_INFO, fg=COLORS["text_secondary"], bg=COLORS["bg_card"], anchor="w"
        )
        self.brightness_label.pack(anchor="w", pady=(3, 0))

        self.match_var = tk.StringVar(value="Punteggio Template Match: --")
        self.match_label = tk.Label(
            self.diag_card, textvariable=self.match_var,
            font=FONT_INFO, fg=COLORS["text_secondary"], bg=COLORS["bg_card"], anchor="w"
        )
        self.match_label.pack(anchor="w", pady=(2, 0))

        # Avvia il loop di diagnostica
        self._update_diagnostics_loop()

        # ── Footer ──────────────────────────────────────────────────────
        footer = tk.Label(
            root,
            text="⚠ Solo modalità offline • Backup automatico attivo",
            font=FONT_SMALL,
            fg=COLORS["text_muted"],
            bg=COLORS["bg_dark"],
        )
        footer.pack(side="bottom", pady=(0, 12))

    def _update_save_info(self):
        """Aggiorna le informazioni del salvataggio nella UI."""
        info = self.save_manager.get_save_info()
        if info["exists"]:
            self.save_status_var.set(
                f"✅ {self.config.save_filename}\n"
                f"    {info['size_mb']} MB • Modificato: {info['last_modified']}"
            )
        else:
            self.save_status_var.set("❌ Nessun salvataggio trovato")

    def _toggle_permadeath(self):
        """Attiva o disattiva la permadeath."""
        if self._active:
            self._deactivate()
        else:
            self._activate()

    def _activate(self):
        """Attiva la permadeath."""
        # Se il gioco è in esecuzione, impedisci l'attivazione per evitare problemi con lo scambio file
        if self._ds2_running:
            messagebox.showwarning(
                "Gioco in esecuzione",
                "Chiudi Dark Souls II prima di attivare la modalità Permadeath.\n\n"
                "I profili di salvataggio non possono essere scambiati in sicurezza mentre il gioco è in esecuzione.",
            )
            return

        # Verifica che il salvataggio esista
        if not self.save_manager.save_exists:
            self.save_manager.find_save_directory()
            if not self.save_manager.save_exists:
                messagebox.showwarning(
                    "Salvataggio non trovato",
                    "Non è stato trovato nessun file di salvataggio DS2 SOTFS.\n\n"
                    "Assicurati di aver avviato il gioco almeno una volta e "
                    "di aver creato un personaggio.",
                )
                return

        # Conferma attivazione
        confirm = messagebox.askyesno(
            "Attivare Permadeath?",
            "⚠️ ATTENZIONE ⚠️\n\n"
            "Stai per attivare la modalità PERMADEATH.\n\n"
            "I tuoi personaggi principali saranno protetti in un profilo sicuro.\n"
            "La mod caricherà/creerà un salvataggio separato per la Permadeath.\n\n"
            "Sei sicuro di voler continuare?",
            icon="warning",
        )

        if not confirm:
            return

        # Passa al profilo permadeath
        success, message = self.save_manager.switch_to_permadeath()
        if not success:
            messagebox.showerror("Errore Profilo", message)
            return

        self._active = True
        self.config.permadeath_active = True
        self.config.save_config()
        self._death_triggered = False

        # Aggiorna UI
        self.status_var.set("☠  PERMADEATH ATTIVA")
        self.status_label.configure(fg=COLORS["red_bright"])
        self.toggle_btn.configure(
            text="🛑  DISATTIVA PERMADEATH",
            bg=COLORS["green_dark"],
            activebackground=COLORS["green"],
        )

        # Riduci a icona la finestra per evitare falsi positivi di cattura schermo
        self.root.iconify()

        # Avvia il detection se DS2 è in esecuzione
        if self._ds2_running:
            self._start_detection()

        logger.info("Permadeath ATTIVATA")

    def _deactivate(self):
        """Disattiva la permadeath."""
        # Se il gioco è in esecuzione, impedisci la disattivazione per evitare problemi con lo scambio file
        if self._ds2_running:
            messagebox.showwarning(
                "Gioco in esecuzione",
                "Chiudi Dark Souls II prima di disattivare la modalità Permadeath.\n\n"
                "I profili di salvataggio non possono essere scambiati in sicurezza mentre il gioco è in esecuzione.",
            )
            return

        self._active = False
        self.config.permadeath_active = False
        self.config.save_config()
        self._stop_detection()

        # Ripristina il profilo principale
        success, message = self.save_manager.switch_to_main()
        if not success:
            messagebox.showwarning("Attenzione", message)

        # Aggiorna UI
        self.status_var.set("⏸  In attesa di attivazione...")
        self.status_label.configure(fg=COLORS["text_primary"])
        self.toggle_btn.configure(
            text="⚔  ATTIVA PERMADEATH",
            bg=COLORS["red"],
            activebackground=COLORS["red_bright"],
        )
        self._update_save_info()

        logger.info("Permadeath DISATTIVATA")

    def _start_detection(self):
        """Avvia il rilevamento morte."""
        if self._monitoring or self._death_triggered:
            return

        # Verifica se il salvataggio è valido (> 1MB). Se è 0 byte (in creazione personaggio), attendiamo
        sf_info = self.save_manager.get_save_info()
        if not sf_info.get("exists") or sf_info.get("size_mb", 0) < 1.0:
            logger.info("Salvataggio non ancora pronto (creazione personaggio in corso). Rilevamento in attesa...")
            self.status_var.set("⏳ In attesa di creazione personaggio...")
            self.status_label.configure(fg=COLORS["gold"])
            return

        try:
            self.death_detector = DeathDetector(
                on_death=self._on_death_detected,
                capture_fps=self.config.capture_fps,
                consecutive_frames=self.config.consecutive_frames_required,
                darkness_threshold=self.config.screen_darkness_threshold,
                red_ratio_min=self.config.red_ratio_min,
                red_ratio_max=self.config.red_ratio_max,
                match_threshold=self.config.match_threshold,
                process_name=self.config.process_name,
            )
            self.death_detector.start()
            self._monitoring = True

            self.status_var.set("👁  Monitoraggio attivo...")
            self.status_label.configure(fg=COLORS["gold"])

            logger.info("Rilevamento morte avviato")
        except Exception as e:
            logger.error(f"Errore avvio rilevamento: {e}")
            self.status_var.set(f"⚠  Errore: {e}")
            self.status_label.configure(fg=COLORS["red_bright"])

    def _stop_detection(self):
        """Ferma il rilevamento morte."""
        if self.death_detector and self.death_detector.is_running:
            self.death_detector.stop()
        self._monitoring = False

    def _on_death_detected(self):
        """Callback invocato quando viene rilevata una morte."""
        if self._death_triggered:
            return

        self._death_triggered = True
        self._stop_detection()

        logger.info("☠️ MORTE RILEVATA — Esecuzione permadeath...")

        # Esegui permadeath (backup + delete)
        success, message = self.save_manager.execute_permadeath()

        if success:
            logger.info("Permadeath eseguita con successo")
        else:
            logger.error(f"Errore permadeath: {message}")

        # Aggiorna UI nel thread principale
        self.root.after(0, self._show_death_result, success, message)

    def _show_death_result(self, success: bool, message: str):
        """Mostra il risultato della permadeath nella UI (thread principale)."""
        # Ripristina la finestra principale ridotta a icona
        self.root.deiconify()
        self.root.focus_force()

        # Suono di morte
        if self.config.play_sound:
            self._play_death_sound()

        # Aggiorna stato
        if success:
            self.status_var.set("💀  GAME OVER — Salvataggio eliminato")
            self.status_label.configure(fg=COLORS["red_bright"])

            # Mostra overlay
            self.overlay.show("G A M E   O V E R")
        else:
            self.status_var.set("⚠  Errore nella cancellazione")
            self.status_label.configure(fg=COLORS["gold"])
            messagebox.showerror("Errore Permadeath", message)

        # Disattiva permadeath
        self._active = False
        self.config.permadeath_active = False
        self.config.save_config()
        self.toggle_btn.configure(
            text="⚔  ATTIVA PERMADEATH",
            bg=COLORS["red"],
            activebackground=COLORS["red_bright"],
        )

        # Aggiorna info salvataggio
        self._update_save_info()

    def _play_death_sound(self):
        """Riproduce un suono di morte usando winsound (Windows integrato)."""
        try:
            import winsound
            # Suono di errore critico di Windows
            winsound.PlaySound("SystemHand", winsound.SND_ALIAS | winsound.SND_ASYNC)
        except Exception:
            pass

    def _restore_last_backup(self):
        """Ripristina l'ultimo backup disponibile."""
        backups = self.save_manager.list_backups()
        if not backups:
            messagebox.showinfo(
                "Nessun backup",
                "Non ci sono backup disponibili da ripristinare.",
            )
            return

        latest = backups[0]  # Già ordinati dal più recente
        confirm = messagebox.askyesno(
            "Ripristinare backup?",
            f"Vuoi ripristinare il backup:\n\n"
            f"📄 {latest['name']}\n"
            f"📅 {latest['date']}\n"
            f"📦 {latest['size_mb']} MB\n\n"
            f"Il salvataggio corrente verrà sovrascritto.",
        )

        if confirm:
            success, msg = self.save_manager.restore_backup(latest["path"])
            if success:
                messagebox.showinfo("Backup ripristinato", msg)
                self._death_triggered = False
            else:
                messagebox.showerror("Errore", msg)
            self._update_save_info()

    def _start_process_monitor(self):
        """Avvia il monitoraggio del processo DS2 in background."""
        def monitor_loop():
            while True:
                try:
                    was_running = self._ds2_running
                    self._ds2_running = is_process_running(
                        self.config.process_name
                    )

                    if self._ds2_running and not was_running:
                        # DS2 appena avviato
                        logger.info("Dark Souls II rilevato!")
                        self.root.after(0, self._on_ds2_started)
                    elif not self._ds2_running and was_running:
                        # DS2 appena chiuso
                        logger.info("Dark Souls II chiuso")
                        self.root.after(0, self._on_ds2_stopped)

                    # Se la permadeath è attiva e il monitoraggio dello schermo non è partito
                    # (perché il salvataggio era 0 byte), controlla se il salvataggio è diventato valido
                    if self._active and self._ds2_running and not self._monitoring and not self._death_triggered:
                        sf_info = self.save_manager.get_save_info()
                        if sf_info.get("exists") and sf_info.get("size_mb", 0) > 1.0:
                            logger.info("Salvataggio valido rilevato (> 1MB). Avvio il rilevamento morte!")
                            self.root.after(0, self._start_detection)

                except Exception as e:
                    logger.debug(f"Errore monitor processo: {e}")

                time.sleep(3)

        thread = threading.Thread(target=monitor_loop, daemon=True, name="ProcessMonitor")
        thread.start()

    def _apply_borderless(self, hwnd):
        """Rende la finestra di gioco borderless e la allarga su tutto lo schermo."""
        import ctypes
        from ctypes import wintypes
        
        user32 = ctypes.windll.user32
        
        GWL_STYLE = -16
        WS_POPUP = 0x80000000
        WS_CAPTION = 0x00C00000
        WS_THICKFRAME = 0x00040000
        WS_MINIMIZEBOX = 0x00020000
        WS_MAXIMIZEBOX = 0x00010000
        WS_SYSMENU = 0x00080000
        
        SWP_FRAMECHANGED = 0x0020
        SWP_SHOWWINDOW = 0x0040
        HWND_TOP = 0
        
        # 1. Trova il monitor su cui si trova la finestra di gioco
        MONITOR_DEFAULTTONEAREST = 2
        h_monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        
        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)
            ]
            
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        
        if user32.GetMonitorInfoW(h_monitor, ctypes.byref(mi)):
            x = mi.rcMonitor.left
            y = mi.rcMonitor.top
            w = mi.rcMonitor.right - mi.rcMonitor.left
            h = mi.rcMonitor.bottom - mi.rcMonitor.top
        else:
            x, y = 0, 0
            w = user32.GetSystemMetrics(0)
            h = user32.GetSystemMetrics(1)
            
        # 2. Modifica lo stile rimuovendo bordi e barra dei titoli
        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        new_style = style & ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU)
        new_style |= WS_POPUP
        
        user32.SetWindowLongW(hwnd, GWL_STYLE, new_style)
        
        # 3. Ridimensiona a schermo intero sul monitor corretto
        user32.SetWindowPos(hwnd, HWND_TOP, x, y, w, h, SWP_FRAMECHANGED | SWP_SHOWWINDOW)
        logger.info(f"Finestra 'DARK SOULS II' forzata con successo in Borderless ({w}x{h}) su monitor coordinata ({x}, {y})")

    def _force_borderless_loop(self):
        """Tenta di applicare il borderless dopo che il gioco si è avviato ed è stabile."""
        if not self.config.force_borderless:
            return
            
        import ctypes
        user32 = ctypes.windll.user32
        
        # 1. Aspetta che la finestra del gioco esista e sia visibile
        hwnd = None
        for _ in range(30):
            if not self._ds2_running:
                return
            hwnd = user32.FindWindowW(None, "DARK SOULS II")
            if hwnd and not user32.IsIconic(hwnd):
                break
            time.sleep(1.0)
            
        if not hwnd:
            return
            
        # 2. IMPORTANTE: Attendi altri 8 secondi per dare tempo a DirectX di inizializzarsi
        # prima di modificare lo stile della finestra, evitando la schermata nera.
        logger.info("Finestra di gioco rilevata. Attendo 8 secondi prima di forzare il Borderless Fullscreen...")
        time.sleep(8.0)
        
        if self._ds2_running:
            try:
                self._apply_borderless(hwnd)
            except Exception as e:
                logger.error(f"Errore nell'applicazione del borderless: {e}")

    def _on_ds2_started(self):
        """Chiamato quando DS2 viene avviato."""
        self.ds2_status_var.set("🟢 In esecuzione")
        self.ds2_status_label.configure(fg=COLORS["green"])

        # Aggiorna info salvataggio
        self.save_manager.find_save_directory()
        self._update_save_info()

        # Forza borderless in background
        if self.config.force_borderless:
            t = threading.Thread(target=self._force_borderless_loop, daemon=True, name="BorderlessForce")
            t.start()

        # Avvia detection se permadeath è attiva
        if self._active and not self._death_triggered:
            # Piccolo ritardo per dare tempo al gioco di caricarsi
            self.root.after(5000, self._start_detection)

    def _on_ds2_stopped(self):
        """Chiamato quando DS2 viene chiuso."""
        self.ds2_status_var.set("🔴 Non in esecuzione")
        self.ds2_status_label.configure(fg=COLORS["text_secondary"])

        # Ferma detection
        self._stop_detection()

        if self._active:
            self.status_var.set("☠  PERMADEATH ATTIVA — In attesa di DS2...")
            self.status_label.configure(fg=COLORS["red_bright"])

    def _on_close(self):
        """Gestisce la chiusura dell'applicazione."""
        # Se il gioco è in esecuzione, impediamo la chiusura per evitare corruzioni
        if self._ds2_running:
            messagebox.showwarning(
                "Gioco in esecuzione",
                "Chiudi Dark Souls II prima di chiudere la mod.\n\n"
                "I file di salvataggio non possono essere salvati o ripristinati in sicurezza mentre il gioco è in esecuzione.",
            )
            return

        # Backup automatico del salvataggio corrente
        backup_created = False
        if self.save_manager.save_exists:
            logger.info("Chiusura mod rilevata. Creazione backup automatico in corso...")
            backup_path = self.save_manager.create_backup()
            if backup_path:
                backup_created = True
                logger.info(f"Backup automatico pre-chiusura creato: {backup_path}")
            else:
                logger.warning("Impossibile creare il backup automatico pre-chiusura.")

        # Se la permadeath è attiva, ripristiniamo i salvataggi originali
        if self._active:
            logger.info("La modalità Permadeath è attiva. Eseguo deattivazione e ripristino profilo principale...")
            self._deactivate()
            
            msg = "Modalità Permadeath disattivata.\nI tuoi personaggi principali sono stati ripristinati con successo."
            if backup_created:
                msg += "\n\nÈ stato creato un backup automatico del tuo salvataggio corrente."
            messagebox.showinfo("Mod Chiusa", msg)
        else:
            if backup_created:
                logger.info("Backup automatico dei personaggi principali eseguito prima della chiusura.")

        self._stop_detection()
        self.root.destroy()

    def _update_diagnostics_loop(self):
        """Aggiorna le informazioni di diagnostica in tempo reale nella GUI."""
        if hasattr(self, "death_detector") and self.death_detector and self.death_detector.is_running:
            b = self.death_detector.last_brightness
            m = self.death_detector.last_match_score
            
            # Formatta i valori
            self.brightness_var.set(f"Luminosità area testo: {b:.1f} (Soglia: <= {self.config.screen_darkness_threshold})")
            self.match_var.set(f"Punteggio Template Match: {m:.4f} (Soglia: >= {self.config.match_threshold})")
            
            # Cambia i colori dei testi in base allo stato
            if b <= self.config.screen_darkness_threshold:
                self.brightness_label.configure(fg=COLORS["text_primary"])
            else:
                self.brightness_label.configure(fg=COLORS["text_secondary"])
                
            if m >= self.config.match_threshold:
                self.match_label.configure(fg=COLORS["red_bright"])
            elif m > 0.30:
                self.match_label.configure(fg=COLORS["gold"])
            else:
                self.match_label.configure(fg=COLORS["text_primary"])
        else:
            self.brightness_var.set("Luminosità area testo: --")
            self.match_var.set("Punteggio Template Match: --")
            self.brightness_label.configure(fg=COLORS["text_secondary"])
            self.match_label.configure(fg=COLORS["text_secondary"])
            
        # Riesegui tra 500ms
        self.root.after(500, self._update_diagnostics_loop)

    def run(self):
        """Avvia l'applicazione."""
        logger.info("=== DS2 Permadeath Mod avviata ===")
        self.root.mainloop()


# ── Entry Point ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = PermadeathApp()
    app.run()
