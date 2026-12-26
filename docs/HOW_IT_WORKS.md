# How it works

This page follows three real requests from the demo. All data shown is test data.

![Home screen with three choices: Order in, Stock up and Eat out](screenshots/01-home.png)

## The problem

Dinner, groceries and a restaurant table are three separate journeys, each with its own search, cart and checkout.

One large agent could cover all three, but every request would then carry every tool: more tokens, slower replies and more ways to choose the wrong tool. Nobody wants an AI to spend money without asking either.

Food Stori answers this with one chat, small specialist agents and a required approval step.

## 1. Order food

![Ordering a biryani](demo.gif)

1. Choose a delivery address. Searches depend on it.
2. Press **Order in**, which sends "Find me biryani for delivery".
3. The orchestrator routes the message to the **Food agent**. The chat shows "Reading your message…", then "Checking Food…".
4. The agent calls `search_restaurants`, then `get_restaurant_menu`, and replies with dish cards.
5. Choose the full portion of Chicken Dum Biryani and add it. The cart shows ₹369 for the dish, ₹25 delivery and ₹18 taxes: **₹412** in total.
6. Press **Review order**, check the card and approve. The app confirms order `MOCK-F1`.

![The review card shows the restaurant, items, fees, address and payment method](screenshots/04-review-order.png)

## 2. Buy groceries

![Ordering milk](groceries.gif)

1. Type "I need 1 liter of milk".
2. The orchestrator routes it to the **Instamart agent**, which calls `search_products`.
3. Two pack sizes come back: 1 liter at ₹56 and 500 ml at ₹29.
4. Add the 1 liter pack. The cart switches to groceries: ₹56 plus ₹16 handling, **₹72** in total.
5. Review and approve. The app confirms order `MOCK-I2`.

Food and groceries have separate carts, as they do in Swiggy.

## 3. Book a table

![Booking a table](dineout.gif)

1. Press **Eat out**, which sends "Book an Italian table for 2 in Jubilee Hills".
2. The orchestrator routes it to the **Dineout agent**, which calls `search_restaurants_dineout`.
3. Two restaurants come back with their rating, distance and price for two.
4. Press **See times**. Free slots can be booked here. The prepaid offer is greyed out because it has to be paid in the Swiggy app.
5. Pick 9 PM, review and approve. The app confirms booking `MOCK-D3`, with nothing to pay.

![The confirmed booking, with no payment needed](screenshots/09-booking-confirmed.png)

## 4. Manage addresses

Ask to add, change or delete a saved address, and the **Address agent** collects the details. It only prepares the change. Nothing is saved or deleted until you press the button on its card.

## What keeps the user in control

| Safeguard | What it does |
|---|---|
| Review card | Shows items, fees, address and payment method before any order |
| Approve button | Nothing is placed until it is pressed. Typing "yes" in chat only opens the bill |
| Final check | The cart is read again before ordering. Any change means a new bill to approve |
| Expiry timer | A bill can't be approved after five minutes, and an approval works once |
| Spending limit | Totals above ₹500 are refused, even after approval |
| Order switch | Real orders are off until `TRANSACTIONS_ENABLED=true` |
| No repeats | An order with an unclear result is never sent again |
| Address check | A request that needs an address stops early if none is chosen |
| No prepayment | Only cash on delivery and free bookings are allowed |
| Test data label | The header shows when no real orders can be placed |

Next: [Architecture](ARCHITECTURE.md) · [Tracing, cost and tests](OBSERVABILITY.md) · [Setup](SETUP.md)
