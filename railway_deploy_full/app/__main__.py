"""Allows running `python -m app`."""

from . import main as run_main


def main() -> int:
    return run_main()


if __name__ == "__main__":
    raise SystemExit(main())
