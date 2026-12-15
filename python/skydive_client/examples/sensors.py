"""One synthetic sensor-only observation with a different action space."""
import asyncio

from skydive_client import Client, Observation


async def run(timeout=180):
    # The only effect of the chosen action is an update to a local number.
    level = 42
    actions = {"add": 1, "hold": 0, "remove": -1}
    async with Client() as client:
        decision = await client.select(
            Observation("Choose the step that makes the simulated tank level equal its target.",
                        sensors={"level": level, "target": 41}),
            {"add": "Add one", "hold": "Hold", "remove": "Remove one"},
            timeout=timeout,
        )
    level += actions[decision.action]
    print(f"Selected {decision.action}, resulting level {level}")
    if level != 41:
        raise ValueError("Target missed")


if __name__ == "__main__":
    asyncio.run(run())
