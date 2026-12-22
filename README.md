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

## Offline model results
`python test_model.py` sends 15 sample commands to the model without running
them. With qwen3.5:4b on an Intel i7-1250U with 16 GB RAM and no GPU:

- Expected tool picked, or no tool when none was needed: 15 of 15
- Factual answers right: 2 of 3 (it said 12 times 15 is 720)
- Median time per command: 16.8 s

It is a small set, so treat it as a smoke test. Because of the wrong answer,
simple two-number sums are now done without the model.

The first run downloads the speech model, so it needs internet once.
Web searches and websites still need internet.
