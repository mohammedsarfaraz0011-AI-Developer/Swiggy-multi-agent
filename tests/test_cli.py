import pytest

from langgraph_orchestrator import Terminal, clean
from swiggy_sub_agents import AppError


async def play(api, answers, human=True):
    left = iter(answers)

    async def ask(_prompt):
        try:
            return next(left)
        except StopIteration:
            raise EOFError from None

    await Terminal(api.services, ask, human).run()


FOOD = ["1", "find biryani", "1", "1", "2", "/review food"]


async def test_order_food_in_the_terminal(make_api, capsys):
    async with make_api() as api:
        await play(api, [*FOOD, "APPROVE 412"])
        assert api.fake.placements == ["food"]
        assert "CONFIRMED BY SWIGGY" in capsys.readouterr().out


@pytest.mark.parametrize("typed", ["", "yes", "approve 412", "APPROVE 411", "APPROVE"])
async def test_anything_else_cancels(make_api, typed):
    async with make_api() as api:
        await play(api, [*FOOD, typed])
        assert api.fake.placements == []


async def test_approval_phrase_in_chat_does_nothing(make_api):
    async with make_api() as api:
        await play(api, [*FOOD, "", "APPROVE 412", "yes"])
        assert api.fake.placements == []


async def test_a_script_cannot_approve(make_api, capsys):
    async with make_api() as api:
        await play(api, [*FOOD, "APPROVE 412"], human=False)
        assert api.fake.placements == []
        assert "needs a person" in capsys.readouterr().out


async def test_groceries_and_table(make_api):
    async with make_api() as api:
        await play(api, ["1", "milk", "2", "/qty 1 2", "/review instamart", "APPROVE 128",
                         "book a table for 4", "1", "2027-01-09", "1", "APPROVE TABLE"])
        assert api.fake.placements == ["instamart", "dineout"]


async def test_price_change_shows_a_new_bill(make_api, capsys):
    async with make_api() as api:
        place = api.services.checkout.approve

        async def dearer(*args):
            api.fake.surcharge = 7
            return await place(*args)

        api.services.checkout.approve = dearer
        await play(api, [*FOOD, "APPROVE 412", ""])
        assert api.fake.placements == [] and "Something changed" in capsys.readouterr().out


async def test_unclear_order_is_not_called_a_success(make_api, capsys):
    async with make_api() as api:
        api.fake.on_place = "dead"
        await play(api, [*FOOD, "APPROVE 412", "no"])
        out = capsys.readouterr().out
        assert "UNCLEAR" in out and "CONFIRMED" not in out and len(api.fake.placements) == 1


def test_control_characters_are_removed():
    assert clean("a\x1b[2Jb\n") == "a[2Jb"


async def test_a_number_never_picks_from_an_older_list(make_api, capsys):
    """After an answer without a list, "1" added a dish from the previous list."""
    async with make_api() as api:
        terminal = Terminal(api.services, None, True)
        terminal._talk.address_id = "addr_home"
        await terminal._handle("milk")
        assert terminal._cards

        async def no_cards(*_):
            yield {"type": "answer", "message": "Which one?", "blocks": []}

        api.services.graph.stream = no_cards
        await terminal._handle("hello")
        with pytest.raises(AppError):
            await terminal._handle("1")
        assert api.fake.grocery == []
