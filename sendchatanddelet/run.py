import json
import sys
import random
import time
import socket
from datetime import datetime
from http.client import HTTPSConnection, HTTPException

INFO_FILE = "../.env"
DISCORD_HOST = "discord.com"

# ── ANSI Colors ────────────────────────────────────────────────────────────────
R      = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
CYAN   = "\033[96m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
GRAY   = "\033[90m"
WHITE  = "\033[97m"

def ts():
    return f"{GRAY}{datetime.now().strftime('%H:%M:%S')}{R}"

def log_info(msg):  print(f"  {ts()}  {CYAN}ℹ{R}  {msg}")
def log_ok(msg):    print(f"  {ts()}  {GREEN}✔{R}  {msg}")
def log_warn(msg):  print(f"  {ts()}  {YELLOW}⚠{R}  {msg}")
def log_error(msg): print(f"  {ts()}  {RED}✖{R}  {msg}")
def log_send(msg):  print(f"  {ts()}  {CYAN}➤{R}  {msg}")
def log_del(msg):   print(f"  {ts()}  {RED}🗑{R}  {msg}")

# ── Pesan acak ─────────────────────────────────────────────────────────────────
RANDOM_MESSAGES = [
    ".",
]


def read_config():
    try:
        config = {}
        with open(INFO_FILE, "r") as f:
            for line in f:
                line = line.strip()
                if line and "=" in line:
                    k, _, v = line.partition("=")
                    config[k.strip()] = v.strip()
        raw_ids = config.get("CHANNEL_IDS", "")
        channel_ids = [c.strip() for c in raw_ids.split(",") if c.strip()]
        return {
            "token": config.get("TOKEN", ""),
            "channel_ids": channel_ids,
        }
    except FileNotFoundError:
        log_error("File .env tidak ditemukan — pastikan folder ini di dalam discordai/sendchatanddelet/")
        sys.exit(1)


def get_connection():
    return HTTPSConnection(DISCORD_HOST, 443, timeout=15)


def send_message(channel_id, content, header_data):
    """Kirim pesan ke channel, return message_id jika berhasil."""
    for attempt in range(1, 5):
        try:
            payload = json.dumps({"content": content})
            conn = get_connection()
            conn.request("POST", f"/api/v9/channels/{channel_id}/messages", payload, header_data)
            resp = conn.getresponse()
            result = json.loads(resp.read().decode())
            conn.close()
            if 199 < resp.status < 300:
                return result.get("id")
            if isinstance(result, dict) and result.get("retry_after"):
                wait = float(result["retry_after"]) + 1
                log_warn(f"Rate limit Discord — tunggu {wait:.1f}s")
                time.sleep(wait)
                continue
            log_error(f"Gagal kirim (status {resp.status}): {result}")
            return None
        except (socket.timeout, socket.error, HTTPException, OSError) as e:
            log_warn(f"Koneksi error kirim (attempt {attempt}): {e}")
        except Exception as e:
            log_warn(f"Error kirim (attempt {attempt}): {e}")
        time.sleep(5 * attempt)
    return None


def delete_message(channel_id, message_id, header_data):
    """Hapus pesan berdasarkan message_id."""
    for attempt in range(1, 5):
        try:
            conn = get_connection()
            conn.request("DELETE", f"/api/v9/channels/{channel_id}/messages/{message_id}", None, header_data)
            resp = conn.getresponse()
            resp.read()
            conn.close()
            if resp.status in (204, 404):
                return True
            if resp.status == 429:
                log_warn(f"Rate limit saat hapus — tunggu 5s")
                time.sleep(5)
                continue
            log_error(f"Gagal hapus pesan (status {resp.status})")
            return False
        except (socket.timeout, socket.error, HTTPException, OSError) as e:
            log_warn(f"Koneksi error hapus (attempt {attempt}): {e}")
        except Exception as e:
            log_warn(f"Error hapus (attempt {attempt}): {e}")
        time.sleep(5 * attempt)
    return False


def main():
    print(f"\n  {BOLD}{CYAN}╔══════════════════════════════════════════════════╗{R}")
    print(f"  {BOLD}{CYAN}║   Send & Delete  ·  Auto Kirim & Hapus Pesan    ║{R}")
    print(f"  {BOLD}{CYAN}╚══════════════════════════════════════════════════╝{R}\n")

    config = read_config()
    if not config["token"] or not config["channel_ids"]:
        log_error("Token atau channel ID kosong — cek file .env")
        sys.exit(1)

    header_data = {
        "content-type": "application/json",
        "authorization": config["token"],
        "host": DISCORD_HOST,
    }

    channels = config["channel_ids"]

    print(f"  {GRAY}Channel aktif: {', '.join(channels)}{R}\n")

    try:
        send_interval = float(input(f"  {WHITE}Interval kirim pesan (detik){R}  : "))
    except ValueError:
        log_error("Input harus angka.")
        sys.exit(1)

    print()
    log_ok(f"Mulai — kirim setiap {BOLD}{send_interval}s{R}, langsung hapus setelah kirim")
    print(f"  {GRAY}Tekan Ctrl+C untuk berhenti{R}\n")

    channel_id = channels[0]  # pakai channel pertama
    sent_count = 0
    deleted_count = 0

    while True:
        try:
            msg_text = random.choice(RANDOM_MESSAGES)
            log_send(f"Kirim  →  {BOLD}{msg_text}{R}")
            message_id = send_message(channel_id, msg_text, header_data)

            if message_id:
                sent_count += 1
                ok = delete_message(channel_id, message_id, header_data)
                if ok:
                    deleted_count += 1
                    log_del(f"Hapus  ✔  {BOLD}{msg_text}{R}  {GRAY}(sent={sent_count} del={deleted_count}){R}")
                else:
                    log_warn(f"Gagal hapus pesan id={message_id}")
            else:
                log_warn("Pesan gagal terkirim — skip hapus")

            time.sleep(send_interval)

        except KeyboardInterrupt:
            print(f"\n\n  {YELLOW}Dihentikan.{R}  Terkirim: {BOLD}{sent_count}{R}  Terhapus: {BOLD}{deleted_count}{R}\n")
            sys.exit(0)
        except Exception as e:
            log_error(f"Error tak terduga: {e} — lanjut dalam 10s")
            time.sleep(10)


if __name__ == "__main__":
    main()
