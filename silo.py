import collections
import ctypes
import datetime
import difflib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
import xml.etree.ElementTree as ET
from pathlib import Path

import psutil
import pyperclip

from orb import Orb

USE_GEMINI = "--gemini" in sys.argv         
MODEL = os.getenv("SILO_MODEL", "gemini-3.5-flash-lite")
LOCAL_MODEL = os.getenv("SILO_LOCAL_MODEL", "qwen3.5:4b")
OLLAMA = "http://127.0.0.1:11434"    
SPEECH_MODEL = os.getenv("SILO_WHISPER", "base.en")  
# "Silo" and the ways the speech model tends to spell it
WAKE_WORDS = ("silo", "sylo", "sileo", "cielo", "shilo", "shiloh", "selo", "seelo",
              "sealo", "cilo", "zylo", "xylo", "psylo", "tylo", "thylo", "thalo", "fylo",
              "aylo", "asylo", "asyla", "haysylo", "zyla", "see low", "c low", "c-lo", "z-lo", "d-lo")
NOTES = Path.home() / "silo_notes.txt"
RATE = 16000
TEXT_MODE = "--text" in sys.argv
BACKGROUND = "--background" in sys.argv   # started with Windows, no window
LOG = Path.home() / "silo_log.txt"
AWAY = "--away" in sys.argv   # keep working while the screen is locked
AWAY_FILE = Path.home() / "silo_away.txt"
# after "hey", anything close will do: Salo, Salah, Solo, Siles
WAKE = re.compile(r"\b(?:he|hey|his|hi|hello|ok|okay)\W+[sz][aeiouy]{1,2}l\w{0,3}\b"
                  r"|\b(?:" + "|".join(WAKE_WORDS) + r")\b", re.I)

# other ways you might say an app's name
ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code",
           "chrome": "google chrome", "explorer": "file explorer"}

URGENT = re.compile(r"\b(urgent|asap|emergency|important|deadline|immediately|"
                    r"interview|exam|tonight|due today|call me)\b", re.I)
SECRET = re.compile(r"\b(otp|one[- ]time|verification code|security code|passcode|pin)\b"
                    r"|\d{4,8}\b.{0,30}\b(code|sign[- ]?in|log[- ]?in)\b"
                    r"|\b(code|sign[- ]?in|log[- ]?in)\b.{0,30}\b\d{4,8}\b", re.I)
VIP = ["Monu Jio","Papa","Mummy"]   
APPS = {}  # filled at start: app name -> Windows app id
ORB = Orb(enabled=False)   # the on-screen "second brain", started in main


# ---------- apps ----------

def load_apps():
    """Every app in the Start menu."""
    command = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
               "Get-StartApps | ConvertTo-Json")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                         capture_output=True, encoding="utf-8", check=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    found = json.loads(out)
    if isinstance(found, dict):
        found = [found]
    return {a["Name"].lower(): a["AppID"] for a in found
            if "uninstall" not in a["Name"].lower()}


def find_app(name):
    name = name.lower().strip()
    name = ALIASES.get(name, name)
    if not name:
        return None
    if name in APPS:
        return name
    partial = [a for a in APPS if re.search(rf"\b{re.escape(name)}\b", a)]
    if partial:
        return min(partial, key=len)
    close = difflib.get_close_matches(name, APPS, n=1, cutoff=0.7)
    return close[0] if close else None


def launch(app):
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + APPS[app]])


# ---------- keyboard ----------

def press(*keys):
    user32 = ctypes.windll.user32
    for key in keys:
        user32.keybd_event(key, 0, 0, 0)
    for key in reversed(keys):
        user32.keybd_event(key, 0, 2, 0)


def can_type(countdown=True):
    """Never type into a terminal, where text can run as a command."""
    if TEXT_MODE and countdown:
        print("Click on the target window. Going in 4 seconds...")
        time.sleep(4)
    user32 = ctypes.windll.user32
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(user32.GetForegroundWindow(), name, 256)
    return name.value not in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS")


def paste(text):
    old = pyperclip.paste()
    pyperclip.copy(text)
    press(0x11, 0x56)  # Ctrl+V
    time.sleep(0.5)
    if old:
        pyperclip.copy(old)


def type_in_app(text, app):
    launch(app)
    time.sleep(3)  # let it come to the front
    if not can_type(countdown=False):
        return f"I opened {app} but it isn't in front. Click on it and try again."
    paste(text)
    return f"Typed in {app}."


def send():
    if not can_type():
        return "I won't press Enter in a terminal."
    press(0x0D)
    return "Sent."


# ---------- tools: the AI can only do what is listed here ----------

def open_app(name: str) -> str:
    """Open any installed app by its name, for example Spotify or WhatsApp."""
    match = find_app(name)
    if not match:
        return f"I could not find an app called {name}."
    launch(match)
    time.sleep(3)  # let it load before anything is typed
    return "Opened " + match


def type_text(text: str) -> str:
    """Put text where the cursor is. It does not press Enter."""
    if not can_type():
        return "I don't type into terminals. Click on another window first."
    paste(text)
    return "Typed."


def search_web(query: str) -> str:
    """Open a Google search in the browser."""
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(query))
    return "Search opened in the browser."


def open_website(url: str) -> str:
    """Open a website in the browser."""
    if "://" not in url:
        url = "https://" + url
    if not url.startswith(("https://", "http://")):
        return "Only web links are allowed."
    webbrowser.open(url)
    return "Opened " + url


def get_status() -> str:
    """Get the current time, date, battery, CPU and RAM usage."""
    now = datetime.datetime.now().strftime("%A %d %B %Y, %I:%M %p")
    battery = psutil.sensors_battery()
    power = f"{battery.percent:.0f}%" if battery else "unknown"
    return (f"{now}. Battery {power}. CPU {psutil.cpu_percent(0.5)}%. "
            f"RAM {psutil.virtual_memory().percent}%.")


def media_control(action: str) -> str:
    """Control sound. action is one of: volume_up, volume_down, mute, play_pause."""
    keys = {"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD, "play_pause": 0xB3}
    key = keys.get(action)
    if key is None:
        return "Unknown action."
    for _ in range(5 if action.startswith("volume") else 1):
        press(key)
    return "Done."


def add_note(text: str) -> str:
    """Save a note or reminder to the notes file."""
    stamp = datetime.datetime.now().strftime("%d-%m %H:%M")
    with NOTES.open("a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {text}\n")
    return "Saved."


def read_notes() -> str:
    """Read the saved notes."""
    if not NOTES.exists():
        return "No notes yet."
    return NOTES.read_text(encoding="utf-8")[-3000:]


TOOLS = [open_app, type_text, search_web, open_website, get_status,
         media_control, add_note, read_notes]

SYSTEM = ("You are Silo, a voice assistant on a Windows laptop. Reply in one or "
          "two short sentences of plain text, with no markdown. Use the tools to "
          "act. When asked to write something, such as a prompt or an email, write "
          "it well and put it in with type_text. You cannot press Enter: the user "
          "says 'send'. Answer general questions yourself, and say when you are "
          "not sure. For news or anything live, offer to search the web. If no "
          "tool can do what is asked, say so. Never claim you did something "
          "unless a tool confirmed it.")


# ---------- the AI: a local model by default, Gemini with --gemini ----------

def run_tool(name, arguments):
    """Returns (worked, what to tell the user or the model)."""
    tool = {f.__name__: f for f in TOOLS}.get(name)
    if not tool:
        return False, f"There is no tool called {name}."
    try:
        return True, tool(**arguments)
    except Exception as e:
        print("Tool error:", e)
        return False, f"{name} failed."


def local_model():
    """Load the model in Ollama and return a function that answers one command."""
    from ollama import Client
    if "cloud" in LOCAL_MODEL:
        sys.exit("Cloud models are not local. Pick another SILO_LOCAL_MODEL.")
    client = Client(host=OLLAMA, timeout=300)
    system = {"role": "system", "content": SYSTEM}
    history = []

    def chat(messages, **options):
        return client.chat(model=LOCAL_MODEL, messages=messages, tools=TOOLS,
                           think=False, keep_alive="5m" if BACKGROUND else "30m",
                           options={"num_ctx": 4096, **options}).message

    if not BACKGROUND:   # in the background, load only when first needed
        print(f"Loading {LOCAL_MODEL}, this can take a minute...")
        try:
            chat([system, {"role": "user", "content": "hi"}], num_predict=1)
        except Exception as e:
            sys.exit(f"Local model not ready: {e}\n"
                     f"Open Ollama, then run: ollama pull {LOCAL_MODEL}")

    def ask(command):
        # remember only the last few exchanges, so replies stay quick
        starts = [i for i, m in enumerate(history) if m["role"] == "user"]
        if len(starts) > 6:
            del history[:starts[-6]]
        turn = [{"role": "user", "content": command}]
        for _ in range(4):
            message = chat([system] + history + turn)
            calls = message.tool_calls or []
            if not calls:
                reply = re.sub(r"<think>.*?</think>", "", message.content or "",
                               flags=re.S).strip() or "Done."
                break
            turn.append(message.model_dump(exclude_none=True))
            results = []
            for call in calls:
                name = call.function.name
                worked, result = run_tool(name, call.function.arguments)
                results.append((name, worked, result))
                turn.append({"role": "tool", "tool_name": name, "content": result})
            # say the result as it is, without waiting for the model again.
            # open_app is different: there may be something to type next.
            if all(worked and name != "open_app" for name, worked, _ in results):
                reply = " ".join(result for _, _, result in results)
                break
        else:
            reply = "I couldn't finish that."
        history.extend(turn + [{"role": "assistant", "content": reply}])
        return reply

    return ask


def gemini_model():
    if not os.getenv("GEMINI_API_KEY"):
        sys.exit("Set GEMINI_API_KEY first.")
    from google import genai
    from google.genai import types
    client = genai.Client()
    config = types.GenerateContentConfig(system_instruction=SYSTEM, tools=TOOLS)
    chat = client.chats.create(model=MODEL, config=config)
    return lambda command: chat.send_message(command).text or "Done."


# ---------- notifications: read locally, never sent to the AI ----------

def get_notifications(limit=30):
    """Read what is in the Windows notification centre."""
    folder = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Notifications"
    with tempfile.TemporaryDirectory() as tmp:
        for file in ("wpndatabase.db", "wpndatabase.db-wal"):
            if (folder / file).exists():
                shutil.copy(folder / file, tmp)
        db = sqlite3.connect(Path(tmp) / "wpndatabase.db")
        try:
            rows = db.execute(
                "SELECT h.PrimaryId, n.Payload FROM Notification n "
                "JOIN NotificationHandler h ON n.HandlerId = h.RecordId "
                "WHERE n.Type = 'toast' ORDER BY n.ArrivalTime DESC LIMIT ?",
                (limit,)).fetchall()
        finally:
            db.close()

    names = {app_id.lower(): name for name, app_id in APPS.items()}
    items = []
    for app_id, payload in rows:
        try:
            root = ET.fromstring(payload)
        except ET.ParseError:
            continue
        text = ". ".join(t.text.strip() for t in root.iter("text")
                         if t.text and t.text.strip())
        if text:
            short = app_id.split("!")[0].split("_")[0].split(".")[-1]
            items.append((names.get(app_id.lower(), short), text))
    return items


def is_urgent(text):
    return bool(URGENT.search(text)) or any(
        re.search(rf"\b{re.escape(person)}\b", text, re.I) for person in VIP)


def tell_notifications(urgent_only):
    items = get_notifications()
    if urgent_only:
        items = [(app, text) for app, text in items if is_urgent(text)]
    if not items:
        return "Nothing looks urgent." if urgent_only else "No notifications."
    lines = [f"{'Urgent' if urgent_only else 'Notifications'}: {len(items)}."]
    for app, text in items[:5]:
        if SECRET.search(text):
            lines.append(f"A security code from {app}. I won't read it aloud.")
        else:
            lines.append(f"{app}: {text[:150]}.")
    return " ".join(lines)


def do_sum(command):
    
    number = r"(-?\d+(?:\.\d+)?)"
    found = re.fullmatch(
        r"(?:(?:what(?:'s| is)|calculate) )?" + number +
        r" ?(plus|\+|minus|-|times|multiplied by|into|x|\*|×|divided by|/|÷) ?" + number,
        re.sub(r"(?<=\d),(?=\d{3})", "", command.lower().strip(" .!?=")))
    if not found:
        return None
    first, sign, second = found.groups()
    a, b = (float(n) if "." in n else int(n) for n in (first, second))
    if sign in ("plus", "+"):
        result = a + b
    elif sign in ("minus", "-"):
        result = a - b
    elif sign in ("divided by", "/", "÷"):
        if b == 0:
            return "You can't divide by zero."
        result = a / b
    else:
        result = a * b
    if isinstance(result, float):
        result = f"{result:.10g}"
    return f"{first} {sign} {second} is {result}."


def quick_status(low):
    """Battery, time and date, without any AI."""
    asked = re.fullmatch(r"how much battery(?: is)?(?: left)?|(?:(?:what(?:'s| is)?|tell me|check) )?"
                         r"(?:(?:the|my|today's) )?(battery|time|date)"
                         r"(?: (?:level|percentage|now|today|is it(?: now)?))?", low)
    if asked:   
        what = asked.group(1) or "battery"
        now = datetime.datetime.now()
        if what == "time":
            return now.strftime("It's %I:%M %p.")
        if what == "date":
            return now.strftime("Today is %A, %d %B %Y.")
        battery = psutil.sensors_battery()
        return f"Battery {battery.percent:.0f}%." if battery else "I can't read the battery."
    return None


NOTE = re.compile(r"\W*(?:please )?(?:remember (?:that|to)|note that|(?:make|take|add) (?:a )?note(?: that| to| of)?)"
                  r"\b[\s,:.]*(\w.*)", re.I | re.S)


def local_command(command):
    """Things handled without any AI. Returns None if the model is needed."""
    low = command.lower().strip(" .!?")
    typed = re.match(r"\W*(?:please )?(?:type|dictate)\b[\s,:]*(.+)", command, re.I | re.S)
    if typed:
        text = typed.group(1)
        
        where = re.match(r"(.+)\s+(?:in|into)\s+(?:the |my )?(.+?)(?: app)?[.!?]*$", text, re.I | re.S)
        if where:
            name = where.group(2).lower()
            name = ALIASES.get(name, name)
            if name in APPS:   # exact names only, so "I live in Bhopal" stays whole
                return type_in_app(where.group(1), name)
        return type_text(text)
    note = NOTE.match(command)
    if note:   
        return add_note(note.group(1).rstrip(" ."))
    total = do_sum(command)
    if total:
        return total
    status = quick_status(low)
    if status:
        return status
    wanted = re.match(r"(?:please )?(?:open|launch) (?:the )?(.+?)(?: app)?$", low)
    if wanted:
        app = find_app(wanted.group(1))
        if app:   # no AI needed, so it opens at once
            launch(app)
            return "Opening " + app
    if low in ("send", "send it", "press enter", "submit"):
        return send()
    if re.search(r"\banything (urgent|important)\b", low):
        return tell_notifications(True)
    if (re.search(r"\bnotifications?\b", low)
            and re.search(r"\b(read|check|any|my|urgent|important)\b", low)):
        return tell_notifications("urgent" in low or "important" in low)
    return None


# ---------- away mode: what Silo does while the screen is locked ----------

# These need the screen or show something private, so they wait for you.
LATER = re.compile(r"^\W*(?:(?:please|can you|could you) )*(?:open|launch|start|close|type|dictate|play|"
                   r"pause|mute|volume|turn|read|show|check|send|submit|press|search|google|"
                   r"exit|quit|shut down|catch me up|what did i miss)\b"
                   r"|\b(?:my|any|new)\b.*\b(?:notifications?|notes|messages?|emails?)\b"
                   r"|\banything (?:urgent|important)\b", re.I)
AWAY_SYSTEM = ("Write a complete, clear answer in plain text, without markdown. The user "
               "will read it later. You can't open apps, browse or look anything up, so "
               "say so if the request needs that.")
away_items = []   # (kind, text) since the screen was locked


def away_answer(question):
    """No tools and no earlier conversation: anyone may be asking."""
    if USE_GEMINI:
        from google import genai
        from google.genai import types
        config = types.GenerateContentConfig(system_instruction=AWAY_SYSTEM)
        return genai.Client().models.generate_content(
            model=MODEL, contents=question, config=config).text or "No answer."
    from ollama import Client
    reply = Client(host=OLLAMA, timeout=900).chat(
        model=LOCAL_MODEL, think=False, keep_alive="5m",
        options={"num_ctx": 4096, "num_predict": 1500},
        messages=[{"role": "system", "content": AWAY_SYSTEM},
                  {"role": "user", "content": question}]).message.content or ""
    return re.sub(r"<think>.*?</think>", "", reply, flags=re.S).strip() or "No answer."


def save_away(kind, command, result=""):
    away_items.append((kind, command))
    with AWAY_FILE.open("a", encoding="utf-8") as file:
        file.write(f"[{datetime.datetime.now():%d-%m %H:%M}] {kind}: {command}\n")
        if result:
            file.write(result + "\n")
        file.write("\n")


def away_command(command, say):
    """Only answers questions and takes notes. Nothing private is said aloud."""
    note = NOTE.match(command)
    if note:
        add_note(note.group(1).rstrip(" ."))
        save_away("NOTED", note.group(1))
        return "Noted."
    if LATER.search(command):
        save_away("WAITING FOR YOU", command)
        return "That needs you to sign in. I've put it on your list."
    quick = do_sum(command) or quick_status(command.lower().strip(" .!?"))
    if quick:
        return quick
    say("Okay, working on it.")
    try:
        answer = away_answer(command)
    except Exception as e:
        print("Error:", e)
        save_away("COULD NOT FINISH", command, str(e))
        return "I couldn't finish that. It's on your list."
    save_away("DONE", command, answer)
    return "Done. It's ready for when you sign in."


def few(items):
    """Up to three, so it doesn't talk for a minute."""
    text = "; ".join(item.strip(" .") for item in items[:3])
    return text + (f"; and {len(items) - 3} more" if len(items) > 3 else "")


def catch_up():
    if not AWAY_FILE.exists():
        return "Nothing to catch up on."
    notes = [text for kind, text in away_items if kind == "NOTED"]
    answers = [text for kind, text in away_items if kind == "DONE"]
    left = [text for kind, text in away_items if kind not in ("NOTED", "DONE")]
    away_items.clear()
    try:
        os.startfile(AWAY_FILE)
        end = " The list is open."
    except OSError as e:
        print("Error:", e)
        end = f" I couldn't open the list. It's {AWAY_FILE.name} in your user folder."
    if not (notes or answers or left):
        return "Nothing new." + end
    message = "Welcome back."
    if notes:
        message += f" You asked me to note: {few(notes)}."
    if answers:
        message += f" I answered: {few(answers)}."
    if left:
        message += f" Waiting for you: {few(left)}."
    return message + end


def keep_awake():
    """Stop Windows from sleeping by itself, but only on the charger."""
    while True:
        battery = psutil.sensors_battery()
        plugged = battery is None or battery.power_plugged
        ctypes.windll.kernel32.SetThreadExecutionState(
            ctypes.c_uint(0x80000001 if plugged else 0x80000000))
        time.sleep(30)


def polite(message):
    """Call the user sir once in every reply."""
    short = re.match(r"(Yes|Noted|Done|Goodbye|Welcome back|Nothing new)([.?])", message)
    if short:   # "Welcome back, sir. You asked me to..."
        return f"{short.group(1)}, sir{short.group(2)}{message[short.end():]}"
    text = message.rstrip()
    if re.search(r"\bsir\W*$", text, re.I):
        return text
    body = text.rstrip(" .!?")
    return f"{body}, sir{text[len(body):].strip() or '.'}"


# ---------- what the orb may show ----------

def on_screen(text):
    """Keep private text off the screen: someone may be watching."""
    if text.startswith(("Notifications:", "Urgent:")):
        return "Reading your notifications"
    if text.startswith("Welcome back"):
        return "Welcome back, sir"
    if text.startswith("["):
        return "Reading your notes"
    if re.match(r"\W*(please )?(type|dictate)\b", text, re.I):
        return "Typing..."
    return text


# ---------- voice ----------

class MicRefresh(Exception):
    """The mic should be reopened: long idle, laptop slept, or no real sound."""


mic_beats = 0        # goes up with every piece of sound received
listening = False


def noise_limit(np, levels):
    """Louder than this counts as speech. Follows the room as it changes."""
    return min(0.06, max(0.01, float(np.percentile(levels, 20)) * 2.2))


def record_phrase(np, sd, levels, deadline=None, stop=None):
    """Wait for speech, then record until a second of silence.
    Sound much quieter than the speaker counts as silence.
    Returns None if a deadline is given and nothing is said before it."""
    global mic_beats, listening
    block = RATE // 10
    before, frames, quiet, voiced, peak = [], [], 0, 0, 0
    waited, silent, last = 0, 0, time.time()
    listening = True
    try:
        with sd.InputStream(samplerate=RATE, channels=1, dtype="float32") as stream:
            while True:
                data = stream.read(block)[0][:, 0].copy()
                mic_beats += 1
                now = time.time()
                if now - last > 5:
                    raise MicRefresh("the laptop was asleep")
                last = now
                level = float(np.sqrt(np.mean(data ** 2)))
                loud = level > noise_limit(np, levels)
                levels.append(level)
                if not frames:
                    before = (before + [data])[-4:]
                    waited += 1
                    silent = 0 if data.any() else silent + 1
                    if loud:
                        frames, voiced, peak = before[:], 1, level
                    elif deadline:
                        if time.monotonic() > deadline:
                            return None
                    elif stop and stop():
                        return None
                    elif silent >= 300:
                        raise MicRefresh("no sound for 30 seconds")
                    elif waited >= 3000:
                        raise MicRefresh("5 minutes idle")
                    continue
                frames.append(data)
                peak = max(peak, level)
                loud = loud and level > 0.3 * peak
                voiced += loud
                quiet = 0 if loud else quiet + 1
                if quiet >= 10 and voiced < 3:   # a click or a key press
                    before, frames, quiet = [], [], 0
                elif quiet >= 10 or len(frames) >= 120:
                    return np.concatenate(frames)
    finally:
        listening = False


def watchdog():
    """If the mic freezes completely, start Silo again."""
    seen, stuck = -1, 0
    while True:
        time.sleep(5)
        stuck = stuck + 1 if listening and mic_beats == seen else 0
        seen = mic_beats
        if stuck >= 4:
            print(f"{datetime.datetime.now():%H:%M} Mic frozen, restarting Silo.")
            args = [a for a in sys.argv if a != "--restarted"] + ["--restarted"]
            subprocess.Popen([sys.executable] + args)
            os._exit(1)


def screen_locked():
    """So nobody can ask a locked laptop to read your notifications."""
    try:
        wts = ctypes.windll.wtsapi32
        data, size = ctypes.c_void_p(), ctypes.c_ulong()
        if not wts.WTSQuerySessionInformationW(None, -1, 25, ctypes.byref(data),
                                               ctypes.byref(size)):
            return False
        flags = ctypes.c_long.from_address(data.value + 16).value
        wts.WTSFreeMemory(data)
        return flags == 0   # 0 is locked, 1 is unlocked
    except Exception:
        return False


def restart_audio(sd, error):
    """The mic can vanish for a while, for example after sleep."""
    print("Microphone error:", error)
    time.sleep(5)
    sd._terminate()
    sd._initialize()


def voice_commands(say):
    import numpy as np
    import sounddevice as sd
    from faster_whisper import WhisperModel

    print("Loading speech model (first run downloads it)...")
    settings = {"device": "cpu", "compute_type": "int8", "cpu_threads": 4}
    try:   # use the saved copy, without going online
        whisper = WhisperModel(SPEECH_MODEL, local_files_only=True, **settings)
    except Exception:
        whisper = WhisperModel(SPEECH_MODEL, **settings)

    print("Stay quiet for 2 seconds, measuring room noise...")
    while True:
        try:
            noise = sd.rec(RATE * 2, samplerate=RATE, channels=1, dtype="float32")
            sd.wait()
            break
        except sd.PortAudioError as e:
            restart_audio(sd, e)
    levels = collections.deque(maxlen=300)   # the last 30 seconds
    for i in range(20):
        part = noise[i * RATE // 10:(i + 1) * RATE // 10]
        levels.append(float(np.sqrt(np.mean(part ** 2))))
    print(f"Mic threshold: {noise_limit(np, levels):.3f}")
    clips, heard, busy = 0, 0, 0.0

    if "--restarted" not in sys.argv:
        say("Silo online.")
    awake = False
    deadline = None
    was_locked, checks = False, 0

    def back():   # signed in again? looks about once a second
        nonlocal was_locked, checks
        checks += 1
        if not AWAY or checks % 10:
            return False
        if screen_locked():
            was_locked = True
            return False
        return was_locked

    while True:
        try:
            audio = record_phrase(np, sd, levels, deadline if awake else None, back)
        except MicRefresh as e:
            if BACKGROUND:   # numbers only, never what was said
                print(f"{datetime.datetime.now():%H:%M} Mic reopened ({e}). Level "
                      f"{levels[-1]:.4f}, threshold {noise_limit(np, levels):.3f}, "
                      f"{clips} sounds checked in {busy:.0f} s, {heard} had words.")
            awake = False
            sd._terminate()
            sd._initialize()
            continue
        except sd.PortAudioError as e:
            restart_audio(sd, e)
            continue
        if audio is None:   # said "Silo" but nothing after it
            awake = False
            ORB.hide()
            if was_locked and not screen_locked():
                was_locked = False
                say(catch_up() if away_items else "Welcome back.")
            continue
        if screen_locked():
            was_locked = AWAY
            if not AWAY:
                awake = False
                ORB.hide()
                continue
        # one try only: retries on music and noise are what eat the battery
        start = time.time()
        segments, _ = whisper.transcribe(audio, language="en", vad_filter=True,
                                         temperature=0, condition_on_previous_text=False,
                                         no_repeat_ngram_size=3,
                                         initial_prompt="Hey Silo.")
        text = " ".join(s.text.strip() for s in segments
                        if s.compression_ratio < 2.4 and s.avg_logprob > -1.2
                        ).strip()   # drop looping text and wild guesses
        clips += 1
        busy += time.time() - start
        if not BACKGROUND:   # only in your own terminal, never in the log
            print(f"Heard: {text or '(no words)'}   [threshold {noise_limit(np, levels):.3f}]")
        if not text:
            continue
        heard += 1

        if awake:
            awake = False
            yield text
            continue

        found = WAKE.search(text)
        if found:
            command = text[found.end():].lstrip(" ,.!?").strip()
            again = WAKE.match(command)
            while again:   # "Silo, Silo, what time is it"
                command = command[again.end():].lstrip(" ,.!?").strip()
                again = WAKE.match(command)
            if command:
                yield command
            else:
                say("Yes?")
                ORB.show("listening", "Listening...")
                awake = True
                deadline = time.monotonic() + 8


def typed_commands(say):
    say("Silo Online and Waiting for your commands.")
    while True:
        text = input("You: ").strip()
        if text:
            yield text


# ---------- main ----------

def only_one():
    """Two copies would both answer. Returns a socket to hold on to, or None."""
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", 47653))
    except OSError:
        return None
    return lock


def main():
    global ORB
    if not TEXT_MODE:
        lock = only_one()
        for _ in range(10 if "--restarted" in sys.argv else 0):
            if lock:
                break
            time.sleep(1)   # the old copy is still closing
            lock = only_one()
        if not lock:
            sys.exit("Silo is already running. Say 'Silo, shut down' first.")
    if BACKGROUND:   # there is no window, so errors go to a file
        sys.stdout = sys.stderr = LOG.open("a" if "--restarted" in sys.argv else "w", encoding="utf-8", buffering=1)
    APPS.update(load_apps())
    print(f"Found {len(APPS)} apps.")

    voice = None
    if not TEXT_MODE:
        import win32com.client
        voice = win32com.client.Dispatch("SAPI.SpVoice")

    if BACKGROUND:
        threading.Thread(target=watchdog, daemon=True).start()
    if AWAY and not TEXT_MODE:
        threading.Thread(target=keep_awake, daemon=True).start()

    ORB = Orb(enabled="--no-orb" not in sys.argv)

    def say(message):
        message = polite(message)
        if not BACKGROUND:   # what is said never goes into the log
            print("Silo:", message)
        if voice:
            ORB.show("speaking", on_screen(message))
            voice.Speak(message)
            ORB.hide()
        else:   # typed mode: leave it up long enough to read
            ORB.show("speaking", on_screen(message), seconds=4)

    ask = gemini_model() if USE_GEMINI else local_model()

    commands = typed_commands(say) if TEXT_MODE else voice_commands(say)
    try:
        for command in commands:
            if not TEXT_MODE and not BACKGROUND:
                print("You:", command)
            word = command.lower().strip(" .!?")
            if word == "goodbye" and BACKGROUND:
                say("Goodbye.")   # keeps listening for its name
                continue
            if AWAY and not TEXT_MODE and screen_locked():
                say(away_command(command, say))
                continue
            if word in ("catch me up", "what did i miss"):
                say(catch_up())
                continue
            if word in ("exit", "quit", "shut down", "goodbye"):
                say("Goodbye.")
                if TEXT_MODE:
                    time.sleep(1.5)   # let the orb be seen
                break
            ORB.show("thinking", on_screen(command))
            try:
                reply = local_command(command)
                if reply is None:
                    start = time.time()
                    reply = ask(command)
                    print(f"({time.time() - start:.1f} s)")
                say(reply)
            except Exception as e:
                print("Error:", e)
                if not USE_GEMINI:
                    say("The local model is not responding. Is Ollama running?")
                elif "503" in str(e) or "429" in str(e):
                    say("Gemini is busy or out of free requests. Try again in a minute.")
                else:
                    say("Something went wrong. Check the "
                        + ("log file." if BACKGROUND else "terminal."))
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    finally:
        ORB.close()


if __name__ == "__main__":
    main()
