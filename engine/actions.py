"""
Owns: the action handlers the agent and the admin both call.

One handler per action in the spec table: plant, harvest, feed, clean,
vaccinate, collect, start_batch, sell_batch, buy_animal, buy, sell, store,
take, process, collect_product, build, upgrade, buy_vehicle, bank_apply,
bank_repay, wait, clear_queue.

Validates before queueing. An invalid action never crashes the sim; it
returns ok false with a plain message and consumes nothing.
"""
