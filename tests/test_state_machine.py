import pytest

from foumacro.core.state import TRANSITIONS, InvalidTransition, State, StateMachine

from .fakes import Script


def test_every_state_can_be_killed():
    for s in State:
        if s is not State.KILLED:
            assert State.KILLED in TRANSITIONS[s]


def test_impossible_jump_raises():
    m = StateMachine()
    with pytest.raises(InvalidTransition):
        m.to(State.RUNNING)
    assert m.state is State.IDLE


def test_change_is_reported_once():
    seen = []
    m = StateMachine(lambda *a: seen.append(a))
    m.to(State.STARTING, "go")
    m.to(State.STARTING, "again")
    assert seen == [(State.IDLE, State.STARTING, "go")]


def test_start_run_stop(rig):
    r = rig(Script()).start()
    assert r.engine.state is State.RUNNING
    r.run()
    assert r.engine.routines[0].runs == 1
    r.engine.stop()
    assert r.engine.state is State.IDLE
    assert len(r.engine.queue) == 0


def test_no_roblox_and_no_link_stops_with_a_reason(rig):
    r = rig(Script())
    r.cfg.set("server.link", "")
    r.windows.window = None
    r.engine.start(threaded=False)
    r.engine.step()
    assert r.engine.state is State.IDLE
    assert "private server link" in r.engine.machine.why


def test_pause_requeues_the_step_once_and_resume_restarts_it(rig):
    job = Script(body=lambda ctx: ctx.sleep(5))
    r = rig(job).start()
    r.clock.on_sleep = lambda t: r.engine.pause() if job.runs == 1 else None
    r.run()
    assert r.engine.state is State.PAUSED
    assert [t.key for t in r.engine.queue.waiting()] == ["job"]
    r.clock.on_sleep = None
    r.run(3)
    assert job.runs == 1                    # nothing runs while paused
    r.engine.resume()
    r.run()
    assert job.runs == 2 and r.engine.state is State.RUNNING


def test_kill_clears_everything_and_start_works_again(rig):
    job = Script(body=lambda ctx: ctx.sleep(5))
    r = rig(job, Script("other")).start()
    r.clock.on_sleep = lambda t: r.engine.kill()
    r.run()
    assert r.engine.state is State.KILLED
    assert len(r.engine.queue) == 0 and r.guard.locked
    r.clock.on_sleep = None
    assert r.engine.start(threaded=False)
    assert not r.guard.locked


def test_failed_step_backs_off_then_gives_up(rig):
    from foumacro.core.errors import StepFailed

    def boom(ctx):
        raise StepFailed("nope")
    job = Script(body=boom)
    r = rig(job).start()
    for _ in range(3):
        r.run()
        r.clock.advance(120)
    assert job.runs == 3 and job.gave_up == 1
    assert not r.engine.queue.has("job")


def test_a_bug_in_a_routine_does_not_end_the_run(rig):
    r = rig(Script(body=lambda ctx: 1 / 0), Script("fine", priority=60)).start()
    r.run(2)
    assert r.engine.state is State.RUNNING
    assert r.engine.routines[1].runs == 1


def test_urgent_task_interrupts_and_the_first_comes_back(rig):
    order = []
    slow = Script("slow", priority=90)
    slow.body = lambda ctx: (order.append("slow"), ctx.sleep(3))
    now = Script("now", priority=10, urgent=True, body=lambda ctx: order.append("now"))
    now.wanted = False
    r = rig(slow, now).start()

    def biome(t):
        if slow.runs == 1 and not now.wanted:
            now.wanted = True
            r.engine.monitor_tick()
    r.clock.on_sleep = biome
    r.run(3)
    assert order == ["slow", "now", "slow"]


def test_missing_requirement_is_said_once_and_never_runs(rig):
    job = Script()
    job.missing = lambda engine: "take a sample first"
    r = rig(job).start()
    r.run(4)
    assert job.runs == 0
    assert [d["why"] for d in r.kinds("skipped")] == ["take a sample first"]


def test_worker_and_monitor_threads_shut_down(rig):
    import time

    from foumacro.core.clock import Clock
    r = rig(Script(body=lambda ctx: ctx.sleep(30)))
    r.engine.clock = r.guard.clock = r.detector.clock = r.engine.watchdog.clock = Clock()
    r.engine.start_monitor()
    r.engine.start()
    end = time.time() + 5
    while r.engine.queue.active is None and time.time() < end:
        time.sleep(0.01)
    assert r.engine.queue.active is not None
    t0 = time.time()
    r.engine.shutdown()
    assert time.time() - t0 < 3
    assert not r.engine._worker.is_alive() and not r.engine._monitor.is_alive()
