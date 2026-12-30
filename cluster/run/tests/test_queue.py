"""The queue of trials (run/queue.py; ticket 21; decisions.md, "Scheduling" and "Stop reasons and retries"): which trial
starts when, with pretend trials the test ends."""

import asyncio
from collections.abc import Awaitable, Callable

from run.queue import Ended, Place, Queue, places
from run.stop_reason import CAP_HIT, FINISHED, INFRASTRUCTURE, TIME_OUT, Stop

VARIANTS = ["b", "p0", "p1", "p2", "p3", "p4"]
TASKS = ["pypa__build-1027", "spack__spack-52244", "vprusso__toqito-1538"]
DONE = Stop(FINISHED, "own end")
BROKEN = Stop(INFRASTRUCTURE, "SelfCheckFailedError: network")


class Trials:
    """Pretend trials: each runs until the test ends it."""

    def __init__(self) -> None:
        self.started: list[tuple[str, int]] = []  # name and attempt, in the order they were started
        self.running: dict[str, asyncio.Future[Ended]] = {}

    async def run(self, place: Place, attempt: int) -> Ended:
        self.started.append((place.name, attempt))
        self.running[place.name] = asyncio.get_running_loop().create_future()
        try:
            return await self.running[place.name]
        finally:
            del self.running[place.name]

    async def end(self, name: str, stop: Stop = DONE, agent_ran: bool = True) -> None:
        self.running[name].set_result(Ended(stop, agent_ran))
        await settle()

    def names(self) -> list[str]:
        return [name for name, _ in self.started]


async def settle() -> None:
    """Let the queue do what it would do at once."""
    for _ in range(5):
        await asyncio.sleep(0.002)


def play(
    queue: Callable[[Trials], Queue], test: Callable[[Trials, Queue], Awaitable[None]], *, to_its_end: bool = False
) -> Trials:
    """Run the queue and the test next to each other, and end the queue when the test is done."""
    trials = Trials()

    async def both() -> None:
        q = queue(trials)
        running = asyncio.create_task(q.run())
        await settle()
        await test(trials, q)
        if to_its_end:
            await asyncio.wait_for(running, timeout=1)
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)

    asyncio.run(both())
    return trials


def three(tasks: int = 1) -> list[Place]:
    return places(TASKS[:tasks], VARIANTS, "seed")


# ---------------------------------------------------------------------- the order


def test_all_six_variants_of_a_task_are_next_to_each_other_in_the_tasks_order() -> None:
    queue = places(TASKS, VARIANTS, "seed")

    assert [p.task for p in queue] == [t for t in TASKS for _ in VARIANTS]
    assert all(sorted(p.variant for p in queue if p.task == t) == VARIANTS for t in TASKS)


def test_the_variants_are_shuffled_anew_for_each_task_and_the_same_way_every_time() -> None:
    orders = [tuple(p.variant for p in places([f"task-{i}"], VARIANTS, "seed")) for i in range(30)]

    assert len(set(orders)) > 20
    assert orders == [tuple(p.variant for p in places([f"task-{i}"], VARIANTS, "seed")) for i in range(30)]
    first = [order[0] for order in orders]
    assert set(first) == set(VARIANTS)  # no variant always goes first


# ---------------------------------------------------------------------- starting and replacing


def test_as_many_trials_as_places_start_at_once_in_the_queues_order() -> None:
    queue = three(2)

    async def test(trials: Trials, _: Queue) -> None:
        assert trials.names() == [p.name for p in queue[:6]]

    play(lambda t: Queue(queue, t.run, at_once=6, every_sec=0.001), test)


def test_a_finished_trial_is_replaced_at_once() -> None:
    queue = three(2)

    async def test(trials: Trials, _: Queue) -> None:
        await trials.end(queue[2].name)
        assert trials.names() == [p.name for p in queue[:7]]

    play(lambda t: Queue(queue, t.run, at_once=6, every_sec=3600), test)


def test_the_queue_ends_once_every_trial_has_its_result() -> None:
    queue = three()

    async def test(trials: Trials, _: Queue) -> None:
        for place, stop in zip(queue, [DONE, Stop(TIME_OUT, "agent time limit"), Stop(CAP_HIT, "disk"), *[DONE] * 3],
                               strict=True):  # fmt: skip
            await trials.end(place.name, stop)

    trials = play(lambda t: Queue(queue, t.run, at_once=6, every_sec=0.001), test, to_its_end=True)
    assert [a for _, a in trials.started] == [1] * 6  # time-outs and cap hits are results: not retried


# ---------------------------------------------------------------------- retries


def test_an_infrastructure_failure_is_retried_at_once_before_any_new_trial() -> None:
    queue = three(2)

    async def test(trials: Trials, _: Queue) -> None:
        await trials.end(queue[2].name, BROKEN)
        assert trials.started[6:] == [(queue[2].name, 2)]

    play(lambda t: Queue(queue, t.run, at_once=6, every_sec=3600), test)


def test_several_failed_trials_are_retried_in_the_queues_order() -> None:
    queue = three(2)

    async def test(trials: Trials, _: Queue) -> None:
        for i in (4, 1):
            trials.running[queue[i].name].set_result(Ended(BROKEN, True))
        await settle()
        assert trials.started[6:] == [(queue[1].name, 2), (queue[4].name, 2)]

    play(lambda t: Queue(queue, t.run, at_once=6, every_sec=3600), test)


def test_a_trial_is_retried_twice_at_most_and_is_then_unrunnable() -> None:
    queue = three()

    async def test(trials: Trials, q: Queue) -> None:
        for _ in range(3):
            await trials.end(queue[0].name, BROKEN)
        assert q.unrunnable == [queue[0].name]

    trials = play(lambda t: Queue(queue, t.run, at_once=6, every_sec=3600), test)
    assert [a for name, a in trials.started if name == queue[0].name] == [1, 2, 3]


# ---------------------------------------------------------------------- going on in a later CPU job


def test_a_trial_with_a_result_from_an_earlier_job_isnt_run_again() -> None:
    queue = three()
    earlier = {queue[0].name: [DONE], queue[3].name: [BROKEN, Stop(TIME_OUT, "agent time limit")]}

    async def test(trials: Trials, _: Queue) -> None:
        assert trials.names() == [queue[i].name for i in (1, 2, 4, 5)]

    play(lambda t: Queue(queue, t.run, at_once=6, every_sec=3600, earlier=earlier), test)


def test_earlier_jobs_failed_attempts_count_toward_the_retries() -> None:
    queue = three()
    earlier = {queue[0].name: [BROKEN, BROKEN], queue[1].name: [BROKEN, BROKEN, BROKEN]}

    async def test(trials: Trials, q: Queue) -> None:
        assert trials.started == [(queue[0].name, 3), *((p.name, 1) for p in queue[2:])]
        assert q.unrunnable == [queue[1].name]
        await trials.end(queue[0].name, BROKEN)
        assert q.unrunnable == [queue[0].name, queue[1].name]

    play(lambda t: Queue(queue, t.run, at_once=6, every_sec=3600, earlier=earlier), test)


# ---------------------------------------------------------------------- holding


def test_no_trial_starts_while_the_queue_is_held_and_the_running_ones_go_on() -> None:
    queue = three(2)
    hold: list[str | None] = ["qwen doesn't answer"]
    said: list[str] = []

    async def why_not_start(place: Place) -> str | None:
        return hold[0]

    async def test(trials: Trials, _: Queue) -> None:
        assert trials.started == []
        hold[0] = None
        await settle()
        assert len(trials.started) == 4
        hold[0] = "glm doesn't answer"
        await trials.end(queue[0].name, BROKEN)
        await trials.end(queue[1].name)
        assert len(trials.started) == 4 and len(trials.running) == 2
        hold[0] = None
        await settle()
        assert trials.started[4:] == [(queue[0].name, 2), (queue[4].name, 1)]

    play(lambda t: Queue(queue, t.run, at_once=4, every_sec=0.001, why_not_start=why_not_start, report=said.append), test)
    assert said.count("starting waits: qwen doesn't answer") == 1  # once, however often it asked


def test_a_place_freed_while_the_question_whether_to_start_is_open_isnt_lost() -> None:
    queue = three(2)

    async def test(trials: Trials, _: Queue) -> None:
        await trials.end(queue[0].name)
        await trials.end(queue[1].name)
        await asyncio.sleep(0.03)
        assert len(trials.running) == 6

    async def slow(place: Place) -> str | None:
        await asyncio.sleep(0.001)
        return None

    play(lambda t: Queue(queue, t.run, at_once=6, every_sec=0.001, why_not_start=slow), test)


# ---------------------------------------------------------------------- stopping


def test_once_told_to_start_no_more_the_queue_ends_with_the_running_trials() -> None:
    queue = three(2)

    async def test(trials: Trials, q: Queue) -> None:
        q.start_no_more("the CPU job is about to end")
        for place in queue[:6]:
            await trials.end(place.name, BROKEN)

    trials = play(lambda t: Queue(queue, t.run, at_once=6, every_sec=0.001), test, to_its_end=True)
    assert len(trials.started) == 6


def test_after_five_failures_in_a_row_before_any_agent_ran_nothing_more_starts() -> None:
    # With the share gone, say, every start fails within seconds: the whole queue would end up unrunnable.
    queue = three(3)

    async def test(trials: Trials, q: Queue) -> None:
        for place in queue[:4]:
            trials.running[place.name].set_result(Ended(BROKEN, agent_ran=False))
        await settle()
        assert q.halted is None
        started = len(trials.started)
        await trials.end(queue[4].name, BROKEN, agent_ran=False)
        assert q.halted is not None and "5" in q.halted
        assert len(trials.started) == started

    play(lambda t: Queue(queue, t.run, at_once=5, every_sec=3600), test)


def test_an_attempt_whose_agent_ran_starts_the_count_of_failed_starts_anew() -> None:
    queue = three(3)

    async def test(trials: Trials, q: Queue) -> None:
        for place in queue[:4]:
            await trials.end(place.name, BROKEN, agent_ran=False)
        await trials.end(queue[4].name)
        await trials.end(queue[5].name, BROKEN, agent_ran=False)
        assert q.halted is None

    play(lambda t: Queue(queue, t.run, at_once=6, every_sec=3600), test)
