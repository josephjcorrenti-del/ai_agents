"""Give the configured server a private console for graceful systemd shutdown."""

import signal
import subprocess


def main(folder=None):
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, request_stop)
    with subprocess.Popen(["./start.sh"], stdin=subprocess.PIPE, cwd=folder) as server:
        while not stopping:
            try:
                return server.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                continue

        try:
            server.stdin.write(b"save-all flush\nstop\n")
            server.stdin.flush()
        except BrokenPipeError:
            print("Server console closed before shutdown commands completed.", flush=True)
        return server.wait()


if __name__ == "__main__":
    from minecraft_interface.configuration import arguments, from_args
    import argparse
    parser = argparse.ArgumentParser()
    arguments(parser)
    config = from_args(parser.parse_args())
    if not config.managed:
        parser.exit(1, "Startup not authorized.\n")
    status = main(config.folder)
    raise SystemExit(status if status >= 0 else 128 - status)
