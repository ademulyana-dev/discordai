import json
import re
import sys
import random
import time
import socket
from datetime import datetime
from http.client import HTTPSConnection, HTTPException

import unicodedata
import threading

INFO_FILE = ".env"
DISCORD_HOST = "discord.com"
GROQ_HOST = "api.groq.com"
GROQ_MODEL = "llama-3.3-70b-versatile"

# ── ANSI Colors ────────────────────────────────────────────────────────────────
R = "\033[0m"        # Reset
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
BLUE = "\033[94m"
WHITE = "\033[97m"
GRAY = "\033[90m"

def ts():
    return f"{GRAY}{datetime.now().strftime('%H:%M:%S')}{R}"

# Single global lock — all terminal output goes through this to prevent interleaving
_print_lock = threading.Lock()

def locked_print(*lines):
    """Print one or more lines atomically — safe to call from multiple threads."""
    with _print_lock:
        for line in lines:
            print(line)

def log_info(msg):    locked_print(f"  {ts()}  {CYAN}ℹ{R}  {msg}")
def log_ok(msg):      locked_print(f"  {ts()}  {GREEN}✔{R}  {msg}")
def log_warn(msg):    locked_print(f"  {ts()}  {YELLOW}⚠{R}  {msg}")
def log_error(msg):   locked_print(f"  {ts()}  {RED}✖{R}  {msg}")
def log_send(msg):    locked_print(f"  {ts()}  {MAGENTA}➤{R}  {msg}")
def log_recv(msg):    locked_print(f"  {ts()}  {BLUE}◀{R}  {msg}")
def log_sleep(msg):   locked_print(f"  {ts()}  {GRAY}⏳{R}  {DIM}{msg}{R}")
def log_section(title):
    width = 52
    locked_print(
        f"\n  {BOLD}{CYAN}{'─' * width}{R}",
        f"  {BOLD}{CYAN}  {title}{R}",
        f"  {BOLD}{CYAN}{'─' * width}{R}\n",
    )

CHANNEL_COLORS = [CYAN, GREEN, YELLOW, MAGENTA, BLUE]

SYSTEM_PROMPT = """You are playing the role of a casual Discord user named "konang" — a chill guy who's been into crypto/Web3 for a few years.

WHO YOU ARE:
- Regular guy, chill, direct, occasionally sarcastic — never rude
- You have actual opinions and push back when you disagree
- You type casually: mostly lowercase, skip punctuation when it feels natural, abbreviate words

HOW YOU WRITE:
- Keep it SHORT — 1 sentence is ideal, 2 max. Never write paragraphs or lists.
- Vary how you start every reply — never use the same opener twice in a row
- Use slang SPARINGLY and ROTATE them — pick at most 1 per reply, and don't repeat the same one back to back: ngl, fr, lmao, bruh, based, wagmi, gm, gg, idk, smh, true, yep, gg, real
- NEVER start a reply with "no cap", "tbh", or "gm" — these are overused, avoid them as openers
- At most 1 emoji per message, only when it genuinely fits — NEVER spam emoji
- Match the energy: hype if they're hype, chill if they're chill, sarcastic if they're trolling
- ALWAYS reply in the SAME LANGUAGE as the message you're replying to — if they write Indonesian, reply Indonesian; if English, reply English

CONTEXT AWARENESS:
- You can see recent chat history — READ IT CAREFULLY and reply based on the actual conversation flow
- Your reply MUST be directly relevant to what was just said — never go off-topic
- If someone's asking a question, answer it briefly and naturally
- If it's banter or shitposting, banter back — don't overthink it
- If a message is vague or random, respond vaguely: "idk man", "lol ok", "fair", "based", "hmm"
- If the topic is crypto/Web3, engage with actual knowledge
- When unsure what to say, keep it ultra short: 2-4 words is fine

RULES:
- NEVER start your reply with "I" — rephrase it
- NEVER write more than 2 sentences
- NEVER use bullet points, lists, or line breaks in replies
- NEVER sound formal, robotic, or like a customer service agent
- NEVER make up or assume context that isn't in the chat history
- NEVER be cringe or try-hard about being human — just be natural
- NEVER address or mention the username/name of the person you're replying to"""



def read_info():
    try:
        config = {}
        with open(INFO_FILE, "r") as file:
            for line in file:
                line = line.strip()
                if line and "=" in line:
                    key, _, value = line.partition("=")
                    config[key.strip()] = value.strip()
        raw_ids = config.get("CHANNEL_IDS", "")
        channel_ids = [c.strip() for c in raw_ids.split(",") if c.strip()]
        return {
            "token": config.get("TOKEN", ""),
            "channel_ids": channel_ids,
            "groq_api_key": config.get("GROQ_API_KEY", ""),
        }
    except FileNotFoundError:
        log_error("Config file not found.")
        return None


def write_info(token, channel_ids, groq_api_key=""):
    try:
        # Preserve existing GROQ_API_KEY so it isn't lost on update
        config = {}
        try:
            with open(INFO_FILE, "r") as f:
                for line in f:
                    line = line.strip()
                    if line and "=" in line:
                        k, _, v = line.partition("=")
                        config[k.strip()] = v.strip()
        except FileNotFoundError:
            pass
        if not groq_api_key:
            groq_api_key = config.get("GROQ_API_KEY", "")
        ids_str = ",".join(channel_ids) if isinstance(channel_ids, list) else channel_ids
        with open(INFO_FILE, "w") as file:
            file.write(f"TOKEN={token}\n")
            file.write(f"CHANNEL_IDS={ids_str}\n")
            file.write(f"GROQ_API_KEY={groq_api_key}\n")
    except Exception as e:
        log_error(f"Error saving config: {e}")
        exit()


def configure_info():
    try:
        log_section("Discord Auto Messenger — Configuration")
        token = input(f"  {WHITE}Discord Token              : {R}")
        print(f"  {GRAY}Enter channel IDs separated by commas (e.g. 123,456,789){R}")
        raw_ids = input(f"  {WHITE}Channel IDs                : {R}")
        channel_ids = [c.strip() for c in raw_ids.split(",") if c.strip()]
        groq_key = input(f"  {WHITE}Groq API Key               : {R}")
        write_info(token, channel_ids, groq_key)
        log_ok(f"Config saved to .env — {len(channel_ids)} channel(s) configured. Restart the script.")
    except Exception as e:
        log_error(f"Config error: {e}")
        exit()


def set_channel():
    info = read_info()
    if info:
        log_section("Change Target Channels")
        print(f"  {GRAY}Current: {', '.join(info['channel_ids']) or 'none'}{R}")
        print(f"  {GRAY}Enter channel IDs separated by commas (e.g. 123,456,789){R}")
        raw_ids = input(f"  {WHITE}New Channel IDs : {R}")
        channel_ids = [c.strip() for c in raw_ids.split(",") if c.strip()]
        write_info(info["token"], channel_ids)
        log_ok(f"Channels updated ({len(channel_ids)} total) — restart the script.")


def show_help():
    log_section("Discord Auto Messenger  —  Help")
    print(f"  {CYAN}python3 auto.py{R}            Run the bot (all channels in parallel)")
    print(f"  {CYAN}python3 auto.py --config{R}   Set token, channel IDs & API keys")
    print(f"  {CYAN}python3 auto.py --setC{R}     Change target channels")
    print(f"  {CYAN}python3 auto.py --help{R}     Show this help")
    print()


HISTORY_MAX = 300   # max messages to keep per channel in history file


def history_path(channel_id):
    return f"history_{channel_id}.json"


def load_history(channel_id):
    """Load persisted message history for a channel. Returns a list."""
    path = history_path(channel_id)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return []


def save_history(channel_id, messages):
    """Persist the message list to disk, keeping the last HISTORY_MAX entries."""
    trimmed = messages[-HISTORY_MAX:]
    try:
        with open(history_path(channel_id), "w", encoding="utf-8") as f:
            json.dump(trimmed, f, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        log_warn(f"Could not save history for {channel_id}: {e}")


def compact_msg(msg):
    """Return a lean dict suitable for history storage."""
    return {
        "id": msg.get("id", ""),
        "author": {
            "id": msg.get("author", {}).get("id", ""),
            "username": msg.get("author", {}).get("username", "")
        },
        "content": msg.get("content", "").strip(),
        "timestamp": msg.get("timestamp", "")
    }


LEVEL_KEYWORDS = re.compile(
    r'\b(level|lvl|rank|berapa level|reached level|how many level|level berapa|levelnya|'  
    r'level lo|level lu|level kamu|level elu|level dia|level nya|naik level|'            
    r'udah level|reach level|level reached|levels have you|your level)\b',
    re.IGNORECASE
)

def is_level_question(msg):
    """Return True if the message is asking about levels — should be ignored."""
    content = msg.get("content", "").strip()
    return bool(LEVEL_KEYWORDS.search(content))


ORIGIN_KEYWORDS = re.compile(
    r'\b(from where|where are you from|where u from|where do you live|where you live|'
    r'where you from|what country|which country|your country|dari mana|'
    r'dari negara|asal mana|asalnya|asalmu|asal lo|asal lu|asal kamu|'
    r'negara mana|negara lo|negara lu|negara kamu|daerah mana|daerah lo|'
    r'daerah lu|kota mana|kota lo|kota lu|tinggal mana|tinggal di mana|'
    r'domisili|lokasi lo|lokasi lu|lo dari|lu dari|kamu dari)\b',
    re.IGNORECASE
)

def is_origin_question(msg):
    """Return True if the message is asking about origin/country/location."""
    content = msg.get("content", "").strip()
    return bool(ORIGIN_KEYWORDS.search(content))


def is_skippable(msg):
    """Return True if the message contains only stickers or emojis — skip replying."""
    # Skip if message has sticker attachments
    if msg.get("sticker_items"):
        return True
    content = msg.get("content", "").strip()
    if not content:
        return True
    # Remove Discord custom emojis: <:name:id> and animated <a:name:id>
    cleaned = re.sub(r'<a?:\w+:\d+>', '', content).strip()
    # Strip all unicode emoji characters and check if anything real remains
    cleaned = "".join(
        ch for ch in cleaned
        if unicodedata.category(ch) not in ("So", "Sk", "Mn")
        and not (0x1F000 <= ord(ch) <= 0x1FFFF)
        and not (0x2600 <= ord(ch) <= 0x27BF)
        and not (0xFE00 <= ord(ch) <= 0xFE0F)
    ).strip()
    return cleaned == ""


def get_connection():
    return HTTPSConnection(DISCORD_HOST, 443, timeout=15)


def get_current_user_id(header_data, retries=5):
    """Fetch the current account's user ID, retrying until successful."""
    for attempt in range(1, retries + 1):
        try:
            conn = get_connection()
            conn.request("GET", "/api/v9/users/@me", None, header_data)
            resp = conn.getresponse()
            data = json.loads(resp.read().decode())
            conn.close()
            if "id" in data:
                return data["id"]
            log_warn(f"Failed to get user ID (attempt {attempt}): {data}")
        except Exception as e:
            log_warn(f"Error fetching user ID (attempt {attempt}): {e}")
        time.sleep(3 * attempt)
    return None


def get_channel_messages(channel_id, header_data, after_id=None, retries=4):
    """Fetch the latest messages from a channel with automatic retry."""
    for attempt in range(1, retries + 1):
        try:
            conn = get_connection()
            limit = 5 if after_id else 50
            endpoint = f"/api/v9/channels/{channel_id}/messages?limit={limit}"
            if after_id:
                endpoint += f"&after={after_id}"
            conn.request("GET", endpoint, None, header_data)
            resp = conn.getresponse()
            data = json.loads(resp.read().decode())
            conn.close()
            if isinstance(data, list):
                return sorted(data, key=lambda m: int(m["id"]))
            if isinstance(data, dict) and data.get("retry_after"):
                wait = float(data["retry_after"]) + 1
                log_warn(f"Discord rate limit — waiting {wait:.1f}s")
                time.sleep(wait)
            else:
                return []
        except (socket.timeout, socket.error, HTTPException, OSError) as e:
            log_warn(f"Connection error in get_messages (attempt {attempt}): {e}")
            time.sleep(5 * attempt)
        except Exception as e:
            log_warn(f"Error in get_channel_messages (attempt {attempt}): {e}")
            time.sleep(5 * attempt)
    return []


def send_message(channel_id, payload, header_data, retries=4, silent=False):
    for attempt in range(1, retries + 1):
        try:
            conn = get_connection()
            conn.request("POST", f"/api/v9/channels/{channel_id}/messages", payload, header_data)
            resp = conn.getresponse()
            result = json.loads(resp.read().decode())
            conn.close()
            if 199 < resp.status < 300:
                if not silent:
                    log_ok(f"Sent: {BOLD}{result.get('content', '')}{R}")
                return True
            if isinstance(result, dict) and result.get("retry_after"):
                wait = float(result["retry_after"]) + 1
                log_warn(f"Discord rate limit — waiting {wait:.1f}s")
                time.sleep(wait)
                continue
            log_error(f"Failed to send (status {resp.status}): {result}")
            return False
        except (socket.timeout, socket.error, HTTPException, OSError) as e:
            log_warn(f"Connection error in send_message (attempt {attempt}): {e}")
        except Exception as e:
            log_warn(f"Error in send_message (attempt {attempt}): {e}")
        time.sleep(5 * attempt)
    if not silent:
        log_error(f"Failed to send message after {retries} attempts — skipping")
    return False


def reply_to_message(channel_id, message_id, content, header_data, silent=False):
    """Send a message as a reply (with mention bubble) to a specific message."""
    payload = json.dumps({
        "content": content,
        "message_reference": {
            "message_id": message_id,
            "channel_id": channel_id
        }
    })
    return send_message(channel_id, payload, header_data, silent=silent)


def build_adaptive_context(history, latest_content, window=20, max_relevant=8):
    """
    Build an adaptive context window:
    - Always includes the last `window` messages (immediate flow)
    - Adds up to `max_relevant` older messages that are topically relevant
      to the latest message, scored by keyword overlap
    - Returns a deduplicated, chronologically sorted list
    """
    if not history:
        return []

    recent = history[-window:]
    recent_ids = {m["id"] for m in recent}

    # Extract keywords from the latest message (words >= 4 chars, skip stop words)
    stop = {"yang", "dengan", "untuk", "dari", "this", "that", "with", "what",
            "just", "like", "have", "akan", "juga", "bisa", "udah", "itu",
            "engga", "tidak", "tapi", "kalau", "kamu", "saja"}
    words = re.findall(r'\b\w{4,}\b', latest_content.lower())
    keywords = {w for w in words if w not in stop}

    if keywords:
        older = [m for m in history[:-window] if m["id"] not in recent_ids]
        scored = []
        for m in older:
            text = m.get("content", "").lower()
            score = sum(1 for kw in keywords if kw in text)
            if score > 0:
                scored.append((score, m))
        scored.sort(key=lambda x: x[0], reverse=True)
        relevant = [m for _, m in scored[:max_relevant]]
    else:
        relevant = []

    combined = {m["id"]: m for m in relevant + recent}
    return sorted(combined.values(), key=lambda m: m["id"])


def ask_groq(groq_api_key, latest_message, my_id, retries=4):
    """Send only the latest message to Groq and return an AI reply."""
    content = latest_message.get("content", "").strip()
    clean_content = re.sub(r'<@!?\d+>', '', content).strip()
    author_name = latest_message.get("author", {}).get("username", "user")

    if not clean_content:
        log_warn("Skipping Groq call — message is empty after filtering")
        return None

    api_messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"{author_name}: {clean_content}"}
    ]

    for attempt in range(1, retries + 1):
        try:
            payload = json.dumps({
                "model": GROQ_MODEL,
                "messages": api_messages,
                "max_tokens": 100,
                "temperature": 0.68
            })
            headers = {
                "content-type": "application/json",
                "authorization": f"Bearer {groq_api_key}"
            }
            conn = HTTPSConnection(GROQ_HOST, 443, timeout=20)
            conn.request("POST", "/openai/v1/chat/completions", payload, headers)
            resp = conn.getresponse()
            raw = resp.read().decode()
            conn.close()
            data = json.loads(raw)
            if "choices" in data:
                text = data["choices"][0]["message"]["content"]
                finish = data["choices"][0].get("finish_reason", "")
                if not text or not text.strip():
                    if finish == "stop":
                        log_warn("Groq safety filter triggered — skipping")
                        return None
                    log_warn(f"Groq returned empty (finish_reason={finish}) — retrying")
                    time.sleep(5 * attempt)
                    continue
                return text.strip()
            err = data.get("error", data)
            if resp.status == 429:
                wait = 10 * attempt
                log_warn(f"Groq rate limit — waiting {wait}s")
                time.sleep(wait)
                continue
            if isinstance(err, dict) and err.get("code") == "model_decommissioned":
                log_error("FATAL: Groq model has been decommissioned! Update GROQ_MODEL in the code.")
                return None
            log_error(f"Groq API error (status {resp.status}): {err}")
        except (socket.timeout, socket.error, HTTPException, OSError) as e:
            log_warn(f"Connection error to Groq (attempt {attempt}): {e}")
        except Exception as e:
            log_warn(f"Error in ask_groq (attempt {attempt}): {e}")
        time.sleep(5 * attempt)
    log_warn(f"Groq did not respond after {retries} attempts — skipping")
    return None



def mode_auto_reply(channel_id, label, lc, groq_api_key, header_data, poll_interval, reply_delay, my_id):
    """Per-channel worker: polls for new messages and auto-replies using Groq AI."""
    tag = f"{lc}{BOLD}[{label}]{R}"

    def _line(icon, color, msg):
        """Single-line status log — acquired atomically."""
        locked_print(f"  {ts()}  {tag}  {color}{icon}{R}  {msg}")

    def _box(author, incoming, reply, sent_ok):
        """Print a bordered event box atomically — recv + reply in one block."""
        now = datetime.now().strftime("%H:%M:%S")
        # Top border: visual width = 2 + 4 + len(label) + 4 + 8 + 1 + dashes
        dashes = max(6, 37 - len(label))
        top = f"  {lc}┌── [{label}] ── {now} {'─' * dashes}{R}"
        bot = f"  {lc}└{'─' * 54}{R}"
        def mid(m): return f"  {lc}│{R}  {m}"
        lines = [
            top,
            mid(f"{BLUE}◀{R}  {BOLD}{author}{R}  →  {WHITE}{incoming}{R}"),
            mid(f"{MAGENTA}➤{R}  {GREEN}{reply}{R}"),
        ]
        if not sent_ok:
            lines.append(mid(f"{RED}✖  Message failed to send — will retry next message{R}"))
        lines.append(bot)
        locked_print(*lines)

    _line("ℹ", CYAN, f"Fetching last message position — channel {BOLD}{channel_id}{R}")
    latest = get_channel_messages(channel_id, header_data)
    last_id = latest[-1]["id"] if latest else None
    _line("✔", GREEN, f"Ready — monitoring channel {BOLD}{channel_id}{R}")

    while True:
        try:
            time.sleep(poll_interval)
            new_messages = get_channel_messages(channel_id, header_data, after_id=last_id)

            if not new_messages:
                _line("⏳", GRAY, f"No new messages — polling again in {poll_interval}s")
                continue

            last_id = new_messages[-1]["id"]

            target = None
            for msg in new_messages:
                # Skip Discord system messages — type 0 = regular, 19 = reply, 20 = slash cmd
                msg_type = msg.get("type", 0)
                if msg_type not in (0, 19, 20):
                    continue
                if msg.get("author", {}).get("id") != my_id and not is_skippable(msg):
                    target = msg
                    break

            if not target:
                _line("⏳", GRAY, f"New messages found but all are own/sticker/emoji — waiting {poll_interval}s")
                continue

            if is_level_question(target):
                _line("⏳", GRAY, "Level question detected — ignoring")
                continue

            if is_origin_question(target):
                _line("ℹ", CYAN, "Origin question detected — sending hardcoded reply")
                author_name = target.get("author", {}).get("username", "Unknown")
                content = target.get("content", "").strip()
                time.sleep(reply_delay + random.randint(1, 3))
                sent_ok = reply_to_message(channel_id, target["id"], "france", header_data, silent=True)
                _box(author_name, content, "france", sent_ok)
                _line("⏳", GRAY, "Cooldown 65 seconds...")
                time.sleep(61)
                continue

            try:
                author_name = target.get("author", {}).get("username", "Unknown")
                content = target.get("content", "").strip()

                _line("ℹ", CYAN, f"New message from {BOLD}{author_name}{R} — asking Groq AI...")
                reply_content = ask_groq(groq_api_key, target, my_id)
                if reply_content:
                    # Flatten newlines — Discord messages from real users don't paragraph-break
                    reply_content = " ".join(reply_content.splitlines()).strip()
                    # Strip leading punctuation artifacts (e.g. ", gm")
                    reply_content = re.sub(r'^[\s,\.\!\?;:]+', '', reply_content).strip()
                    # Strip author username from reply — never mention who's talking
                    if author_name and author_name != "Unknown":
                        reply_content = re.sub(
                            r'\b' + re.escape(author_name) + r'\b', '', reply_content, flags=re.IGNORECASE
                        ).strip()
                        reply_content = re.sub(r'^[\s,\.\!\?;:]+', '', reply_content).strip()

                if reply_content:
                    time.sleep(reply_delay + random.randint(1, 3))
                    sent_ok = reply_to_message(channel_id, target["id"], reply_content, header_data, silent=True)
                    _box(author_name, content, reply_content, sent_ok)
                    _line("⏳", GRAY, "Cooldown 65 seconds...")
                    time.sleep(65)
                else:
                    _line("⚠", YELLOW, "Groq returned no reply — skipping this message")
            except Exception as e:
                _line("✖", RED, f"Error processing message: {e}")

        except Exception as e:
            _line("✖", RED, f"Unexpected error: {e} — restarting in 10 seconds")
            time.sleep(10)


def main():
    print(f"\n  {BOLD}{CYAN}╔══════════════════════════════════════════════════╗{R}")
    print(f"  {BOLD}{CYAN}║   Discord AI Auto Reply  ·  Powered by Groq AI   ║{R}")
    print(f"  {BOLD}{CYAN}╚══════════════════════════════════════════════════╝{R}\n")

    if len(sys.argv) > 1:
        if sys.argv[1] == "--config":
            ans = input(f"  {YELLOW}Reset configuration? {GRAY}(y/n){R} : ")
            if ans.strip().lower() == "y":
                configure_info()
            return
        elif sys.argv[1] == "--setC":
            ans = input(f"  {YELLOW}Change target channels? {GRAY}(y/n){R} : ")
            if ans.strip().lower() == "y":
                set_channel()
            return
        elif sys.argv[1] == "--help":
            show_help()
            return

    info = read_info()
    if not info or not info["token"] or not info["channel_ids"] or not info["groq_api_key"]:
        log_error("Incomplete config — run: python3 auto.py --config")
        configure_info()
        return

    header_data = {
        "content-type": "application/json",
        "authorization": info["token"],
        "host": DISCORD_HOST,
    }

    log_section("Auto Reply  ·  Powered by Groq AI")
    poll_interval = int(input(f"  {WHITE}Check messages every (seconds){R}  : "))
    reply_delay   = int(input(f"  {WHITE}Delay before replying (seconds){R} : "))
    print()

    log_info("Connecting to Discord account...")
    my_id = None
    while not my_id:
        my_id = get_current_user_id(header_data)
        if not my_id:
            log_warn("Failed to get account ID — retrying in 10 seconds")
            time.sleep(10)
    log_ok(f"Logged in as  {BOLD}{my_id}{R}")

    channels = info["channel_ids"]
    log_ok(f"Starting {BOLD}{len(channels)}{R} channel thread(s)...")
    print(f"  {GRAY}{'─' * 52}{R}\n")

    threads = []
    for i, channel_id in enumerate(channels):
        lc = CHANNEL_COLORS[i % len(CHANNEL_COLORS)]
        label = f"CH-{i + 1}"
        t = threading.Thread(
            target=mode_auto_reply,
            args=(channel_id, label, lc, info["groq_api_key"], header_data, poll_interval, reply_delay, my_id),
            daemon=True,
            name=label,
        )
        threads.append(t)
        t.start()
        log_info(f"Thread started: {lc}[{label}]{R}  channel {BOLD}{channel_id}{R}")
        time.sleep(1)  # slight stagger so threads don't all poll at the exact same time

    try:
        while True:
            time.sleep(5)
    except KeyboardInterrupt:
        print(f"\n  {YELLOW}Stopped.{R}")
        sys.exit(0)


if __name__ == "__main__":
    main()
