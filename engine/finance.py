"""
Owns: the ledger, net worth, the monthly report and the run summary.

Every coin in or out is written to the ledger with day, amount, category and
note. Cash can never go below zero. Mandatory costs that cannot be paid
become overdue rather than being skipped.

networth = cash + goods + assets - debt. Also reports liquid net worth.
"""
