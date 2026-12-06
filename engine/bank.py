"""
Owns: the appraisal, the borrowing limits, loans and what happens when the
farm cannot pay.

There is no bank building to manage. The bank is a place on the map where
the farmer applies and pays. It values what the farm owns, decides how much
it is willing to lend, and collects an equal installment at every month
end. Version one has no credit score.

The four steps of the specification, in order:

  1. Appraisal. Every asset is counted at a discount, because that is what
     the bank could get for it if the farm failed. Cash is not counted.
  2. The limit. The smaller of a property limit and an income check.
  3. Terms. An annuity: installment = L * r / (1 - (1 + r) ** -n).
  4. Missed payments. Pay what you can, a late fee on the rest, and after
     two misses in a row the bank seizes the cheapest asset that covers
     what is owed.

In auto mode the formula answers at once. In manual mode the request waits
for the owner, who is the bank manager, and times out after a few days. The
formula runs in both, so the two answers can always be compared.
"""

from engine.finance import money

PENDING = "pending"
APPROVED = "approved"
REJECTED = "rejected"

PROPERTY_LIMIT = "property"
INCOME_LIMIT = "income"
STARTER_LIMIT = "starter"


def installment_for(amount, rate, months):
    """
    The equal monthly payment on an annuity.

    installment = L * r / (1 - (1 + r) ** -n), which is the formula the
    specification gives. A rate of zero is the plain division, so a config
    with no interest still works.
    """
    amount = float(amount)
    months = int(months)
    if months <= 0:
        raise ValueError("a loan needs at least one month")
    if rate <= 0:
        return money(amount / months)
    factor = rate / (1.0 - (1.0 + rate) ** -months)
    return money(amount * factor)


def amount_for(installment, rate, months):
    """The loan an installment of this size will carry: the formula undone."""
    if months <= 0:
        return money(0)
    if rate <= 0:
        return money(installment * months)
    factor = rate / (1.0 - (1.0 + rate) ** -months)
    return money(installment / factor)


class Loan(object):
    """One loan, with an equal installment every month end."""

    def __init__(self, loan_id, amount, months, rate, day):
        self.id = loan_id
        self.principal = money(amount)
        self.months = int(months)
        self.rate = rate
        self.balance = money(amount)
        self.installment = installment_for(amount, rate, months)
        self.taken_on_day = day
        self.payments_made = 0
        self.missed_in_a_row = 0
        self.closed = False

    def interest_due(self):
        return money(self.balance * self.rate)

    def payment_due(self):
        """This month's payment: the installment, or the rest if that is less."""
        if self.closed:
            return money(0)
        return money(min(self.installment, self.balance + self.interest_due()))

    def observe(self):
        return {
            "id": self.id,
            "principal": self.principal,
            "balance": self.balance,
            "rate": self.rate,
            "months": self.months,
            "installment": self.installment,
            "payments_made": self.payments_made,
            "missed_in_a_row": self.missed_in_a_row,
            "closed": self.closed,
        }

    def __repr__(self):
        return "<Loan %d %s of %s left>" % (self.id, self.balance, self.principal)


class Request(object):
    """One loan application, waiting for an answer or already answered."""

    def __init__(self, request_id, amount, months, day, formula_amount, reason=""):
        self.id = request_id
        self.asked = money(amount)
        self.months = int(months)
        self.day = day
        self.formula_amount = money(formula_amount)
        self.status = PENDING
        self.granted = money(0)
        self.granted_months = int(months)
        self.reason = reason
        self.decided_day = None

    def observe(self):
        return {
            "id": self.id,
            "asked": self.asked,
            "months": self.months,
            "status": self.status,
            "granted": self.granted,
            "granted_months": self.granted_months,
            "reason": self.reason,
            "formula_would_allow": self.formula_amount,
            "day": self.day,
        }

    def __repr__(self):
        return "<Request %d %s %s>" % (self.id, self.asked, self.status)


class Bank(object):
    """The bank's view of one farm."""

    def __init__(self, cfg, clock):
        self.cfg = cfg
        self.clock = clock
        self.terms = cfg["bank"]
        self.mode = self.terms["mode"]

        self.loans = []
        self.requests = []
        self.overdue = money(0)         # unpaid installments and late fees
        self.seizures = []
        self._next_loan_id = 1
        self._next_request_id = 1

    # --------------------------------------------------- step 1: appraisal

    def appraisal(self, world):
        """
        What the bank reckons it could get for the farm.

        Returns the parts as well as the total, because the inspector shows
        the breakdown and the agent is told the total.
        """
        share = self.terms["appraisal_share"]
        parts = {
            "plots": money(world.plots.paid_total() * share["plots"]),
            "buildings": money(world.buildings_cost() * share["buildings"]),
            "animals": money(world.pens.value() * share["animals"]),
            "vehicle": money(world.farmer.appraisal_value()),
            "goods": money(world.stored_goods_base_value() * share["goods"]),
            "cash": money(0),
        }
        parts["total"] = money(sum(v for k, v in parts.items() if k != "total"))
        return parts

    # ------------------------------------------------------ step 2: limits

    def debt(self):
        return money(sum(loan.balance for loan in self.loans if not loan.closed)
                     + self.overdue)

    def monthly_installments(self):
        return money(sum(loan.installment for loan in self.loans if not loan.closed))

    def average_income(self, world):
        """
        Net cash flow a month, averaged over the last few months.

        Returns None while there is no history, which is the case the
        starter limit exists for.
        """
        months = self.terms["income_months"]
        records = world.month_records[-months:]
        if len(records) < months:
            return None
        return sum(r["net_cash_flow"] for r in records) / float(len(records))

    def limits(self, world, months=None):
        """
        How much the bank would lend today, and which rule is holding it.

        Returns {"allowed", "property", "income", "limited_by", "appraisal"}.
        """
        months = int(months or self.terms["min_months"])
        rate = self.terms["interest_per_month"]
        appraisal = self.appraisal(world)

        # 1. The property limit: a share of the appraisal, less what is owed.
        property_limit = money(
            appraisal["total"] * self.terms["property_limit_share"] - self.debt()
        )
        property_limit = money(max(0.0, property_limit))

        # 2. The income check: installments after the new loan may not pass a
        #    share of the average net income. With no history, a flat limit.
        income = self.average_income(world)
        if income is None:
            income_limit = money(self.terms["starter_limit"])
            income_rule = STARTER_LIMIT
        else:
            room = (income * self.terms["income_limit_share"]
                    - self.monthly_installments())
            income_limit = money(max(0.0, amount_for(max(0.0, room), rate, months)))
            income_rule = INCOME_LIMIT

        allowed = money(min(property_limit, income_limit))
        limited_by = PROPERTY_LIMIT if property_limit <= income_limit else income_rule
        return {
            "allowed": allowed,
            "property": property_limit,
            "income": income_limit,
            "limited_by": limited_by,
            "appraisal": appraisal["total"],
            "debt": self.debt(),
            "monthly_installments": self.monthly_installments(),
        }

    # --------------------------------------------- step 3: making the loan

    def apply(self, world, amount, months):
        """
        Apply for a loan.

        In auto mode the formula answers now. In manual mode the request is
        saved as pending and the owner answers it from the admin window.
        Returns (request, message).
        """
        months = int(months)
        amount = money(amount)
        if amount <= 0:
            return (None, "A loan has to be for more than nothing")
        if not (self.terms["min_months"] <= months <= self.terms["max_months"]):
            return (None, "A loan runs for %d to %d months, not %d"
                    % (self.terms["min_months"], self.terms["max_months"], months))
        if self.pending() is not None:
            return (None, "The bank is still looking at an earlier request")

        limits = self.limits(world, months)
        allowed = money(min(amount, limits["allowed"]))

        request = Request(self._next_request_id, amount, months,
                          self.clock.day_of_run, allowed)
        self._next_request_id += 1
        self.requests.append(request)

        if self.mode == "auto":
            if allowed <= 0:
                self.reject(request, "the %s limit allows nothing today"
                            % limits["limited_by"])
                return (request, request.reason)
            self.approve(world, request, allowed, months,
                         "the formula allows %s" % _plain(allowed))
            return (request, request.reason)

        return (request, "The bank will answer within %d day(s)"
                % self.terms["manual_timeout_days"])

    def pending(self):
        for request in self.requests:
            if request.status == PENDING:
                return request
        return None

    def approve(self, world, request, amount, months=None, reason=""):
        """Grant a request. The money reaches cash at the moment of the decision."""
        amount = money(amount)
        months = int(months or request.months)
        if request.status != PENDING:
            return (False, "That request has already been answered")
        if amount <= 0:
            return self.reject(request, reason or "nothing was granted")

        loan = Loan(self._next_loan_id, amount, months,
                    self.terms["interest_per_month"], self.clock.day_of_run)
        self._next_loan_id += 1
        self.loans.append(loan)

        request.status = APPROVED
        request.granted = amount
        request.granted_months = months
        request.reason = reason
        request.decided_day = self.clock.day_of_run

        world.finance.earn(amount, "loan_received",
                           "loan %d: %s over %d months" % (loan.id, _plain(amount), months))
        return (True, "Approved %s over %d months, %s a month"
                % (_plain(amount), months, _plain(loan.installment)))

    def reject(self, request, reason=""):
        if request.status != PENDING:
            return (False, "That request has already been answered")
        request.status = REJECTED
        request.granted = money(0)
        request.reason = reason or "rejected"
        request.decided_day = self.clock.day_of_run
        return (True, "Rejected: %s" % request.reason)

    def repay(self, world, loan_id, amount):
        """Pay a loan down early. Allowed at any time with no fee."""
        loan = self.loan(loan_id)
        if loan is None:
            return (False, "There is no loan %r" % (loan_id,))
        if loan.closed:
            return (False, "Loan %d is already paid off" % loan.id)

        amount = money(min(money(amount), loan.balance))
        if amount <= 0:
            return (False, "Nothing to repay")
        paid, message = world.finance.spend(
            amount, "loan_principal", "early repayment on loan %d" % loan.id
        )
        if not paid:
            return (False, message)
        loan.balance = money(loan.balance - amount)
        if loan.balance <= 0:
            loan.closed = True
            return (True, "Loan %d is paid off" % loan.id)
        return (True, "Paid %s off loan %d, %s left"
                % (_plain(amount), loan.id, _plain(loan.balance)))

    def loan(self, loan_id):
        for loan in self.loans:
            if loan.id == loan_id:
                return loan
        return None

    # ------------------------------------------- step 4: the month end run

    def time_out_requests(self, world):
        """A manual request with no answer for too long is dealt with."""
        request = self.pending()
        if request is None:
            return None
        waited = self.clock.day_of_run - request.day
        if waited < self.terms["manual_timeout_days"]:
            return None
        if self.terms["manual_timeout_action"] == "formula":
            self.approve(world, request, request.formula_amount,
                         reason="no answer in time, the formula decided")
        else:
            self.reject(request, "no answer in time")
        return request

    def month_end(self, world):
        """
        Collect this month's installments, charge late fees, and seize if
        the farm has now missed two in a row.

        Returns a report of what happened, for the monthly record.
        """
        report = {"paid": money(0), "interest": money(0), "missed": [],
                  "late_fees": money(0), "seized": []}

        for loan in list(self.loans):
            if loan.closed:
                continue
            interest = loan.interest_due()
            due = loan.payment_due()
            loan.balance = money(loan.balance + interest)
            report["interest"] = money(report["interest"] + interest)

            # Interest first, then principal, so the ledger shows the split.
            interest_part = money(min(due, interest))
            principal_part = money(due - interest_part)
            short = world.finance.charge(
                interest_part, "loan_interest", "interest on loan %d" % loan.id
            )
            short = money(short + world.finance.charge(
                principal_part, "loan_principal", "installment on loan %d" % loan.id
            ))

            paid = money(due - short)
            loan.balance = money(max(0.0, loan.balance - paid))
            loan.payments_made += 1
            report["paid"] = money(report["paid"] + paid)

            if short > 0:
                loan.missed_in_a_row += 1
                report["missed"].append(loan.id)
                fee = money(short * self.terms["late_fee_share"])
                if fee:
                    world.finance.charge(fee, "late_fee", "late fee on loan %d" % loan.id)
                    report["late_fees"] = money(report["late_fees"] + fee)
            else:
                loan.missed_in_a_row = 0

            if loan.balance <= 0:
                loan.closed = True

        self.overdue = money(world.finance.overdue)

        if self._should_seize():
            seized = self.seize(world)
            if seized:
                report["seized"].append(seized)

        return report

    def _should_seize(self):
        limit = self.terms["missed_before_seizure"]
        return any(loan.missed_in_a_row >= limit
                   for loan in self.loans if not loan.closed)

    def seize(self, world):
        """
        Take the cheapest asset worth at least what is owed.

        Seizure never reduces the loan below zero: anything the asset is
        worth beyond the debt is paid back to the farm as cash.
        """
        owed = money(world.finance.overdue)
        if owed <= 0:
            return None

        choices = world.seizable_assets()
        if not choices:
            return None

        # The cheapest that covers the debt; if none does, the dearest one.
        covering = sorted((c for c in choices if c["value"] >= owed),
                          key=lambda c: (c["value"], c["name"]))
        chosen = covering[0] if covering else sorted(
            choices, key=lambda c: (-c["value"], c["name"])
        )[0]

        value = money(chosen["take"]())
        note = "seized the %s" % chosen["name"]
        world.finance.earn(value, "seizure_proceeds", note)

        # What the asset fetched clears the overdue first, then pays down
        # the loans. Anything still over stays with the farm as cash, which
        # is the specification's rule that seizure never takes more than
        # the debt.
        settled = world.finance.settle_overdue("loan_principal", note)
        left = money(value - settled)
        for loan in self.loans:
            if left <= 0:
                break
            if loan.closed:
                continue
            pay = money(min(left, loan.balance, world.finance.cash))
            if pay <= 0:
                continue
            world.finance.spend(pay, "loan_principal",
                                "%s, paid down loan %d" % (note, loan.id))
            loan.balance = money(loan.balance - pay)
            left = money(left - pay)
            if loan.balance <= 0:
                loan.closed = True

        for loan in self.loans:
            loan.missed_in_a_row = 0
        self.overdue = money(world.finance.overdue)

        record = {"asset": chosen["name"], "value": value,
                  "settled": settled, "returned": left,
                  "day": self.clock.day_of_run}
        self.seizures.append(record)
        return record

    # --------------------------------------------------------- bankruptcy

    def is_bankrupt(self, world):
        """
        Debt above a multiple of the appraisal, and the farm cannot pay.

        Both halves matter: a large loan against a large farm is not
        bankruptcy, and an overdue coin against a solvent farm is not
        either.
        """
        if world.finance.overdue <= 0:
            return False
        appraisal = self.appraisal(world)["total"]
        ceiling = appraisal * self.terms["bankruptcy_debt_multiple"]
        return self.debt() > ceiling

    # ------------------------------------------------------------ reading

    def next_installment(self):
        return money(sum(loan.payment_due() for loan in self.loans if not loan.closed))

    def observe(self, world):
        limits = self.limits(world)
        return {
            "loans": [loan.observe() for loan in self.loans if not loan.closed],
            "appraisal": limits["appraisal"],
            "borrow_limit": limits["allowed"],
            "limited_by": limits["limited_by"],
            "debt": self.debt(),
            "overdue": money(world.finance.overdue),
            "next_installment": self.next_installment(),
            "mode": self.mode,
            "requests": [r.observe() for r in self.requests[-5:]],
        }

    def inspect(self, world):
        out = self.observe(world)
        out["appraisal_parts"] = self.appraisal(world)
        out["limits"] = self.limits(world)
        out["seizures"] = list(self.seizures)
        out["closed_loans"] = [l.observe() for l in self.loans if l.closed]
        return out

    def __repr__(self):
        return "<Bank %d loan(s) %s owed>" % (
            len([l for l in self.loans if not l.closed]), self.debt()
        )


def _plain(amount):
    from engine.finance import _plain as plain
    return plain(amount)
