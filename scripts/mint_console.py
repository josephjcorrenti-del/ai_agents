"""Give the Mint server a private console for graceful systemd shutdown."""

import signal
import subprocess


def main():
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, request_stop)
    with subprocess.Popen(["./start.sh"], stdin=subprocess.PIPE) as server:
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
    status = main()
    raise SystemExit(status if status >= 0 else 128 - status)
