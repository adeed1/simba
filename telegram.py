"""Talk to Simba from Telegram. Only your own user ID is obeyed."""
import json, queue, threading, urllib.parse, urllib.request

class Telegram:
    def __init__(self, token, owner, handle, api="https://api.telegram.org"):
        """handle(text, confirm) returns the reply."""
        self.base = f"{api}/bot{token}/"
        self.owner, self.handle = str(owner).strip(), handle
        self.stopped = threading.Event()
        self.answers, self.jobs = queue.Queue(), queue.Queue()
        self.waiting = False
        self.error = ""
        threading.Thread(target=self._poll, daemon=True).start()
        threading.Thread(target=self._work, daemon=True).start()

    def call(self, method, **params):
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(self.base + method, data=data, timeout=60) as r:
            return json.load(r)["result"]

    def send(self, chat, text):
        self.call("sendMessage", chat_id=chat, text=text[:4000] or "Done.")

    def stop(self):
        self.stopped.set()

    def _poll(self):
        offset = -1     # skip anything sent while Simba was closed
        first = True
        while not self.stopped.is_set():
            try:
                updates = self.call("getUpdates", offset=offset, timeout=0 if first else 30)
                for u in updates:
                    offset = u["update_id"] + 1
                    if not first and not self.stopped.is_set():
                        self.receive(u.get("message") or {})
                first, self.error = False, ""
            except Exception as e:
                self.error = type(e).__name__   # never include the address: it holds the token
                self.stopped.wait(10)

    def receive(self, m):
        chat, user = m.get("chat", {}), str(m.get("from", {}).get("id", ""))
        text = m.get("text", "").strip()
        if chat.get("type") != "private" or not text:
            return
        if not self.owner:
            self.send(chat["id"], f"Your user ID is {user}. Put it in Simba: Settings, Telegram.")
        elif user != self.owner:
            return
        elif self.waiting:
            self.answers.put(text)
        else:
            self.jobs.put((chat["id"], text))

    def _work(self):
        while not self.stopped.is_set():
            try:
                chat, text = self.jobs.get(timeout=1)
            except queue.Empty:
                continue
            def confirm(name, args):
                while not self.answers.empty():
                    self.answers.get_nowait()
                self.waiting = True
                try:
                    detail = ", ".join(f"{v}" for v in args.values())
                    self.send(chat, f"Are you sure? {name.replace('_', ' ')} {detail}\nReply yes or no.")
                    return self.answers.get(timeout=90).strip().lower() in ("yes", "y")
                except queue.Empty:
                    return False
                finally:
                    self.waiting = False
            try:
                self.send(chat, self.handle(text, confirm))
            except Exception as e:
                self.error = type(e).__name__
