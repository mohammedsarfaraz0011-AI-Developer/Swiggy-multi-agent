"""Router evaluation with the real model. It costs a little, so it is run by hand:

    .venv\\Scripts\\python tests\\evals\\router_eval.py
"""

import asyncio
import sys
from pathlib import Path

from langchain_core.messages import HumanMessage

sys.path.insert(0, str(Path(__file__).parents[2]))

from langgraph_orchestrator import _assistant  # noqa: E402
from swiggy_sub_agents import load_settings  # noqa: E402

F, G, D = ["food"], ["instamart"], ["dineout"]
CASES = [  # message, active service, expected services; an empty list means a reply
    ("biryani under 300 for delivery", None, F),
    ("I'm hungry, get me a burger", None, F),
    ("show me dosa places that deliver", None, F),
    ("order veg pizza to my home", None, F),
    ("khana order karna hai, kuch spicy", None, F),
    ("ek chicken biryani mangwa do", None, F),
    ("mujhe doodh aur ande chahiye", None, G),
    ("add milk, eggs, bread and bananas", None, G),
    ("1 kg basmati rice and dal", None, G),
    ("need dishwashing liquid", None, G),
    ("ghar ke liye sabzi order karo", None, G),
    ("book a rooftop table in Jubilee Hills for 4 tomorrow 8pm", None, D),
    ("reserve dinner for two at an Italian place in Banjara Hills", None, D),
    ("Saturday ko bahar dinner ke liye table book karo", None, D),
    ("book an Italian table in Jubilee Hills for 4", "food", D),
    ("find a veg biryani under 250", "instamart", F),
    ("yes place the order", "food", F),
    ("yes", "instamart", G),
    ("proceed to checkout", "instamart", G),
    ("make it two", "food", F),
    ("show cheaper ones", "food", F),
    ("what about 9 pm instead", "dineout", D),
    ("show my cart", "instamart", G),
    ("order milk and also book a table in Banjara Hills", None, ["instamart", "dineout"]),
    ("get me a pizza, and add coke cans to my groceries", None, ["food", "instamart"]),
    ("add a new delivery address", None, ["address"]),
    ("naya address add karna hai", None, ["address"]),
    ("delete my work address", "food", ["address"]),
    ("I moved, change my home address", None, ["address"]),
    ("Italian for two", None, []),
    ("hi", None, []),
    ("what can you do?", None, []),
    ("cancel my order", "food", []),
    ("book concert tickets for Saturday", None, []),
    ("write me a poem about the sea", None, []),
]


async def main() -> None:
    settings = load_settings()
    assistant = _assistant(settings)
    if not settings.openai_api_key.get_secret_value():
        sys.exit("OPENAI_API_KEY is not set.")
    limit = asyncio.Semaphore(6)

    async def check(text: str, active: str | None, expected: list[str]) -> bool:
        async with limit:
            got = await assistant.route([HumanMessage(text)], active)
        found = [t.domain for t in got.tasks]
        if found != expected:
            print(f"MISS {text!r}: expected {expected}, got {found}, reply {got.reply!r}")
        return found == expected

    results = await asyncio.gather(*(check(*case) for case in CASES))
    print(f"{sum(results)} of {len(results)} correct")


if __name__ == "__main__":
    asyncio.run(main())
