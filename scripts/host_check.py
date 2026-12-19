"""Read-only checks for the Minecraft development host."""
import os
import re
import subprocess
import sys


def java_major(output: str) -> int | None:
    match = re.search(r'version "(\d+)', output)
    return int(match[1]) if match else None


def main():
    executable = os.getenv("JAVA_BIN", "java")
    print("Python", sys.version.split()[0])
    try:
        result = subprocess.run([executable, "-version"], capture_output=True,
                                text=True, timeout=8, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        print("Java check unavailable:", error)
        return
    version = java_major(result.stderr + result.stdout)
    print("Selected Java major:", version or "unknown")
    if version != 25:
        print("For Minecraft 26.4.1 select Java 25 separately via JAVA_BIN.")
    else:
        print("Java major matches the Minecraft 26.4.1 target.")


if __name__ == "__main__":
    main()
