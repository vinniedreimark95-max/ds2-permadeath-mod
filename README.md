# ☠️ Dark Souls II: Scholar of the First Sin — Permadeath Mod

This is a local, screen-detection based permadeath mod for *Dark Souls II: Scholar of the First Sin*. When the player character dies, the mod intercepts the death screen, terminates the game process (to bypass file locks and prevent cloud saves/backups), wipes the active save file, and manages game profiles.

The mod operates entirely externally using screen capture and computer vision (OpenCV). There are no memory hooks or DLL injections, making it **100% safe from softbans** (provided you play offline).

---

## ✨ Key Features

1. **Automated Profile Swapping**:
   - **Main Profile**: Your original characters are securely backed up in `profiles/main_characters.sl2`.
   - **Permadeath Profile**: The mod automatically creates and manages a separate clean save file for the permadeath run.
2. **Self-Healing on Launch**:
   - If the mod is closed unexpectedly (e.g., PC crash or task termination) while permadeath is active, it automatically detects the state at the next launch and restores your main characters.
3. **Robust Template Matching (OpenCV)**:
   - Uses localized red color mask template matching to detect the exact "YOU DIED" / "SEI MORTO" screen.
   - Immune to false positives during loadings, menus, or intro EULA agreements.
   - Automatically handles scaling to support any display resolution (1080p, 1440p, 4K, etc.).
4. **Auto-Backup & Graceful Restore**:
   - Closing the mod GUI (via the "X" button) automatically backs up the current permadeath progress and restores your original characters back to the game saves folder.
5. **Real-time Diagnostic Panel**:
   - Built-in GUI panel showing detected average screen brightness and red mask matching confidence score.

---

## 🚀 Installation & Running

### Prerequisites
* **Windows 10/11**
* **Python 3.10 or higher** (Ensure you check **"Add Python to PATH"** during installation).

### How to Start
1. Download and extract the release folder.
2. Double-click the **`setup.bat`** file.
   - On first run, it will automatically set up a local virtual environment (`venv`), install all required dependencies, and launch the GUI.
3. In the GUI window, click **⚔ ACTIVATE PERMADEATH**.
   - *Note:* Confirm the prompt. The mod will swap out your main saves and prepare the new permadeath run.
4. Launch **Dark Souls II: Scholar of the First Sin** in **Windowed** or **Borderless Windowed** mode.
5. Play! If you die, the game will automatically close and the save will be deleted.
6. To restore your original main characters, simply **close the mod window** (click the "X" button) while the game is not running.

---

## ⚙️ Recommended Game Settings

* **Screen Mode**: The game must run in **Windowed** or **Borderless Windowed** mode. Exclusive Fullscreen blocks screen capturing on Windows, preventing the mod from detecting deaths.
* **Game Language**: Supports English ("YOU DIED") and Italian ("SEI MORTO").
* **Resolution**: Any resolution (16:9, 21:9, etc.).

---

## 🛠️ Developer & Compilation Guide (Moderator Verification)

This guide provides instructions on how to run, inspect, and compile the mod from source code.

### 1. Project Directory Structure
* `main.py`: Tkinter-based user interface, process monitor, and main application loop.
* `save_manager.py`: Handles process termination (`taskkill`) and file system operations (swapping save files).
* `death_detector.py`: Uses `mss` for high-performance screen capture and `opencv-python-headless` for image processing.
* `config.py`: Configuration model that handles JSON persistence.
* `test_capture.py`: Interactive script for debugging screen capture calibration.
* `sei_morto_template_mask.png`: Red color template image used for detection.

### 2. Manual Installation & Execution
To set up the environment and run the application manually from source:
```bash
# 1. Create a virtual environment
python -m venv venv

# 2. Activate the virtual environment
# In PowerShell:
.\venv\Scripts\Activate.ps1
# In CMD:
.\venv\Scripts\activate.bat

# 3. Install requirements
pip install -r requirements.txt

# 4. Run the mod
python main.py
```

### 3. Compiling to a Standalone Executable (.exe)
You can compile the Python scripts into a single standalone `.exe` executable using `PyInstaller`:

1. Install PyInstaller in your environment:
   ```bash
   pip install pyinstaller
   ```
2. Build the application using the following command:
   ```bash
   pyinstaller --noconfirm --onedir --windowed --name "DS2Permadeath" --add-data "sei_morto_template_mask.png;." main.py
   ```
3. The compiled executable and its dependencies will be generated in the `dist/DS2Permadeath` directory. Copy the `profiles`, `backups`, and `logs` folders (and their `.gitkeep` files) into the `dist/DS2Permadeath` directory for correct profile structure initialization.

---

## ⚠️ Warnings & Disclaimers

* **Play Offline**: Always set Steam and Dark Souls II to **Offline Mode**. Modifying, swapping, or deleting save files while online will lead to a **permanent account softban** from Bandai Namco servers.
* **Antivirus Flags**: The application terminates processes (`taskkill`) and deletes files (`DS2SOFS0000.sl2`) to enforce permadeath. This behavior may trigger false positives in some antivirus software. The code is fully transparent, open-source, and does not contain malicious code.