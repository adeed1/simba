"""Shortcuts: one or two keys, holding, pressing twice, and keys that got stuck."""
import pytest
from simba.windows.hotkeys import Gesture, Keyboard, codes, listed, overlap, pretty, problem, used_by


def test_right_ctrl_b_leaves_left_ctrl_b_alone():
    k = Keyboard(); k.set_combos("hold", ["rctrl+b"])
    assert not k.event(0xA3, True) and k.event(0x42, True) and k.pressed("hold") and k.event(0x42, False)
    k.event(0xA3, False)
    assert not k.pressed("hold") and not k.event(0xA2, True) and not k.event(0x42, True)


def test_a_stuck_key_is_forgotten():
    k = Keyboard(); k.set_combos("hide", ["rctrl+h"])
    k.event(0xA3, True)                                  # then the PC is locked and the release is never seen
    k.forget_released(lambda vk: False, 0x48)
    assert not k.event(0x48, True) and not k.pressed("hide")


def test_gestures():
    g = Gesture()
    assert g.update(True, 0) == [] and g.update(True, .5) == ["hold_start"] and g.update(False, 1) == ["hold_end"]
    for down, at in ((True, 2), (False, 2.1), (True, 2.3)):
        assert g.update(down, at) == []
    assert g.update(False, 2.4) == ["hands_free"] and g.update(True, 5) == ["stop"] and g.update(False, 5.1) == []


@pytest.mark.parametrize("combo, bad", [("a", True), ("ctrl+c", True), ("win+h", True), ("x+y+z", True), ("rctrl", False),
                                        ("f8", False), ("rctrl+space", False), ("rctrl+backspace", False)])
def test_bad_shortcuts_are_refused(combo, bad):
    assert bool(problem(combo)) == bad
    if not bad:
        assert codes(combo)


def test_several_shortcuts_for_one_task():
    k = Keyboard(); k.set_combos("listen", ["rctrl+space", "f9"])
    assert k.event(0x78, True) and k.pressed("listen") and k.event(0x78, False) and not k.pressed("listen")
    k.event(0xA3, True); assert k.event(0x20, True) and k.pressed("listen")


def test_names_and_warnings():
    assert pretty("rctrl+space") == "Right Ctrl + Space" and pretty("f9") == "F9" and pretty("lctrl+b") == "Left Ctrl + B"
    assert listed("rctrl+b") == ["rctrl+b"] and listed("") == [] and len(listed(list("abcd"))) == 3
    assert overlap("ctrl+b", "rctrl+b") and not overlap("lctrl+b", "rctrl+b")
    assert "Excel" in used_by("lctrl+space") and not used_by("rctrl+space")
