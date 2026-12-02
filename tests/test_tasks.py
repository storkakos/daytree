"""The Tasks module called directly: the Task rules, the commands and checking Tasks for a restore."""
import threading

import pytest

from daytree import core, tasks


@pytest.fixture(autouse=True)
def no_tasks():
    core.TASKS_FILE.unlink(missing_ok=True)
    yield
    core.TASKS_FILE.unlink(missing_ok=True)


def test_no_file_means_no_tasks():
    assert tasks.all_tasks() == [] and tasks.get("x") is None


def test_add_stores_a_trimmed_title_and_a_done_flag():
    task = tasks.add("  Buy milk  ")
    assert task["title"] == "Buy milk" and task["done"] is False and len(task["id"]) == 16
    done = tasks.add("Call", True)
    assert tasks.all_tasks() == [task, done] and tasks.get(done["id"]) == done
    assert b"Buy milk" not in core.TASKS_FILE.read_bytes()


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_title_must_have_1_to_200_characters(title):
    with pytest.raises(tasks.TaskError):
        tasks.add(title)
    assert tasks.all_tasks() == []


def test_title_of_200_characters_and_non_string_titles():
    assert tasks.add("x" * 200)["title"] == "x" * 200
    assert tasks.add(123)["title"] == "123"


@pytest.mark.parametrize("done", ["yes", 1, None])
def test_done_must_be_a_flag(done):
    with pytest.raises(tasks.TaskError):
        tasks.add("Milk", done)


def test_change_sets_only_the_given_fields():
    task = tasks.add("Milk")
    assert tasks.change(task["id"], done=True) == {**task, "done": True}
    assert tasks.change(task["id"], title=" Bread ") == {**task, "title": "Bread", "done": True}
    assert tasks.get(task["id"]) == {**task, "title": "Bread", "done": True}


def test_change_checks_values_before_looking_up_the_task():
    task = tasks.add("Milk")
    assert tasks.change("nope", done=True) is None
    for bad in ({}, {"title": ""}, {"done": "no"}, {"colour": "red"}):
        with pytest.raises(tasks.TaskError):
            tasks.change("nope", **bad)
        with pytest.raises(tasks.TaskError):
            tasks.change(task["id"], **bad)
    assert tasks.get(task["id"]) == task


def test_delete_removes_one_task():
    a, b = tasks.add("A"), tasks.add("B")
    assert tasks.delete(a["id"]) is True and tasks.all_tasks() == [b]
    assert tasks.delete(a["id"]) is False and tasks.all_tasks() == [b]


def test_concurrent_adds_keep_every_task():
    threads = [threading.Thread(target=tasks.add, args=(f"T{i}",)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(t["title"] for t in tasks.all_tasks()) == sorted(f"T{i}" for i in range(20))


def test_check_keeps_only_the_task_fields():
    assert tasks.check([{"id": "a", "title": "Milk", "done": False, "extra": 1}]) == [
        {"id": "a", "title": "Milk", "done": False}]
    assert tasks.check([]) == []


@pytest.mark.parametrize("bad", [
    None, {}, "x", [1], [{"title": "Milk", "done": False}], [{"id": 1, "title": "Milk", "done": False}],
    [{"id": "a", "title": "", "done": False}], [{"id": "a", "title": "x" * 201, "done": False}],
    [{"id": "a", "title": 5, "done": False}], [{"id": "a", "title": "Milk"}], [{"id": "a", "title": "Milk", "done": 0}],
])
def test_check_refuses_broken_tasks(bad):
    with pytest.raises(tasks.TaskError):
        tasks.check(bad)


def test_replace_all_checks_first_and_then_replaces():
    tasks.add("Old")
    with pytest.raises(tasks.TaskError):
        tasks.replace_all([{"id": "a"}])
    assert [t["title"] for t in tasks.all_tasks()] == ["Old"]
    tasks.replace_all([{"id": "a", "title": "New", "done": True, "x": 1}])
    assert tasks.all_tasks() == [{"id": "a", "title": "New", "done": True}]
