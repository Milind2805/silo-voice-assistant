# Silo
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

| Run | Passed | Median time | What it got wrong |
|-----|--------|-------------|-------------------|
| 1 | 14 of 15 | 16.8 s | said 12 times 15 is 720 |
| 2 | 14 of 15 | 15.3 s | read the notes when asked to remember something |

Answers vary between runs, and 15 commands is only a smoke test. Because of
these misses, two-number sums and "remember that ..." are now handled without
the model.

The first run downloads the speech model, so it needs internet once.
Web searches and websites still need internet.
