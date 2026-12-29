"""Native form lifecycle. No JSON UI, client assets, or appearance previews.

Only observe outgoing forms while one of our menus is active. A foreign form
cancels our pending transition. All sends and callbacks run on the server thread;
the packet observer uses the separate thread-safe, read-only handoff latch.
"""
from __future__ import annotations
from .form_guard import FormHandoff


class NativeForms:
    def __init__(self, plugin):
        self.p = plugin
        self.form_handoff = FormHandoff()
        self.tokens = {}
        self.jobs = {}
        self.invoking = set()

    def invalidate(self, player):
        who = self.p._who(player)
        job = self.jobs.pop(who, None)
        if job:
            job.cancel()
        self.tokens.pop(who, None)
        self.form_handoff.forget(who)

    def _current(self, player, token):
        who = self.p._who(player)
        if self.form_handoff.interrupted(who):
            self.invalidate(player)
            return False
        return bool(self.p._running and self.p._ready and self.tokens.get(who) is token)

    def send(self, player, form):
        from endstone.form import ModalForm
        p, who = self.p, self.p._who(player)
        if not p._running or not p._ready:
            return
        # While inside an old callback, do not reclaim a foreign form's screen.
        if who in self.invoking and self.form_handoff.interrupted(who):
            self.invalidate(player)
            return
        token = object()
        self.tokens[who] = token
        self.form_handoff.watch(who)
        old = self.jobs.pop(who, None)
        if old:
            old.cancel()
        on_submit, on_close = form.on_submit, form.on_close

        def call(current, callback, *args):
            if p._who(current) != who or not self._current(current, token):
                return
            self.tokens.pop(who, None)  # callbacks are one-use
            self.invoking.add(who)
            try:
                if callback is not None:
                    callback(current, *args)
            except Exception as exc:
                # No skin payloads or secrets are logged here.
                self.invalidate(current)
                p.logger.error('Native cape menu callback failed: ' + type(exc).__name__)
                p._tell(current, 'The menu action failed. No automatic menu retry was started. Open /capes again.')
            finally:
                self.invoking.discard(who)
                if who not in self.tokens and who not in self.jobs:
                    self.form_handoff.forget(who)

        form.on_submit = lambda current, value: call(current, on_submit, value)
        form.on_close = lambda current: call(current, on_close)

        def display(current):
            if not self._current(current, token):
                return
            kind = 'custom_form' if isinstance(form, ModalForm) else 'form'
            if not self.form_handoff.expect(who, kind, form.title):
                self.invalidate(current)
                return
            try:
                current.send_form(form)
            except Exception as exc:
                self.invalidate(current)
                p.logger.error('Native cape form send failed: ' + type(exc).__name__)
                p._tell(current, 'Could not open the cape menu. Close other screens and run /capes again.')

        if who in self.invoking:
            # Let Bedrock/Endstone finish consuming the previous native response.
            def later():
                self.jobs.pop(who, None)
                current = p._online().get(who)
                if current:
                    display(current)
                else:
                    self.tokens.pop(who, None)
                    self.form_handoff.forget(who)
            self.jobs[who] = p.server.scheduler.run_task(p, later, delay=2)
        else:
            display(player)

    def tick(self):
        interrupted = self.form_handoff.interrupted_players()
        if not interrupted:
            return
        online = self.p._online()
        for who in interrupted:
            current = online.get(who)
            if current:
                self.invalidate(current)
            else:
                job = self.jobs.pop(who, None)
                if job:
                    job.cancel()
                self.tokens.pop(who, None)
                self.form_handoff.forget(who)

    def stop(self):
        for job in self.jobs.values():
            job.cancel()
        self.jobs.clear()
        self.tokens.clear()
        self.invoking.clear()
        self.form_handoff.clear()
