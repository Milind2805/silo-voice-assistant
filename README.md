# Jarvis
A voice assistant for Windows. Speech is transcribed on the laptop and a local
model (through Ollama) handles requests that need AI. Gemini is optional.

## Run
Install Ollama, then:

    ollama pull qwen3.5:4b
    py -3.12 -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements.txt
    .\.venv\Scripts\python jarvis.py

Say "Jarvis, open calculator". Add --text to type instead.

An animated orb shows in the bottom-right corner while Jarvis is listening,
thinking or speaking. Add --no-orb to turn it off.

To use Gemini for this run:

    $env:GEMINI_API_KEY="your-key"
    .\.venv\Scripts\python jarvis.py --gemini

The first run downloads the speech model, so it needs internet once.
Web searches and websites still need internet.
