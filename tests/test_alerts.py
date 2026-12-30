import io
import json
import urllib.error

from foumacro.alerts.alerts import Alerts
from foumacro.alerts.webhook import WebhookSender, check_url

from .fakes import LINK
from .test_config_and_privacy import HOOK


class Discord:
    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, request, timeout):
        self.requests.append(request)
        a = self.answers.pop(0) if self.answers else 204
        if a == 204:
            return io.BytesIO(b"")
        if isinstance(a, Exception):
            raise a
        raise urllib.error.HTTPError(request.full_url, a, "x", {}, io.BytesIO(b'{"retry_after": 0}'))


class Box:
    def __init__(self):
        self.out, self.how = [], []

    def put(self, payload, picture=None, priority=1, url=None, slot="", edit=False, anew=False):
        self.out.append((payload, picture))
        self.how.append((slot, edit, anew))

    @property
    def new(self):
        """What makes another message in the channel."""
        return [q for q, (_, edit, _) in zip(self.out, self.how) if not edit]

    def titles(self):
        return [p["embeds"][0]["title"] for p, _ in self.out]


def alerts(rig, on=True):
    r = rig()
    r.cfg.set("alerts.enabled", on)
    r.cfg.set("alerts.webhook", HOOK)
    r.cfg.set("server.link", LINK)
    box = Box()
    return r, Alerts(r.cfg, r.bus, box, r.clock, lambda: b"png"), box


def test_webhook_addresses():
    assert check_url(HOOK) == "" and check_url(HOOK.replace("discord.com", "ptb.discord.com")) == ""
    for bad in ("", "https://discord.com/api/webhooks/1/x", HOOK.replace("discord.com", "discord.com.evil.example"),
                HOOK.replace("https", "http"), HOOK + "/../../x", "https://evil.example/?" + HOOK):
        assert check_url(bad), bad


def test_nothing_is_sent_until_switched_on(rig):
    r, _, box = alerts(rig, on=False)
    r.bus.emit("biome", name="GLITCHED", wall=1, running=True)
    assert box.out == []
    r.cfg.set("alerts.enabled", True)
    r.bus.emit("biome", name="GLITCHED", wall=1, running=False)        # not while the macro is off
    assert box.out == []
    r.bus.emit("biome", name="GLITCHED", wall=1, running=True)
    assert len(box.out) == 1


def test_biome_rules(rig):
    r, _, box = alerts(rig)
    r.cfg.set("alerts.biomes", {"RAINY": "off", "HELL": "ids"})
    r.cfg.set("alerts.ping_ids", "111111111111111111, 222222222222222222 junk")
    for name in ("WINDY", "RAINY", "HELL", "DREAMSPACE"):
        r.bus.emit("biome", name=name, wall=1, running=True)
    windy, hell, dream = (p for p, _ in box.new)
    assert windy["content"] == "" and windy["allowed_mentions"] == {"parse": []}
    assert hell["content"] == "<@111111111111111111> <@222222222222222222>" and hell["allowed_mentions"]["parse"] == []
    assert dream["content"] == "@everyone"
    assert windy["flags"] == 1 << 12 and "flags" not in hell and "flags" not in dream          # only pings make a sound


def test_cooldown_per_biome(rig):
    r, _, box = alerts(rig)
    for name in ("WINDY", "WINDY", "SNOWY"):
        r.bus.emit("biome", name=name, wall=1, running=True)
    assert len(box.new) == 2
    r.clock.advance(61)
    r.bus.emit("biome", name="WINDY", wall=1, running=True)
    assert len(box.new) == 3


def test_a_biome_that_ends_changes_its_own_message(rig):
    r, _, box = alerts(rig)
    r.bus.emit("biome", name="STARFALL", wall=1, running=True)
    r.clock.advance(130)
    r.bus.emit("biome", name="NORMAL", wall=1, running=True)
    assert box.titles() == ["Starfall has started", "Starfall is over"] and box.how[1] == ("biome", True, False)
    assert "lasted 2 min 10 s" in box.out[1][0]["embeds"][0]["description"]
    assert [f["name"] for f in box.out[0][0]["embeds"][0]["fields"]] == ["Started", "Ends about"]


def test_a_merchant_and_a_disconnect_take_one_message_each(rig):
    r, _, box = alerts(rig)
    r.bus.emit("merchant", name="Mari", how="chat", running=True)
    r.bus.emit("bought", who="Mari", items=["Void Coin x1"])
    r.bus.emit("connection", what="lost", why="277")
    r.clock.advance(75)
    r.bus.emit("connection", what="back", why="277")
    assert len(box.new) == 2 and box.how[1] == ("merchant Mari", True, True) and box.how[3] == ("connection", True, True)
    assert "Away for 1 min 15 s" in box.out[3][0]["embeds"][0]["description"]


def test_small_news_comes_together(rig):
    r, _, box = alerts(rig)
    r.bus.emit("item", name="Strange Controller", outcome="used", how="Normal became Hell")
    for _ in range(3):
        r.bus.emit("recovery", what="started", title="Fishing", why="Flarg's shop was still open", fix="closed it")
    r.bus.emit("crafted", item="Warp Potion")
    r.bus.emit("scan", snap=None)
    assert box.out == []
    r.clock.advance(601)
    r.bus.emit("scan", snap=None)
    text = box.out[0][0]["embeds"][0]["description"]
    assert len(box.out) == 1 and text.count("\n") == 2 and "(3 times)" in text and "Normal became Hell" in text
    r.bus.emit("scan", snap=None)
    assert len(box.out) == 1
    r.cfg.set("alerts.bundle_min", 0)
    r.bus.emit("crafted", item="Heavenly Potion")
    assert len(box.out) == 2


def test_a_run_has_one_card_that_is_kept_up_to_date(rig):
    r, a, box = alerts(rig)
    a.status = lambda: [("Doing", "Fishing"), ("Fish", "12")]
    r.bus.emit("run", what="started")
    for _ in range(700):
        r.clock.advance(1)
        r.bus.emit("scan", snap=None)
    r.bus.emit("run", what="stopped", why="Stopped by you")
    assert len(box.new) == 1 and box.titles() == ["Run in progress"] * 3 + ["Run ended"]
    assert all(h == ("run", True, True) for h in box.how[1:])
    last = box.out[-1][0]["embeds"][0]
    assert "11 min" in last["description"] and [f["name"] for f in last["fields"]] == ["Fish"]
    for _ in range(400):
        r.clock.advance(1)
        r.bus.emit("scan", snap=None)
    assert len(box.out) == 4


def test_the_apps_own_card_has_its_numbers(tmp_path):
    from foumacro.app import App
    app = App(tmp_path)
    app.cfg.set("items.sc_br_enabled", True)
    app.bus.emit("run", what="started")
    app.stats.add("count", "Fish caught", 7)
    rows = dict(app.run_status())
    assert rows["Fish"].startswith("7 (") and "Strange Controller: ready" in rows["Biome items"] and rows["Biome"] == "Not known yet"


def test_server_link_only_when_asked_for(rig):
    r, _, box = alerts(rig)
    r.bus.emit("biome", name="WINDY", wall=1, running=True)
    assert "roblox.com" not in json.dumps(box.out[0][0])
    r.cfg.set("alerts.share_server_link", True)
    r.bus.emit("biome", name="SNOWY", wall=1, running=True)
    assert LINK in json.dumps(box.new[1][0])
    assert box.new[1][1] is None                    # and no picture unless switched on


def test_every_kind_of_event_has_a_message(rig):
    r, _, box = alerts(rig)
    r.cfg.set("alerts.events.run", True)
    r.cfg.set("alerts.events.items", True)
    r.cfg.set("alerts.screenshots", True)
    for kind, d in (("merchant", dict(name="Mari", how="chat", running=True)), ("bought", dict(who="Mari", items=["Void Coin x1"])),
                    ("crafted", dict(item="Warp Potion")), ("aura_clip", dict(name="Ruby", odds=350)), ("eden", dict(what="seen")),
                    ("quests", dict(text="Claimed: x")), ("connection", dict(what="lost", why="277")),
                    ("connection", dict(what="back", why="277")), ("recovery", dict(what="started", title="Fishing", why="The Inventory was still open", fix="closed what was open")),
                    ("recovery", dict(what="gave_up", title="Fishing")), ("run", dict(what="stopped", why="x")),
                    ("recovery", dict(what="broken", title="Fishing", why="x", more="y")), ("item", dict(name="Strange Controller", outcome="used", how="x"))):
        r.bus.emit(kind, **d)
    r.clock.advance(700)
    r.bus.emit("scan", snap=None)
    assert len(box.out) == 9 and len(box.new) == 7
    assert all(p["embeds"][0]["title"] for p, _ in box.out)
    assert sum(pic is not None for _, pic in box.out) == 3


def test_sender_retries_and_explains(rig):
    r = rig()
    r.cfg.set("alerts.webhook", HOOK)
    d = Discord(429, 204)
    assert WebhookSender(r.cfg, d, rest=lambda s: False).post({"content": "x"}) == (True, "Sent")
    assert len(d.requests) == 2 and all(q.full_url == HOOK for q in d.requests)
    d = Discord(404)
    ok, why = WebhookSender(r.cfg, d).post({"content": "x"})
    assert not ok and "deleted" in why and len(d.requests) == 1
    r.cfg.set("alerts.webhook", "https://evil.example")
    d = Discord()
    assert not WebhookSender(r.cfg, d).post({"content": "x"})[0] and d.requests == []


def test_background_sender_empties_its_queue(rig):
    r = rig()
    r.cfg.set("alerts.webhook", HOOK)
    d = Discord()
    s = WebhookSender(r.cfg, d, size=3)
    for i in range(5):
        s.put({"content": str(i)}, b"pic" if i == 4 else None)
    s.start()
    s.stop()
    assert len(d.requests) == 3                     # the oldest were dropped, not the newest
    assert b'"content": "4"' in d.requests[-1].data and b"pic" in d.requests[-1].data


def sender(rig, *answers, size=50):
    r, waits = rig(), []
    r.cfg.set("alerts.webhook", HOOK)
    d = Discord(*answers)
    return WebhookSender(r.cfg, d, size, rest=lambda s: waits.append(round(s, 1))), d, waits


def test_waits_double_while_discord_is_down_and_it_gives_up_in_the_end(rig):
    s, d, waits = sender(rig, *[500] * 9)
    ok, why = s.post({"content": "x"}, tries=6)
    assert not ok and "500" in why and len(d.requests) == 6 and waits == [1.5, 3, 6, 12, 24]
    s, d, waits = sender(rig, OSError("no network"), 204)
    assert s.post({"content": "x"})[0] and waits == [1.5]


def test_it_holds_back_when_discord_says_the_bucket_is_empty(rig):
    s, d, waits = sender(rig)

    class Answer(io.BytesIO):
        headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-After": "4.2"}
    s._open = lambda request, timeout: d.requests.append(request) or Answer(b"")
    assert s.post({"content": "1"})[0] and waits == []
    assert s.post({"content": "2"})[0] and 3.5 < waits[0] <= 4.2


def test_a_full_queue_drops_the_least_important_and_sends_the_most_important_first(rig):
    s, d, _ = sender(rig, size=3)
    for text, priority in (("report", 2), ("rare biome", 0), ("merchant", 1), ("windy", 1)):
        s.put({"content": text}, priority=priority)
    assert s.dropped == 1 and s.waiting == 3
    s.start()
    s.stop()
    assert [json.loads(q.data)["content"] for q in d.requests] == ["rare biome", "merchant", "windy"]


class Channel(Discord):
    """Answers like Discord does when it is asked for the message it made."""

    def __call__(self, request, timeout):
        super().__call__(request, timeout)
        return io.BytesIO(b'{"id": "%d"}' % (900 + len(self.requests)) if "wait=true" in request.full_url else b"{}")


def test_a_message_can_be_changed_later(rig):
    s, _, _ = sender(rig)
    d = s._open = Channel()
    s.start()

    def settle():
        import time
        end = time.time() + 3
        while (s.waiting or s._ids.get("a") is None) and time.time() < end:
            time.sleep(0.01)
        time.sleep(0.05)
    s.put({"content": "@everyone", "flags": 1}, slot="a")
    settle()
    s.put({"content": "", "flags": 1}, slot="a", edit=True)
    settle()
    s.put({"content": "x"}, slot="b", edit=True)                     # nothing to change, and not worth a new one
    s.put({"content": "y"}, slot="c", edit=True, anew=True)          # nothing to change, so it is sent
    settle()
    s.stop()
    assert [(q.get_method(), q.full_url) for q in d.requests] == [
        ("POST", HOOK + "?wait=true"), ("PATCH", HOOK + "/messages/901"), ("POST", HOOK + "?wait=true")]
    assert json.loads(d.requests[1].data) == {"content": ""} and s.sent == 2


def test_a_change_before_it_was_sent_still_pings(rig):
    s, d, _ = sender(rig)
    s.put({"content": "@everyone", "embeds": [1], "allowed_mentions": {"parse": ["everyone"]}}, slot="a")
    s.put({"content": "", "embeds": [2], "allowed_mentions": {"parse": []}}, slot="a", edit=True)
    s.start()
    s.stop()
    assert len(d.requests) == 1
    assert json.loads(d.requests[0].data) == {"content": "@everyone", "embeds": [2], "allowed_mentions": {"parse": ["everyone"]}}


def test_a_deleted_message_is_sent_again(rig):
    s, d, _ = sender(rig, 404, 204)
    s._ids["run"] = (HOOK, "77")
    s.put({"content": "x"}, slot="run", edit=True, anew=True)
    s.start()
    s.stop()
    assert [q.get_method() for q in d.requests] == ["PATCH", "POST"] and "run" not in s._ids


def test_no_secret_gets_into_the_log():
    from foumacro.core.logbuf import redact
    bot = "MTE4" + "a" * 22 + ".GabcdE." + "x" * 38
    for secret, text in ((HOOK.rsplit("/", 1)[1], f"post to {HOOK} failed"), (bot, f"with {bot} it"), ("abcdef123456", "Authorization: Bearer abcdef123456"),
                         ("hunter2hunter2", "X-FouMacro-Key: hunter2hunter2"), ("s3cr3ts3cr3t", "https://x.example/f?token=s3cr3ts3cr3t"),
                         ("0123456789abcdef", "share?code=0123456789abcdef&type=Server")):
        assert secret not in redact(text) and "hidden" in redact(text), text
    assert redact("Fishing: cast 12, key w held") == "Fishing: cast 12, key w held"
