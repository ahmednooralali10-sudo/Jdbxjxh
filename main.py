import asyncio
import os
import random
import sys
import threading
import time
from typing import Any, Dict, Optional

from cfonts import render
from flask import Flask, jsonify, request

import core
import bot_core
from bot_core import (
    TcPOnLine,
    TcPChaT,
    build_ob56_online_auth,
    create_auth_token_chat,
)

app = Flask(__name__)

DEFAULT_UID = "4555614387"
DEFAULT_PW = "S7LZFLTWZ3J7-S1X_TEAM"
DEFAULT_REGION = "ME"

_STATE_LOCK = threading.Lock()
_BOT_STATE: Dict[str, Any] = {
    "status": "starting",
    "attempt": 0,
    "uid": DEFAULT_UID,
    "region": DEFAULT_REGION,
    "account_name": None,
    "clan_id": None,
    "chat_server": None,
    "game_server": None,
    "last_error": None,
    "updated_at": None,
}
_BOT_STARTED = False
_BOT_LOOP: Optional[asyncio.AbstractEventLoop] = None
_CURRENT_TASK: Optional[asyncio.Task] = None


def _update_state(**kwargs: Any) -> None:
    with _STATE_LOCK:
        _BOT_STATE.update(kwargs)
        _BOT_STATE["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")


def get_random_color() -> str:
    colors = [
        "FF0000", "00FF00", "0000FF", "FFFF00",
        "FF00FF", "00FFFF", "FF66CC", "FFD700",
    ]
    return random.choice(colors)


def log(level: str, message: str) -> None:
    icons = {
        "INFO": ("\033[1;36m", "i"),
        "OK": ("\033[1;32m", "+"),
        "WAIT": ("\033[1;33m", "~"),
        "WARN": ("\033[1;33m", "!"),
        "ERROR": ("\033[1;31m", "x"),
        "BOT": ("\033[1;35m", "*"),
    }
    color, icon = icons.get(level, ("\033[1;37m", "-"))
    reset = "\033[0m"
    ts = time.strftime("%H:%M:%S")
    print(f"\033[1;90m[{ts}]{reset} {color}{icon} {level:<5}{reset} | {message}", flush=True)


def print_banner() -> None:
    _ = get_random_color()
    print(f"\033[1;35m{'=' * 60}\033[0m", flush=True)
    print(render("SHIHAB-TCP", colors=["red", "white"], align="center"), flush=True)
    print(f"\033[1;35m{'=' * 60}\033[0m", flush=True)


def print_box(title: str, lines: list, color: str = "\033[1;35m") -> None:
    width = 60
    reset = "\033[0m"
    print(f"\n{color}+{'-' * width}+{reset}", flush=True)
    print(f"{color}|{reset} {title.center(width - 1)}{color}|{reset}", flush=True)
    print(f"{color}+{'-' * width}+{reset}", flush=True)
    for line in lines:
        print(f"{color}|{reset} {line:<{width - 1}}{color}|{reset}", flush=True)
    print(f"{color}+{'-' * width}+{reset}", flush=True)


def print_line(title: str, value: str, icon: str = ">") -> None:
    print(f"  {icon} \033[1;36m{title:<14}\033[0m : \033[1;33m{value}\033[0m", flush=True)


async def MaiiiinE(uid: str = DEFAULT_UID, pw: str = DEFAULT_PW, region_pref: str = DEFAULT_REGION) -> None:
    print_banner()
    log("INFO", "Login process starting...")
    log("INFO", f"Target region: {region_pref}")
    _update_state(status="logging_in", uid=uid, region=region_pref, last_error=None)

    try:
        result = await core.do_login(uid, pw, region_pref)
    except Exception as e:
        log("ERROR", f"Login error: {e}")
        _update_state(status="login_error", last_error=str(e))
        return

    if not result:
        log("ERROR", "Login failed.")
        _update_state(status="login_failed", last_error="do_login returned empty result")
        await asyncio.sleep(10)
        return

    bot_core.bot_uid = result["bot_uid"]
    bot_core.ToKen = result["token"]
    bot_core.region = result["region"]

    key = result["key"]
    iv = result["iv"]
    timestamp = result["timestamp"]
    online_ip = result["online_ip"]
    online_port = result["online_port"]
    chat_ip = result["chat_ip"]
    chat_port = result["chat_port"]
    acc_name = result["account_name"]
    clan_id = result.get("clan_id")
    clan_data = result.get("clan_data")

    _update_state(
        status="connecting_tcp",
        account_name=acc_name,
        clan_id=clan_id,
        chat_server=f"{chat_ip}:{chat_port}",
        game_server=f"{online_ip}:{online_port}",
    )

    print_box("ACCOUNT INFORMATION", [
        f"UID          : {result['bot_uid']}",
        f"NAME         : {acc_name}",
        f"REGION       : {result['region']}",
        f"CLAN ID      : {clan_id or 'None'}",
        f"CHAT SERVER  : {chat_ip}:{chat_port}",
        f"GAME SERVER  : {online_ip}:{online_port}",
    ], "\033[1;32m")

    chat_auth = create_auth_token_chat(
        int(result["bot_uid"]), result["token"],
        int(timestamp), key, iv,
    )
    online_auth, _ = build_ob56_online_auth(
        int(result["bot_uid"]), result["token"],
        int(timestamp), key, iv,
    )

    ready_event = asyncio.Event()
    t1 = asyncio.create_task(
        TcPChaT(
            chat_ip, chat_port, chat_auth, key, iv,
            ready_event, result["region"],
            clan_id=clan_id,
            clan_data=clan_data,
        )
    )

    await ready_event.wait()
    log("OK", "Chat server connected.")
    await asyncio.sleep(1)

    t2 = asyncio.create_task(
        TcPOnLine(online_ip, online_port, key, iv, online_auth)
    )

    _update_state(status="connected")
    print_line("Region", str(result["region"]))
    print_line("Bot UID", str(result["bot_uid"]))
    print_line("Name", str(acc_name))

    await asyncio.gather(t1, t2)


async def _session_runner() -> None:
    global _CURRENT_TASK
    attempt = 0
    while True:
        attempt += 1
        _update_state(attempt=attempt, status="starting")
        log("BOT", f"Session #{attempt} starting")
        try:
            task = asyncio.create_task(MaiiiinE(DEFAULT_UID, DEFAULT_PW, DEFAULT_REGION))
            _CURRENT_TASK = task
            await asyncio.wait_for(task, timeout=7 * 60 * 60)
        except asyncio.CancelledError:
            log("WARN", "Current session restarted by request.")
        except asyncio.TimeoutError:
            log("WARN", "Session timed out. Restarting...")
            _update_state(status="restarting", last_error="session timeout")
            await asyncio.sleep(3)
        except Exception as e:
            log("ERROR", f"Session error: {e}")
            _update_state(status="error", last_error=str(e))
            await asyncio.sleep(5)


def _worker_thread_entry() -> None:
    global _BOT_LOOP
    loop = asyncio.new_event_loop()
    _BOT_LOOP = loop
    asyncio.set_event_loop(loop)
    loop.run_until_complete(_session_runner())


def ensure_bot_started() -> None:
    global _BOT_STARTED
    with _STATE_LOCK:
        if _BOT_STARTED:
            return
        _BOT_STARTED = True
    th = threading.Thread(target=_worker_thread_entry, daemon=True)
    th.start()


ensure_bot_started()


@app.route("/", methods=["GET"])
@app.route("/health", methods=["GET"])
def health():
    with _STATE_LOCK:
        snap = dict(_BOT_STATE)
    return jsonify({"ok": True, "service": "render-web", "bot": snap}), 200


@app.route("/session/restart", methods=["POST"])
def restart_session():
    global DEFAULT_UID, DEFAULT_PW, DEFAULT_REGION
    body = request.get_json(silent=True) or {}
    uid = str(body.get("uid") or DEFAULT_UID).strip()
    pw = str(body.get("password") or body.get("pw") or DEFAULT_PW).strip()
    region_pref = str(body.get("region") or DEFAULT_REGION).strip().upper()

    DEFAULT_UID, DEFAULT_PW, DEFAULT_REGION = uid, pw, region_pref
    _update_state(uid=uid, region=region_pref, status="restarting")

    if _BOT_LOOP and _CURRENT_TASK and not _CURRENT_TASK.done():
        _BOT_LOOP.call_soon_threadsafe(_CURRENT_TASK.cancel)

    return jsonify({"ok": True, "message": "Restart requested", "uid": uid, "region": region_pref}), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port, threaded=True)