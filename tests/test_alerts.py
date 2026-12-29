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
        self.out = []

    def put(self, payload, picture=None, priority=1):
        self.out.append((payload, picture))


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
    windy, hell, dream = (p for p, _ in box.out)
    assert windy["content"] == "" and windy["allowed_mentions"] == {"parse": []}
    assert hell["content"] == "<@111111111111111111> <@222222222222222222>" and hell["allowed_mentions"]["parse"] == []
    assert dream["content"] == "@everyone"


def test_cooldown_per_biome(rig):
    r, _, box = alerts(rig)
    for name in ("WINDY", "WINDY", "SNOWY"):
        r.bus.emit("biome", name=name, wall=1, running=True)
    assert len(box.out) == 2
    r.clock.advance(61)
    r.bus.emit("biome", name="WINDY", wall=1, running=True)
    assert len(box.out) == 3


def test_server_link_only_when_asked_for(rig):
    r, _, box = alerts(rig)
    r.bus.emit("biome", name="WINDY", wall=1, running=True)
    assert "roblox.com" not in json.dumps(box.out[0][0])
    r.cfg.set("alerts.share_server_link", True)
    r.bus.emit("biome", name="SNOWY", wall=1, running=True)
    assert LINK in json.dumps(box.out[1][0])
    assert box.out[1][1] is None                    # and no picture unless switched on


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
    assert len(box.out) == 13
    assert all(p["embeds"][0]["title"] for p, _ in box.out)
    assert sum(pic is not None for _, pic in box.out) == 4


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


def test_no_secret_gets_into_the_log():
    from foumacro.core.logbuf import redact
    bot = "MTE4" + "a" * 22 + ".GabcdE." + "x" * 38
    for secret, text in ((HOOK.rsplit("/", 1)[1], f"post to {HOOK} failed"), (bot, f"with {bot} it"), ("abcdef123456", "Authorization: Bearer abcdef123456"),
                         ("hunter2hunter2", "X-FouMacro-Key: hunter2hunter2"), ("s3cr3ts3cr3t", "https://x.example/f?token=s3cr3ts3cr3t"),
                         ("0123456789abcdef", "share?code=0123456789abcdef&type=Server")):
        assert secret not in redact(text) and "hidden" in redact(text), text
    assert redact("Fishing: cast 12, key w held") == "Fishing: cast 12, key w held"
