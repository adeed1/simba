"""Double-click to start Simba. Any start-up problem is shown instead of failing silently."""
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if sys.stdout is None or sys.stderr is None:             # there is no console, but some libraries expect one
    sys.stdout = sys.stderr = open(HERE / "simba_log.txt", "w", encoding="utf-8", buffering=1)

try:
    from simba.app import main
    main()
except SystemExit:
    raise
except BaseException:
    problem = traceback.format_exc()
    (HERE / "simba_error.txt").write_text(problem, encoding="utf-8")
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, problem[-1500:], "Simba could not start", 0x10)
