# Contributing

Thanks for helping. For big changes, please open an issue first so we can agree on the approach.

1. Fork the repo and create a branch: `git checkout -b add-coupon-support`
2. Follow [docs/SETUP.md](docs/SETUP.md) and keep the app on test data.
3. Make one focused change.
4. Run `python -m pytest -q` and `python -m ruff check .`.
5. If you changed a prompt, run `tests/evals/router_eval.py` and include the score in your pull request.

## Rules that must not break

- No order or booking is placed without the user pressing **Approve**.
- An agent only gets the tools for its own job, and never an ordering tool.
- An order is never sent twice.
- No keys, access tokens, phone numbers or real addresses in code, screenshots or traces.

To report a bug, include the message you sent, what you expected, and what happened.
