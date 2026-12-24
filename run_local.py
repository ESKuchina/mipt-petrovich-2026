"""Запуск Streamlit без запроса папки. Документы выбираются в приложении."""
import os
from pathlib import Path
import sys


def main():
    root = Path(__file__).resolve().parent
    if not (root / "app.py").is_file():
        raise SystemExit("Поместите run_local.py рядом с app.py.")
    os.chdir(root)
    os.environ.pop("PETROVICH_LOCAL_CONCEPTS", None)
    os.environ["PETROVICH_LOCAL_EXPORT"] = "1"
    os.execv(sys.executable, [
        sys.executable, "-m", "streamlit", "run", "app.py",
        "--server.address=127.0.0.1", "--browser.serverAddress=127.0.0.1",
        "--server.port=8514", "--server.fileWatcherType=none",
    ])


if __name__ == "__main__":
    main()
