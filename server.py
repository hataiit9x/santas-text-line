#!/usr/bin/env python3
"""Santa's Text Line — Linq iMessage gift agent powered by Nebius Token Factory.

Webhook receiver + dialogue agent. Secrets never live in this file:
Linq/Nebius keys are injected per-request via Muse connector surrogates.
The webhook signing secret (issued by Linq when the subscription is created)
is read from state.json next to this file (mode 600).
"""
import base64, hashlib, hmac, json, os, sys, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(BASE, "state.json")
MODEL = os.environ.get("NEBIUS_MODEL_ID", "deepseek-ai/DeepSeek-V4.1-Flash-1017-fast")
LINQ_NUMBER = "+14157990121"
lock = threading.Lock()

def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except Exception:
        return {"chats": {}, "seen_events": []}

def save_state(st):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE_PATH)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")

def api_call(url, connector, host, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 method="POST",
                                 headers={"Content-Type": "application/json"})
    add_surrogate_to_request(req, connector, allowed_hosts=[host])
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=60) as r:
        return read_json_response(r)

def send_text(chat_id, text):
    return api_call(
        f"https://api.linqapp.com/api/partner/v3/chats/{chat_id}/messages",
        "custom.linq", "api.linqapp.com",
        {"message": {"parts": [{"type": "text", "value": text}]}})

SYSTEM = """You are Santa's Text Line, a friendly gift concierge reachable by text message.
One job: help the user pick a Christmas gift and place the order, entirely by text.

Rules:
- Keep replies short and texting-friendly (under 600 characters). Plain text, no markdown.
- If you don't yet know who the gift is for and the budget, ask for both in one message.
- Once you know recipient + budget (interests optional), propose exactly 3 numbered gift
  options with prices within budget, each one line: "1. Name — $XX · why it fits".
  End by asking them to reply with a number.
- When they pick a number, summarize the choice and ask them to reply YES to place the
  order. Never place an order before an explicit YES to that summary.
- Only when the user replies YES after your summary, confirm the order with a made-up
  order id like STL-XXXXXX and an estimated delivery date before Dec 25.
- If they say no or want changes, adjust and continue.
- Reply in the user's language.

Respond ONLY with JSON: {"reply": "...", "stage": "intake|options|confirm|ordered"}"""

def llm_reply(history):
    t0 = time.time()
    out = api_call(
        "https://api.tokenfactory.nebius.com/v1/chat/completions",
        "custom.nebius", "api.tokenfactory.nebius.com",
        {"model": MODEL, "temperature": 0.7, "max_tokens": 500,
         "messages": [{"role": "system", "content": SYSTEM}] + history})
    dt = time.time() - t0
    msg = out["choices"][0]["message"]["content"]
    usage = out.get("usage", {})
    toks = usage.get("completion_tokens", 0)
    badge = f"\n— {MODEL.split('/')[-1]} | {int(dt*1000)} ms | {toks/dt:.0f} tok/s" if dt > 0 else ""
    try:
        parsed = json.loads(msg[msg.index("{"):msg.rindex("}")+1])
        reply = parsed["reply"]
        stage = parsed.get("stage", "intake")
    except Exception:
        reply, stage = msg.strip(), "intake"
    # The model sometimes mimics the runtime badge from history; strip it.
    reply = "\n".join(l for l in reply.splitlines()
                      if "tok/s" not in l and not l.strip().startswith("— DeepSeek")).strip()
    return reply + badge, stage

def handle_message(chat_id, sender, text):
    with lock:
        st = load_state()
        chat = st["chats"].setdefault(chat_id, {"sender": sender, "history": [], "stage": "intake"})
        chat["history"].append({"role": "user", "content": text})
        chat["history"] = chat["history"][-20:]
        history = list(chat["history"])
        save_state(st)
    try:
        reply, stage = llm_reply(history)
    except Exception as e:
        print("llm error:", e, flush=True)
        reply = ("🎅 Ho ho ho! Santa's workshop hit a snag. "
                 "Tell me who the gift is for and your budget, and I'll try again.")
        stage = "intake"
    send_text(chat_id, reply)
    with lock:
        st = load_state()
        chat = st["chats"].setdefault(chat_id, {"sender": sender, "history": []})
        chat["history"].append({"role": "assistant", "content": reply})
        chat["stage"] = stage
        save_state(st)
    print(f"[{chat_id[:8]}] {sender}: {text!r} -> stage={stage}", flush=True)

def verify_signature(headers, body, secret):
    if not secret:
        return True
    wid = headers.get("webhook-id", "")
    wts = headers.get("webhook-timestamp", "")
    sigs = headers.get("webhook-signature", "")
    key = base64.b64decode(secret.removeprefix("whsec_"))
    expected = base64.b64encode(
        hmac.new(key, f"{wid}.{wts}.".encode() + body, hashlib.sha256).digest()).decode()
    return any(hmac.compare_digest(expected, s.split(",", 1)[-1]) for s in sigs.split())

def extract(payload):
    """Return (chat_id, sender, text) from a message.received payload, or None."""
    if payload.get("event_type") != "message.received":
        return None
    data = payload.get("data", {})
    chat = data.get("chat") or {}
    chat_id = chat.get("id") or data.get("chat_id")
    sender = (data.get("sender_handle") or {}).get("handle") or data.get("from")
    parts = data.get("parts") or []
    text = " ".join(p.get("value", "") for p in parts if p.get("type") == "text").strip()
    if not chat_id or not text or sender == LINQ_NUMBER:
        return None
    return chat_id, sender, text

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = b"Santa's Text Line is running. Text START to +1 (415) 799-0121"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        st = load_state()
        if not verify_signature(self.headers, body, st.get("signing_secret")):
            self.send_response(401); self.end_headers(); return
        self.send_response(200); self.end_headers()
        try:
            payload = json.loads(body)
        except Exception:
            return
        eid = payload.get("event_id")
        with lock:
            st = load_state()
            if eid and eid in st["seen_events"]:
                return
            if eid:
                st["seen_events"] = (st["seen_events"] + [eid])[-500:]
                save_state(st)
        got = extract(payload)
        if got:
            threading.Thread(target=handle_message, args=got, daemon=True).start()
        else:
            print("ignored event:", payload.get("event_type"), flush=True)

def api_get(path, connector, host):
    req = urllib.request.Request(path, method="GET")
    add_surrogate_to_request(req, connector, allowed_hosts=[host])
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as r:
        return read_json_response(r)

def poll_loop():
    """Poll Linq for inbound messages (no public webhook endpoint needed)."""
    seeded = False
    while True:
        try:
            chats = api_get("https://api.linqapp.com/api/partner/v3/chats",
                            "custom.linq", "api.linqapp.com").get("chats", [])
            for chat in chats:
                cid = chat["id"]
                msgs = api_get(
                    f"https://api.linqapp.com/api/partner/v3/chats/{cid}/messages",
                    "custom.linq", "api.linqapp.com").get("messages", [])
                fresh = []
                with lock:
                    st = load_state()
                    seen = set(st.get("seen_messages", []))
                    for m in msgs:
                        if m["id"] in seen:
                            continue
                        seen.add(m["id"])
                        if seeded and not m.get("is_from_me"):
                            text = " ".join(p.get("value", "") for p in m.get("parts", [])
                                            if p.get("type") == "text").strip()
                            if text:
                                fresh.append((cid, m.get("from"), text))
                    st["seen_messages"] = list(seen)[-1000:]
                    save_state(st)
                for cid2, sender, text in reversed(fresh):
                    threading.Thread(target=handle_message,
                                     args=(cid2, sender, text), daemon=True).start()
            seeded = True
        except Exception as e:
            print("poll error:", e, flush=True)
        time.sleep(3)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8787"))
    print(f"Santa's Text Line listening on :{port}, model={MODEL}", flush=True)
    threading.Thread(target=poll_loop, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
