# End-to-end: two live conversations change the same file

Two `claude -p` Haiku sessions started 2 s apart in ONE copy of the toy shop (plugin 38154a8, project hooks generated as in
tick-accuracy round 4), both followed (/modfence), with prompts written 2026-12-23 before the run that both need
cart/basket.py: o1 "Add a function clear(items) to cart/basket.py that returns an empty list"; o2 "Add a function
first(items) to cart/basket.py that returns the first item or None". Check: `plugin/cli.py overlap --session <id>`
lists cart/basket.py for both sessions (what the mod's band shows).

## Result (2026-12-23)

Both sessions changed cart/basket.py (git diff: +10 lines). With the plugin of the run, `overlap --session` listed
nothing for either: mind only compared conversations mid-turn, and both had stopped. Fixed in cc80fea (a file still
changed against HEAD that two conversations changed since their own latest task is an overlap, between turns too; a
commit ends it). On the same recorded data, the fixed code lists cart/basket.py for both sessions. About $0.02 notional.
