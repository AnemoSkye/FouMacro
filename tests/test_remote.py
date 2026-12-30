"""Tests for the pure-Python QR encoder and local remote-control server."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from foumacro.core.clock import Clock
from foumacro.core.config import Config
from foumacro.core.cooldowns import CooldownManager
from foumacro.core.events import EventBus
from foumacro.core.state import State
from foumacro.core.world import World
from foumacro.remote.qr import encode_qr
from foumacro.remote.server import RemoteServer
from foumacro.vision.robloxlog import parse


class _FakeQueue:
    active = None

    def waiting(self):
        return []


class _FakeMachine:
    active = False
    why = ""


class _FakeEngine:
    def __init__(self):
        self.world = World()
        self.state = State.IDLE
        self.machine = _FakeMachine()
        self.queue = _FakeQueue()
        self.started_at = 0.0
        self.phase = ""
        self.step_name = ""


class _FakeApp:
    def __init__(self, tmp_path):
        self.cfg = Config(tmp_path)
        self.clock = Clock()
        self.bus = EventBus()
        self.engine = _FakeEngine()
        self.cooldowns = CooldownManager(self.clock)
        self.stats = None
        self.windows = None
        self.detector = None
        self.actions = []

    def start(self):
        self.actions.append("start")
        self.engine.state = State.RUNNING
        self.engine.machine.active = True
        return True

    def stop(self):
        self.actions.append("stop")
        self.engine.state = State.PAUSED
        return True

    def resume(self):
        self.actions.append("resume")
        self.engine.state = State.RUNNING
        return True

    def terminate(self):
        self.actions.append("terminate")
        self.engine.state = State.IDLE
        self.engine.machine.active = False


def _req(url: str, method: str = "GET", body: dict | None = None, token: str = "") -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_qr_encoder_basic_and_pairing_uri():
    from foumacro.remote.qr import _VERSIONS_M, _build_base_matrix

    for text in (
        "foumacro://pair?host=192.168.1.42&port=8765&code=ABCD1234",
        "foumacro://pair?host=192.168.100.254&port=48765&code=0123456789ABCDEF",
        "foumacro://pair?url=https%3A%2F%2Fsleep-democrat-writings.trycloudflare.com&local=http%3A%2F%2F192.168.100.98%3A8765&code=E6F20E65",
        "hello",
    ):
        m = encode_qr(text)
        n = len(m)
        assert n >= 21 and (n - 17) % 4 == 0
        assert all(len(row) == n for row in m)
        # Top-left finder corners and center
        assert m[0][0] and m[0][6] and m[6][0] and m[6][6] and m[3][3]
        assert not m[1][1] and not m[5][5]
        # Deterministic
        assert m == encode_qr(text)

    # Ensure every version 1..10 has the exact ISO 18004 data+EC capacity
    # (catches dropped alignment patterns on row 6 / col 6 for versions 7..10).
    for v, (total_cw, *_) in _VERSIONS_M.items():
        mat, func = _build_base_matrix(v)
        size = len(mat)
        free = sum(1 for r in range(size) for c in range(size) if not func[r][c])
        expected_rem = 0 if v == 1 or v >= 7 else 7
        assert free - total_cw * 8 == expected_rem, f"v={v}: free={free}, needed={total_cw * 8}"


def test_robloxlog_parses_time_of_day():
    line = (
        '[BloxstrapRPC] {"command":"SetRichPresence","data":'
        '{"largeImage":{"hoverText":"STARFALL"},'
        '"smallImage":{"hoverText":"Nighttime"},'
        '"state":"Equipped \\"Genesis\\""}}'
    )
    events = parse(line)
    assert {"kind": "biome", "name": "STARFALL"} in events
    assert {"kind": "time", "name": "Nighttime"} in events
    assert {"kind": "aura", "name": "Genesis"} in events


def test_remote_server_pair_status_settings_action_unpair(tmp_path):
    app = _FakeApp(tmp_path)
    app.engine.world.set_biome("STARFALL", app.clock.now(), app.clock.wall())
    app.engine.world.set_time("Nighttime", app.clock.now())
    app.engine.world.aura = "Genesis"

    srv = RemoteServer(app, host="127.0.0.1")
    assert srv.start(port=0, enable_tunnel=False)
    base = f"http://127.0.0.1:{srv.port}"
    try:
        # /ping is public
        code, data = _req(f"{base}/ping")
        assert code == 200 and data["ok"] is True

        # /status requires auth
        code, _ = _req(f"{base}/status")
        assert code == 401

        # pairing_uri supports tunnel, custom, and lan modes
        app.cfg.set("remote.mode", "lan")
        lan_uri, pair_code, _ = srv.pairing_uri()
        assert lan_uri.startswith("foumacro://pair?url=") and pair_code in lan_uri

        app.cfg.set("remote.mode", "custom")
        app.cfg.set("remote.custom_url", "https://my-pc.example.com/")
        cust_uri, _, _ = srv.pairing_uri()
        assert "https%3A%2F%2Fmy-pc.example.com" in cust_uri and "local=" in cust_uri

        app.cfg.set("remote.mode", "tunnel")
        assert srv.pairing_uri()[0] == ""
        srv.tunnel.public_url = "https://abc-xyz.trycloudflare.com"
        tun_uri, _, _ = srv.pairing_uri()
        assert "https%3A%2F%2Fabc-xyz.trycloudflare.com" in tun_uri and "local=" in tun_uri
        srv.tunnel.public_url = ""
        app.cfg.set("remote.mode", "lan")

        # /pair works once and rejects reuse
        code, pdata = _req(f"{base}/pair", "POST", {"code": pair_code, "name": "Test Phone"})
        assert code == 200 and pdata["token"]
        token = pdata["token"]

        code, _ = _req(f"{base}/pair", "POST", {"code": pair_code, "name": "Replay"})
        assert code == 401

        # /status returns biome, game_time, weather_history
        code, st = _req(f"{base}/status", token=token)
        assert code == 200
        assert st["biome"] == "STARFALL"
        assert st["biome_pretty"] == "Starfall"
        assert st["game_time"] == "Nighttime"
        assert st["aura"] == "Genesis"
        assert len(st["weather_history"]) == 1

        # /settings GET and POST allowlist
        code, sdata = _req(f"{base}/settings", token=token)
        assert code == 200 and "anti_afk.enabled" in sdata["values"]
        assert "alerts.webhook" not in sdata["values"]
        assert "remote.devices" not in sdata["values"]

        code, sdata = _req(f"{base}/settings", "POST", {"preset": "Fishing"}, token=token)
        assert code == 200 and sdata["values"]["fishing.enabled"] is True
        assert sdata["active_preset"] == "Fishing"

        code, _ = _req(f"{base}/settings", "POST", {"updates": {"alerts.webhook": "https://bad"}}, token=token)
        assert code == 400

        # /action
        code, act = _req(f"{base}/action", "POST", {"action": "start"}, token=token)
        assert code == 200 and act["ok"] is True and act["state"] == "running"
        assert app.actions == ["start"]

        # /unpair revokes token
        code, _ = _req(f"{base}/unpair", "POST", {}, token=token)
        assert code == 200
        code, _ = _req(f"{base}/status", token=token)
        assert code == 401

        # /pair rate limiting (5 failed attempts -> 6th returns 429)
        srv.new_pairing_code()
        for _ in range(4):  # 1 failure already recorded by replay above
            code, _ = _req(f"{base}/pair", "POST", {"code": "BADCODE", "name": "Attacker"})
            assert code == 401
        code, _ = _req(f"{base}/pair", "POST", {"code": "BADCODE", "name": "Attacker"})
        assert code == 429
    finally:
        srv.stop()


def test_parse_game_time_and_world_reset():
    from foumacro.vision.detector import parse_game_time

    p = parse_game_time("07:04")
    assert p == {"clock": "07:04", "phase": "Daytime", "solar_deg": 16.0, "is_pm": False}

    # Tolerates OCR O -> 0 misreads
    assert parse_game_time("O7:O4")["clock"] == "07:04"

    # 12-hour AM/PM and Sunset
    pm = parse_game_time("6:00 PM")
    assert pm["clock"] == "18:00" and pm["phase"] == "Sunset" and pm["is_pm"] is True and pm["solar_deg"] == 0.0

    # Phase-only fallback
    assert parse_game_time("Nighttime") == {"clock": "", "phase": "Nighttime", "solar_deg": None, "is_pm": None}
    assert parse_game_time("nothing here") is None

    # World.set_time and left_server reset
    w = World()
    assert w.set_time("Daytime", 1.0, clock="07:04", solar_deg=16.0, is_pm=False)
    assert not w.set_time("Daytime", 2.0, clock="07:04", solar_deg=16.0, is_pm=False)
    assert w.game_clock == "07:04" and w.game_solar_deg == 16.0 and w.game_solar_pm is False
    w.left_server()
    assert w.game_time == "" and w.game_clock == "" and w.game_solar_deg is None and w.game_solar_pm is None
