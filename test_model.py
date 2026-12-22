"""Scores the offline model on sample commands. Nothing is actually opened or typed."""
import re
import statistics
import time

from ollama import Client

import jarvis

# command, the tool it should pick (None = just answer)
TESTS = [
    ("how much battery is left", "get_status"),
    ("what time is it", "get_status"),
    ("turn the volume up", "media_control volume_up"),
    ("make it a bit quieter", "media_control volume_down"),
    ("mute the sound", "media_control mute"),
    ("pause the music", "media_control play_pause"),
    ("search google for pointers in C", "search_web"),
    ("go to github.com", "open_website"),
    ("remember that my assignment is due on Friday", "add_note"),
    ("what did I ask you to remember", "read_notes"),
    ("can you start spotify", "open_app"),
    ("write a polite email asking for two days of leave", "type_text"),
    ("what is a pointer", None),
    ("what is 12 times 15", None),
    ("who wrote the Ramayana", None),
]

# a word the spoken answer must contain
ANSWERS = {"what is a pointer": "address",
           "what is 12 times 15": "180",
           "who wrote the Ramayana": "valmiki"}

client = Client(host=jarvis.OLLAMA)


def ask(command):
    return client.chat(model=jarvis.LOCAL_MODEL, tools=jarvis.TOOLS, think=False,
                       keep_alive="30m", options={"num_ctx": 4096},
                       messages=[{"role": "system", "content": jarvis.SYSTEM},
                                 {"role": "user", "content": command}]).message


print(f"Loading {jarvis.LOCAL_MODEL}...")
ask("hi")

passed, times = 0, []
for command, expected in TESTS:
    start = time.time()
    message = ask(command)
    times.append(time.time() - start)

    picked, answer = None, ""
    if message.tool_calls:
        call = message.tool_calls[0].function
        picked = call.name
        if picked == "media_control":
            picked += " " + str(call.arguments.get("action"))
    else:
        answer = re.sub(r"<think>.*?</think>", "", message.content or "", flags=re.S).strip()

    ok = picked == expected and ANSWERS.get(command, "") in answer.lower()
    passed += ok
    print(f"{'PASS' if ok else 'FAIL'}  {times[-1]:5.1f}s  {command}  ->  {picked or answer[:80]}")

print(f"\n{passed} of {len(TESTS)} passed, median {statistics.median(times):.1f} s")
