# Setup guide: installing the demo on another computer

Total time: about 10 minutes with internet (most of it is the model download),
or about 5 minutes with the offline USB method below.

## What the computer needs
| Item | Requirement |
|---|---|
| OS | Windows 10/11 (macOS/Linux: see the end of this guide) |
| RAM | 8 GB minimum, 16 GB+ recommended |
| Disk | About 5 GB free |
| Python | 3.11 or newer |
| Ollama | Free local LLM runtime |

---

## Option A: with internet (simplest)

### 1. Copy the project
Copy `AML-Agent-Demo.zip` to the new computer (USB, OneDrive, email…) and **unzip** it, for example to
`C:\AML-Agent-Demo`.

### 2. Install Python (skip if already installed)
- Download from https://www.python.org/downloads/
- In the installer, **tick "Add python.exe to PATH"**, then click *Install Now*
- Check: open PowerShell and run `python --version`

### 3. Install Ollama
- Download from https://ollama.com/download and run the installer, **or** in PowerShell:
  `winget install Ollama.Ollama`
- After installing, a llama icon appears in the system tray, which means it's running

### 4. Run setup
Double-click **`setup.bat`** in the project folder. It:
1. checks Python
2. installs the Python packages (Streamlit, requests)
3. checks Ollama
4. downloads the AI model `qwen2.5:3b` (~1.9 GB), retrying if the connection drops

Wait for **"Setup complete"**.

### 5. Start the demo
Double-click **`start_demo.bat`**. The browser opens at **http://localhost:8501**.
In the sidebar, the engine status should be green: **"Ready: qwen2.5:3b"**.

---

## Option B: offline / slow internet (copy everything by USB)

The internet here was unreliable, so you may prefer to copy everything from this computer.

| What | Where to find it on the source computer | Size |
|---|---|---|
| Project | this folder, zipped | small |
| Ollama installer | `OllamaSetup.exe` from https://ollama.com/download | ~1.9 GB |
| AI model files | `C:\Users\<user>\.ollama\models` (the whole folder) | ~1.9 GB |

On the new computer:
1. Install Python (step 2 above). This still needs a download, about 25 MB.
2. Run `OllamaSetup.exe`.
3. Quit Ollama (right-click the tray icon → Quit), copy the `models` folder to
   `C:\Users\<your user>\.ollama\models`, then start Ollama again from the Start menu.
4. Unzip the project and double-click `setup.bat`. It installs the Python packages and sees that the model is already there.
5. Double-click `start_demo.bat`.

---

## Check that everything works (do this before the meeting)
1. The sidebar shows **"Ready: qwen2.5:3b"** in green
2. The **Alert queue** tab shows 10 alerts with routes already filled in (saved results are included in the zip)
3. **Investigate → ALT-1001 → Run agent on this alert** finishes in about 5–20 seconds with "Auto-closed"
4. The **Dashboard** and **How it works** tabs load

Run one alert once before the meeting: the first LLM call after starting Ollama is slower while the model loads into memory.

## Troubleshooting
| Problem | Fix |
|---|---|
| `python` is not recognized | Reinstall Python with "Add to PATH" ticked, then open a new window |
| Red "Ollama is not running" | Start **Ollama** from the Start menu and wait 10 seconds, then refresh the browser |
| "Model not pulled" | In PowerShell: `ollama pull qwen2.5:3b` |
| Agent is very slow (>60 s per alert) | Normal on weak laptops. Use the saved results, or switch the sidebar to "Rules only" and say so |
| Port 8501 already in use | Close the other start_demo window, or run `python -m streamlit run app.py --server.port 8502` |
| Want a clean demo state | Sidebar → **Reset to saved results** (or **Run agent on all alerts**, ~1.5 min) |

## macOS / Linux
```bash
cd AML-Agent-Demo
python3 -m pip install -r requirements.txt
# install Ollama from https://ollama.com/download
ollama pull qwen2.5:3b
python3 -m streamlit run app.py
```
