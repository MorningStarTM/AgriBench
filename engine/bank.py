"""
Owns: appraisal, borrowing limits, loans and seizure.

Appraisal discounts per asset type, the property limit (50 percent of
appraisal) and the income limit (40 percent of 3 month average net income,
or the starter limit). Annuity installments at 4 percent per month, late
fees, seizure after two missed installments, and the bankruptcy test.

bank_mode is manual or auto. In manual mode a request is saved as pending
for the admin to decide; the formula answer is recorded either way.
"""
