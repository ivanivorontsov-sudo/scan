import multiprocessing

from .ui import run


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(run())
