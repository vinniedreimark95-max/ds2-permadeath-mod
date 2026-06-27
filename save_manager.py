"""
DS2 Permadeath Mod — Gestione Salvataggi
==========================================
Trova, backup e cancella i file di salvataggio di Dark Souls 2.
"""

import os
import shutil
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Tuple

from config import Config

logger = logging.getLogger(__name__)


class SaveManager:
    """Gestisce i file di salvataggio di Dark Souls 2 SOTFS."""

    def __init__(self, config: Config):
        self.config = config
        self._save_dir: Optional[Path] = None
        self._save_file: Optional[Path] = None

    def find_save_directory(self) -> Optional[Path]:
        """
        Trova la directory dei salvataggi di DS2.
        
        Struttura: %APPDATA%/DarkSoulsII/<steam_id>/DS2SOFS0000.sl2
        
        Returns:
            Path alla directory dei salvataggi, o None se non trovata.
        """
        base_dir = self.config.save_base_dir

        if not base_dir.exists():
            logger.warning(f"Directory DarkSoulsII non trovata: {base_dir}")
            return None

        # 1. Cerca prima dove esiste effettivamente il file di salvataggio
        for entry in base_dir.iterdir():
            if entry.is_dir():
                save_file = entry / self.config.save_filename
                if save_file.exists():
                    self._save_dir = entry
                    self._save_file = save_file
                    logger.info(f"Salvataggio trovato: {save_file}")
                    return entry

        # 2. Se il file non esiste (es. è stato cancellato), usa la cartella dello Steam ID (numeri)
        for entry in base_dir.iterdir():
            if entry.is_dir() and entry.name.isdigit():
                self._save_dir = entry
                self._save_file = entry / self.config.save_filename
                logger.info(f"Directory salvataggio individuata dallo Steam ID: {entry}")
                return entry

        # 3. Fallback: prima sottocartella qualsiasi
        for entry in base_dir.iterdir():
            if entry.is_dir() and entry.name not in ["backups", "profiles", "logs"]:
                self._save_dir = entry
                self._save_file = entry / self.config.save_filename
                logger.info(f"Directory salvataggio individuata (fallback): {entry}")
                return entry

        logger.warning("Nessuna directory di salvataggio DS2 trovata")
        return None

    @property
    def save_file(self) -> Optional[Path]:
        """Path completo al file di salvataggio corrente."""
        if self._save_file is None:
            self.find_save_directory()
        return self._save_file

    @property
    def save_exists(self) -> bool:
        """Controlla se il file di salvataggio esiste."""
        sf = self.save_file
        return sf is not None and sf.exists()

    def get_save_info(self) -> dict:
        """Ottieni informazioni sul file di salvataggio corrente."""
        sf = self.save_file
        if sf is None or not sf.exists():
            return {"exists": False}
        
        stat = sf.stat()
        return {
            "exists": True,
            "path": str(sf),
            "size_mb": round(stat.st_size / (1024 * 1024), 2),
            "last_modified": datetime.fromtimestamp(stat.st_mtime).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
        }

    def create_backup(self) -> Optional[Path]:
        """
        Crea un backup del file di salvataggio corrente.
        
        Returns:
            Path al file di backup creato, o None se il backup fallisce.
        """
        sf = self.save_file
        if sf is None or not sf.exists():
            logger.error("Impossibile creare backup: file di salvataggio non trovato")
            return None

        # Crea la directory dei backup
        backup_dir = Path(self.config.backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)

        # Nome backup con timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{sf.stem}_backup_{timestamp}{sf.suffix}"
        backup_path = backup_dir / backup_name

        try:
            shutil.copy2(str(sf), str(backup_path))
            logger.info(f"Backup creato: {backup_path}")
            return backup_path
        except Exception as e:
            logger.error(f"Errore durante il backup: {e}")
            return None

    def delete_save(self) -> bool:
        """
        Azzera il file di salvataggio corrente.
        
        Invece di rimuovere il file (che Steam Cloud ripristinerebbe),
        lo sovrascriviamo con 0 byte per far sì che Steam Cloud non scarichi
        di nuovo il vecchio salvataggio dal cloud.
        
        Returns:
            True se l'azzeramento è avvenuto con successo.
        """
        sf = self.save_file
        if sf is None or not sf.exists():
            logger.warning("File di salvataggio non trovato per la cancellazione")
            return False

        try:
            with open(str(sf), "wb") as f:
                f.truncate(0)
            logger.info(f"Salvataggio azzerato (0 byte): {sf}")
            self._save_file = None
            return True
        except PermissionError:
            logger.error(
                "Impossibile azzerare il salvataggio: file in uso. "
                "Il gioco potrebbe aver bloccato il file."
            )
            return False
        except Exception as e:
            logger.error(f"Errore durante l'azzeramento: {e}")
            return False

    def kill_game_process(self) -> bool:
        """Forza la chiusura del gioco."""
        import subprocess
        try:
            logger.info(f"Terminazione forzata di {self.config.process_name}...")
            # Usa taskkill /F /IM
            result = subprocess.run(
                ["taskkill", "/F", "/IM", self.config.process_name],
                capture_output=True,
                text=True,
                creationflags=0x08000000  # CREATE_NO_WINDOW per non mostrare il prompt cmd
            )
            logger.info(f"Taskkill output: {result.stdout.strip() if result.stdout else ''}")
            return result.returncode == 0
        except Exception as e:
            logger.error(f"Errore durante taskkill: {e}")
            return False

    def execute_permadeath(self) -> Tuple[bool, str]:
        """
        Esegue la sequenza completa di permadeath:
        1. Forza la chiusura del gioco (taskkill)
        2. Attende che il file sia sbloccato
        3. Crea backup del salvataggio permadeath morto (opzionale)
        4. Cancella salvataggio permadeath attivo e il profilo salvato
        5. Ripristina automaticamente il profilo principale
        
        Returns:
            Tupla (successo: bool, messaggio: str)
        """
        # Step 1: Forza la chiusura del gioco
        self.kill_game_process()
        
        # Attendi un secondo per essere sicuri che il file sia rilasciato
        import time
        time.sleep(1.0)

        # Step 2: Backup (del salvataggio morto, per sicurezza)
        if self.config.auto_backup:
            backup_path = self.create_backup()
            backup_msg = f"Backup salvato in: {backup_path.name if backup_path else 'errore'}"
        else:
            backup_msg = "Backup disabilitato"

        # Step 3: Cancella il salvataggio attivo (con tentativi)
        success = False
        for i in range(5):
            if self.delete_save():
                success = True
                break
            logger.warning(f"Tentativo di cancellazione {i+1} fallito, riprovo tra 0.5s...")
            time.sleep(0.5)

        # Step 4: Cancella il profilo permadeath salvato in locale (così non può essere ripreso)
        perm_profile = self.profiles_dir / "permadeath_character.sl2"
        if perm_profile.exists():
            try:
                os.remove(str(perm_profile))
                logger.info("Profilo permadeath locale eliminato definitivamente.")
            except Exception as e:
                logger.error(f"Errore eliminazione profilo permadeath locale: {e}")

        # Step 5: Ripristina immediatamente il profilo principale
        restored_main = False
        main_profile = self.profiles_dir / "main_characters.sl2"
        if main_profile.exists():
            try:
                sf = self.save_file
                if not sf:
                    self.find_save_directory()
                    sf = self._save_file
                if sf:
                    shutil.copy2(str(main_profile), str(sf))
                    logger.info("Profilo principale ripristinato automaticamente dopo la morte.")
                    restored_main = True
            except Exception as e:
                logger.error(f"Errore nel ripristino automatico del profilo principale: {e}")

        if success:
            msg = "☠️ PERMADEATH ESEGUITA!\n"
            if restored_main:
                msg += "I tuoi personaggi principali sono stati ripristinati automaticamente.\n"
            else:
                msg += "Nessun personaggio principale precedente da ripristinare.\n"
            msg += f"({backup_msg})"
            logger.info(msg)
            return True, msg
        else:
            msg = (
                "⚠️ Impossibile cancellare il salvataggio della permadeath.\n"
                "Il file è rimasto bloccato o non trovato.\n"
                f"{backup_msg}"
            )
            logger.error(msg)
            return False, msg

    def list_backups(self) -> List[dict]:
        """Elenca tutti i backup disponibili."""
        backup_dir = Path(self.config.backup_dir)
        if not backup_dir.exists():
            return []

        backups = []
        for f in sorted(backup_dir.glob("*.sl2"), reverse=True):
            stat = f.stat()
            backups.append({
                "name": f.name,
                "path": str(f),
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "date": datetime.fromtimestamp(stat.st_mtime).strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
            })
        return backups

    def restore_backup(self, backup_path: str) -> Tuple[bool, str]:
        """
        Ripristina un backup specifico.
        
        Args:
            backup_path: Path completo al file di backup da ripristinare.
            
        Returns:
            Tupla (successo: bool, messaggio: str)
        """
        backup = Path(backup_path)
        if not backup.exists():
            return False, f"Backup non trovato: {backup_path}"

        # Trova la directory di destinazione
        save_dir = self._save_dir
        if save_dir is None:
            save_dir_found = self.find_save_directory()
            if save_dir_found is None:
                # Se non c'è nemmeno la directory, cercala di nuovo
                base_dir = self.config.save_base_dir
                if base_dir.exists():
                    for entry in base_dir.iterdir():
                        if entry.is_dir():
                            save_dir = entry
                            break
                if save_dir is None:
                    return False, "Directory dei salvataggi non trovata"

        dest = save_dir / self.config.save_filename

        try:
            shutil.copy2(str(backup), str(dest))
            self._save_file = dest
            return True, f"Backup ripristinato: {backup.name}"
        except Exception as e:
            return False, f"Errore nel ripristino: {e}"

    @property
    def profiles_dir(self) -> Path:
        """Directory dove salvare i profili."""
        p_dir = Path(self.config.backup_dir).parent / "profiles"
        p_dir.mkdir(parents=True, exist_ok=True)
        return p_dir

    def switch_to_permadeath(self) -> Tuple[bool, str]:
        """
        Salva il profilo principale e carica il profilo permadeath.
        """
        sf = self.save_file
        
        # 1. Se il salvataggio corrente esiste, consideralo come profilo principale e salvalo
        if sf and sf.exists():
            try:
                shutil.copy2(str(sf), str(self.profiles_dir / "main_characters.sl2"))
                logger.info("Profilo principale salvato con successo.")
            except Exception as e:
                logger.error(f"Errore nel salvataggio del profilo principale: {e}")
                return False, f"Impossibile salvare i tuoi personaggi principali: {e}"
        
        # 2. Carica il profilo permadeath se esiste, altrimenti cancella il salvataggio corrente
        # in modo che il gioco ne crei uno nuovo e pulito per la permadeath.
        perm_profile = self.profiles_dir / "permadeath_character.sl2"
        if perm_profile.exists():
            try:
                if sf:
                    shutil.copy2(str(perm_profile), str(sf))
                    logger.info("Profilo permadeath esistente caricato.")
            except Exception as e:
                logger.error(f"Errore nel caricamento del profilo permadeath: {e}")
                return False, f"Impossibile caricare il profilo permadeath: {e}"
        else:
            # Azzera il salvataggio corrente per iniziare da zero (e prevenire il ripristino di Steam Cloud)
            if sf and sf.exists():
                try:
                    with open(str(sf), "wb") as f:
                        f.truncate(0)
                    logger.info("Salvataggio corrente azzerato (0 byte) per iniziare una nuova permadeath.")
                except Exception as e:
                    logger.error(f"Errore nell'azzeramento per nuova permadeath: {e}")
                    return False, f"Impossibile avviare una nuova permadeath: {e}"
                    
        return True, "Profilo permadeath attivo."

    def switch_to_main(self) -> Tuple[bool, str]:
        """
        Salva il profilo permadeath corrente e ripristina il profilo principale.
        """
        sf = self.save_file
        main_profile = self.profiles_dir / "main_characters.sl2"
        
        # 1. Se stiamo giocando in permadeath, salva lo stato corrente come profilo permadeath
        if sf and sf.exists():
            try:
                shutil.copy2(str(sf), str(self.profiles_dir / "permadeath_character.sl2"))
                logger.info("Profilo permadeath salvato per utilizzi futuri.")
            except Exception as e:
                logger.error(f"Errore nel salvataggio del profilo permadeath: {e}")
        
        # 2. Ripristina il profilo principale
        if main_profile.exists():
            try:
                if sf:
                    shutil.copy2(str(main_profile), str(sf))
                    logger.info("Profilo principale ripristinato con successo.")
                    return True, "Profilo principale ripristinato."
            except Exception as e:
                logger.error(f"Errore nel ripristino del profilo principale: {e}")
                return False, f"Impossibile ripristinare i tuoi personaggi principali: {e}"
                
        return True, "Profilo principale ripristinato (nessun salvataggio precedente da sovrascrivere)."
