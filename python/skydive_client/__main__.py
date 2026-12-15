"""Run a bundled simulator with choices supplied by the participant in the window."""
import argparse
import asyncio
import sys

from . import CanvasError
from .examples import grid, sensors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", choices=("grid", "sensors"))
    parser.add_argument("--timeout", type=int, default=180, help="Seconds per decision")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("Timeout must be positive")
    demo = grid if args.example == "grid" else sensors
    print("In Skydive, ask it to solve the simulation using only the direction or level "
          "buttons in Skydive Canvas until the window closes.", flush=True)
    try:
        asyncio.run(demo.run(timeout=args.timeout))
    except TimeoutError:
        sys.exit("No choice before the deadline. The simulation closed.")
    except KeyboardInterrupt:
        sys.exit(130)
    except (CanvasError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
