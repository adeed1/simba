"""Telegram: the same commands from your phone, without keyboard, mouse or PowerShell."""
from simba.core import brains, commands
from simba.core.telegram import Telegram


class Phone:
    def start_phone_parts(self):
        self.telegram, self.telegram_key = None, None

    def apply_telegram(self):
        s = self.settings
        key = (s["tg_on"], s["tg_token"], s["tg_user"])
        if key == self.telegram_key:
            return
        self.telegram_key = key
        if self.telegram:
            self.telegram.stop()
            self.telegram = None
        if s["tg_on"] and s["tg_token"]:
            self.telegram = Telegram(s["tg_token"], s["tg_user"], self._from_phone([]))

    def _from_phone(self, history):
        def handle(text, confirm):
            def careful(name, args):
                return name != "run PowerShell" and confirm(name, args)
            step = commands.parse(text.lstrip("/"))
            settings = dict(self.settings, remote=True)
            reply = commands.run(step, careful, remote=True, cfg=settings) if step is not None else None
            if reply is None:
                if not brains.usable(settings):
                    return "I don't know that command. Send help."
                history.append({"role": "user", "content": text})
                reply = brains.ask(settings, list(history), careful)
                history.append({"role": "assistant", "content": reply})
                del history[:-12]
            return str(reply)
        return handle
