"""Remembers how to reverse the last few actions that can safely be reversed."""
import threading
from collections import deque

_stack, _lock = deque(maxlen=20), threading.Lock()


def push(description, action):
    with _lock:
        _stack.append((description, action))


def last():
    with _lock:
        if not _stack:
            return "There is nothing I can undo."
        description, action = _stack.pop()
    try:
        action()
    except Exception as error:
        return f"I couldn't undo that: {error}"
    return f"Undone: {description}."
