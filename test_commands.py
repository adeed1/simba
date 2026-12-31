"""What Simba understands, and when he asks first."""
import json, random
import pytest
from simba import tools
from simba.core import agent, dictation, undo
from simba.core.commands import Step, parse


def shape(step):
    if isinstance(step, Step) and step.name == "steps":
        return [shape(s) for s in step.steps]
    return (step.name, *step.args.values()) if isinstance(step, Step) else step


@pytest.mark.parametrize("said, expected", [
    ("Hey Simba, open the camera.", ("open_app", "camera")),
    ("Hey, Simber. Close Chrome.", ("close_app", "Chrome")),
    ("Simba open Notepad please", ("open_app", "Notepad")),
    ("close everything", ("close_app", "everything")),
    ("click enter", ("press_keys", "enter")), ("click Alt F 4", ("press_keys", "Alt F 4")),
    ("press the", ("press_keys", "the")), ("click Save", ("click_button", "Save")),
    ("click delete", ("click_button", "delete")), ("click Outlook", ("click_button", "Outlook")),
    ("type hello and press enter", [("type_text", "hello"), ("press_keys", "enter")]),
    ("type fish and chips", ("type_text", "fish and chips")),
    ("type the words press enter", ("type_text", "press enter")),
    ("open notepad and type hello and press enter", [("open_app", "notepad"), ("type_text", "hello"), ("press_keys", "enter")]),
    ("open Notepad and start typing", [("open_app", "Notepad"), ("dictation", "type")]),
    ("go to the start menu and open camera", ("open_app", "camera")),
    ("open Chrome, open YouTube and search for lion videos", ("open_site", "youtube", "lion videos", "chrome")),
    ("open Chrome, open YouTube, and type lion videos and press enter", ("open_site", "youtube", "lion videos", "chrome")),
    ("open youtube", ("open_site", "youtube")), ("play relaxing music on youtube", ("open_site", "youtube", "relaxing music")),
    ("put the computer to sleep", ("sleep_pc",)), ("start dictating", ("dictation", "type")),
    ("undo that", ("undo", "")), ("hide", ("mascot", "hide")), ("come back", ("mascot", "show")),
    ("stop", ("everything", "stop")), ("stop listening", ("conversation", "stop")),
    ("turn the volume up", ("volume", "up")), ("australian news", ("news", "australia")),
    ("delete Test", ("delete_to_recycle_bin", "Documents/Test")),
    ("help me write an email and send it", None), ("what is the capital of france", None),
    ("Hey Simba.", None), ("", None),
])
def test_understands(said, expected):
    assert shape(parse(said)) == expected


def test_powershell_is_typed_only():
    assert parse("ps: Get-Date", typed=True).name == "powershell"
    assert parse("ps: Get-Date") is None or parse("ps: Get-Date").name != "powershell"


def test_never_crashes():
    words = ("open close type press click and then , . remind me in at 99 999999999 days set timer simba hey stop "
             "search for on youtube delete folder ps: \\ ( [ * é").split()
    rng = random.Random(4)
    for _ in range(4000):
        text = " ".join(rng.choice(words) for _ in range(rng.randint(1, 9)))
        parse(text, typed=True)
        dictation.tidy(text, "a = b\n(=)\n* = \\1")


@pytest.fixture
def asked():
    questions = []
    return questions, lambda name, args: questions.append(name) or False


@pytest.mark.parametrize("name, args, asks", [
    ("close_app", {"name": "chrome"}, False), ("close_app", {"name": "everything"}, True),
    ("type_text", {"text": "hi"}, False), ("press_keys", {"combination": "enter"}, False),
    ("press_keys", {"combination": "alt f4"}, False), ("press_keys", {"combination": "shift delete"}, True),
    ("click_button", {"name": "Save"}, False), ("click_button", {"name": "Delete"}, True),
    ("sleep_pc", {}, True), ("delete_to_recycle_bin", {"path": "Documents/x"}, True),
    ("uninstall_app", {"app_id": "a.b"}, True),
])
def test_your_own_commands_ask_only_when_it_matters(asked, name, args, asks, monkeypatch):
    questions, confirm = asked
    loaded = {k: dict(v, run=lambda **_: "ok") for k, v in tools.load().items()}
    agent.run_tool(loaded, name, json.dumps(args), confirm, direct=True)
    assert bool(questions) == asks


def brain(monkeypatch, replies, request, confirm, **cfg):
    """Run the agent with scripted brain replies; returns the tools that really ran."""
    ran = []
    loaded = {k: dict(v, run=(lambda k: lambda **_: ran.append(k) or "ok")(k)) for k, v in tools.load().items()}
    monkeypatch.setattr(agent.tools, "load", lambda: loaded)
    script = [{"tool_calls": [{"id": str(i), "function": {"name": n, "arguments": json.dumps(a)}}]}
              for i, (n, a) in enumerate(replies)] + [{"content": "done"}]
    monkeypatch.setattr(agent, "post", lambda *_: script.pop(0))
    agent.ask({"model": "m", **cfg}, [{"role": "user", "content": request}], confirm)
    return ran


def test_brain_works_without_asking(asked, monkeypatch):
    questions, confirm = asked
    steps = [("open_app", {"name": "chrome"}), ("type_text", {"text": "x"}), ("press_keys", {"combination": "enter"}),
             ("close_app", {"name": "chrome"}), ("mouse", {"action": "click"})]
    assert len(brain(monkeypatch, steps, "do it", confirm)) == 5 and not questions


def test_brain_sends_only_if_you_asked(asked, monkeypatch):
    questions, confirm = asked
    assert brain(monkeypatch, [("click_button", {"name": "Send"})], "write a draft", confirm) == [] and questions
    questions.clear()
    assert brain(monkeypatch, [("click_button", {"name": "Send"})], "send the email", confirm) and not questions
    assert not brain(monkeypatch, [("click_button", {"name": "Buy now"})], "send it", confirm) and questions


def test_outside_text_brings_the_questions_back(asked, monkeypatch):
    questions, confirm = asked
    ran = brain(monkeypatch, [("latest_news", {"region": "world"}), ("type_text", {"text": "x"})], "news please, send it", confirm)
    assert ran == ["latest_news"] and questions == ["type_text"]


def test_one_yes_covers_the_task_but_not_deleting(monkeypatch):
    questions = []
    yes = lambda name, args: questions.append(name) or True
    brain(monkeypatch, [("latest_news", {"region": "world"}), ("type_text", {"text": "x"}), ("mouse", {"action": "click"}),
                        ("delete_to_recycle_bin", {"path": "x"})], "go", yes)
    assert questions == ["type_text", "delete_to_recycle_bin"]


def test_phone_cannot_use_keyboard(asked, monkeypatch):
    assert brain(monkeypatch, [("type_text", {"text": "x"})], "type x", asked[1], remote=True) == []


def test_undo_moves_a_file_back(tmp_path, monkeypatch):
    from simba.tools import files
    monkeypatch.setattr(files.Path, "home", lambda: tmp_path)
    (tmp_path / "a.txt").write_text("x"); (tmp_path / "Box").mkdir()
    files.move("a.txt", "Box")
    assert (tmp_path / "Box" / "a.txt").exists()
    assert undo.last().startswith("Undone") and (tmp_path / "a.txt").exists()
