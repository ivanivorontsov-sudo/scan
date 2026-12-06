import multiprocessing

from scan_app.ui import run


if __name__ == "__main__":
    multiprocessing.freeze_support()
    run()
