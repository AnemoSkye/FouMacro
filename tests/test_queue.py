from foumacro.core.tasks import Task, TaskQueue


def task(key="a", **k):
    return Task(key, key, lambda ctx: None, **k)


def test_same_key_is_never_queued_twice():
    q = TaskQueue()
    assert q.push(task(due=50, priority=50))
    assert not q.push(task(due=10, priority=20))
    assert len(q) == 1
    t = q.pop_due(10)
    assert (t.due, t.priority) == (10, 20)          # merged: the sooner and more important of the two


def test_running_key_is_refused_until_it_ends():
    q = TaskQueue()
    q.push(task())
    t = q.pop_due(0)
    assert not q.push(task())
    q.finish(t)
    assert q.push(task())


def test_one_at_a_time_in_priority_order():
    q = TaskQueue()
    q.push(task("low", priority=90))
    q.push(task("high", priority=5))
    q.push(task("later", priority=1, due=100))
    first = q.pop_due(0)
    assert first.key == "high"
    assert q.pop_due(0) is None
    q.finish(first)
    assert q.pop_due(0).key == "low"


def test_requeue_keeps_a_single_copy():
    q = TaskQueue()
    q.push(task())
    t = q.pop_due(0)
    q.requeue(t, 30)
    q.requeue(t, 40)
    assert len(q) == 1 and q.active is None
    assert q.pop_due(39) is None
