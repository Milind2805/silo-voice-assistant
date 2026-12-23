# Silo
A voice assistant for Windows. Speech is transcribed on the laptop and a local
model (through Ollama) handles requests that need AI. Gemini is optional.

## Run
Install Ollama, then:

    ollama pull qwen3.5:4b
    py -3.12 -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements.txt
    .\.venv\Scripts\python silo.py

Say "Silo, open calculator". Add --text to type instead.

An animated orb shows in the bottom-right corner while Silo is listening,
thinking or speaking. Add --no-orb to turn it off.

## Start with Windows
Run this once in the project folder. Silo then starts at sign-in with no
window and waits to hear its name.

    $lnk = "$([Environment]::GetFolderPath('Startup'))\Silo.lnk"
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $s.TargetPath = "$PWD\.venv\Scripts\pythonw.exe"
    $s.Arguments = "silo.py --background"
    $s.WorkingDirectory = "$PWD"
    $s.Save()
    Start-Process $lnk

"Silo, goodbye" leaves it listening, "Silo, shut down" stops it, and it ignores
you while the screen is locked. Errors go to `silo_log.txt` in your user folder.
To stop it starting with Windows:

    Remove-Item "$([Environment]::GetFolderPath('Startup'))\Silo.lnk"

## Away mode
Add `--away` to the shortcut to let Silo work while the screen is locked:

    $s = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Startup'))\Silo.lnk")
    $s.Arguments = "silo.py --background --away"
    $s.Save()

On the charger it stops Windows from sleeping by itself; the screen still turns
off. While locked, Silo only answers questions and takes notes. Anything else
goes on a list. When you unlock it says "Welcome back", reads out your notes and
what is waiting, and opens the list (`silo_away.txt`). "Silo, catch me up" opens
the list again. It can't work after you choose Sleep or close the lid.

## Gemini
To use Gemini for this run:

    $env:GEMINI_API_KEY="your-key"
    .\.venv\Scripts\python silo.py --gemini

## Offline model results
`python test_model.py` sends 15 sample commands to the model without running
them. With qwen3.5:4b on an Intel i7-1250U with 16 GB RAM and no GPU:

| Run | Passed | Median time | What it got wrong |
|-----|--------|-------------|-------------------|
| 1 | 14 of 15 | 16.8 s | said 12 times 15 is 720 |
| 2 | 14 of 15 | 15.3 s | read the notes when asked to remember something |

Answers vary between runs, and 15 commands is only a smoke test. Because of
these misses, two-number sums and "remember that ..." are now handled without
the model.

The first run downloads the speech model, so it needs internet once.
Web searches and websites still need internet.
