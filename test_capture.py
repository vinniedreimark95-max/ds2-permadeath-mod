r"""
DS2 Permadeath Mod — Tool di Test Cattura
=========================================
Esegui questo script per verificare se la cattura dello schermo funziona correttamente
e per calcolare i valori di luminosità e colore del tuo gioco.

Utilizzo:
    .\venv\Scripts\python.exe test_capture.py
"""

import sys
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass
import time
import logging
from pathlib import Path

# Aggiungi directory corrente
sys.path.insert(0, str(Path(__file__).parent))

from config import Config
from death_detector import DeathDetector

# Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s]: %(message)s")
logger = logging.getLogger("TestCapture")

def main():
    config = Config.load()
    print("==================================================")
    print("        TEST CATTURA SCHERMO - DS2 PERMADEATH     ")
    print("==================================================")
    print(f"Versione configurata: {config.ds2_version.upper()}")
    print(f"Soglia oscurità (max): {config.screen_darkness_threshold}")
    print(f"Soglia rosso (min - max): {config.red_ratio_min} - {config.red_ratio_max}")
    print("--------------------------------------------------")
    print("Avvio del detector in modalità debug...")
    
    # Inizializza detector
    try:
        detector = DeathDetector(
            capture_fps=2,
            consecutive_frames=1,
            darkness_threshold=config.screen_darkness_threshold,
            red_ratio_min=config.red_ratio_min,
            red_ratio_max=config.red_ratio_max,
            debug=True
        )
        detector._init_cv2()
        detector._init_capture()
    except Exception as e:
        logger.error(f"Errore inizializzazione: {e}")
        print("\n[ERRORE] Impossibile avviare il motore di cattura.")
        print("Assicurati che non ci siano altri programmi che bloccano lo schermo.")
        return

    print(f"Motore di cattura attivo: {detector._capture_engine}")
    print("Eseguo 10 catture di prova. Avvia il gioco o metti un'immagine di DS2 a schermo.")
    print("I file 'debug_full.png' e 'debug_crop.png' verranno salvati nella cartella per verifica.")
    print("--------------------------------------------------")
    
    time.sleep(2)
    
    # Carica il template
    detector._load_template()
    
    cv2 = detector._cv2
    
    for i in range(1, 11):
        print(f"\nCattura {i}/10...")
        frame = detector._capture_frame()
        
        if frame is None:
            print("❌ Frame vuoto! Se il gioco è in Fullscreen esclusivo, la cattura fallisce.")
            print("   👉 SOLUZIONE: Nelle impostazioni video del gioco, imposta 'Finestra' o 'Borderless'.")
            continue
            
        h, w = frame.shape[:2]
        
        # Esegui l'analisi reale usando l'engine della mod
        is_death = detector.analyze_frame(frame)
        
        # Estrai le stesse statistiche per la stampa a video
        target_w = 686
        target_h = int(h * (target_w / w))
        resized = cv2.resize(frame, (target_w, target_h))
        y1, y2 = int(target_h * 0.40), int(target_h * 0.85)
        x1, x2 = int(target_w * 0.15), int(target_w * 0.85)
        center = resized[y1:y2, x1:x2]
        
        hsv = cv2.cvtColor(center, cv2.COLOR_BGR2HSV)
        RED_LOWER_1 = np.array([0, 70, 30], dtype=np.uint8)
        RED_UPPER_1 = np.array([10, 255, 255], dtype=np.uint8)
        RED_LOWER_2 = np.array([170, 70, 30], dtype=np.uint8)
        RED_UPPER_2 = np.array([180, 255, 255], dtype=np.uint8)
        red_mask_game = cv2.inRange(hsv, RED_LOWER_1, RED_UPPER_1) | cv2.inRange(hsv, RED_LOWER_2, RED_UPPER_2)
        
        res = cv2.matchTemplate(red_mask_game, detector._template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, _ = cv2.minMaxLoc(res)
        
        is_dark = detector.last_brightness <= config.screen_darkness_threshold
        
        print(f"Risoluzione originale gioco: {w}x{h}")
        print(f"Luminosità area testo: {detector.last_brightness:.2f} (Soglia: <= {config.screen_darkness_threshold}) -> {'OK (Scura)' if is_dark else 'Troppo chiara'}")
        print(f"Percentuale rosso: {detector.last_red_ratio * 100:.4f}%")
        print(f"Punteggio Template Match: {max_val:.4f} (Soglia minima per morte: >= {config.match_threshold})")
        print(f"Rilevamento morte: {'💀 MORTE RILEVATA!' if is_death else '❌ Nessuna morte'}")
        
        # Salva immagini di debug alla prima cattura o in caso di morte
        if i == 1 or is_death:
            cv2.imwrite("debug_full.png", frame)
            # Evidenzia la zona del crop sul frame per debug visivo (sul frame ridimensionato per precisione)
            cv2.rectangle(resized, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.imwrite("debug_full_marked.png", resized)
            cv2.imwrite("debug_crop.png", center)
            cv2.imwrite("debug_red_mask.png", red_mask_game)
            print("📸 Immagini di debug salvate ('debug_full_marked.png', 'debug_crop.png', 'debug_red_mask.png')")
            
        time.sleep(1.5)
        
    print("\n==================================================")
    print("Test completato!")
    print("Controlla le immagini salvate nella cartella:")
    print(f"- debug_full_marked.png: Mostra cosa vede il tool e il rettangolo verde analizzato")
    print(f"- debug_crop.png: Mostra la zona ritagliata reale")
    print(f"- debug_red_mask.png: Maschera dei pixel rossi usata per il match")
    print("==================================================")

if __name__ == "__main__":
    import numpy as np
    main()
