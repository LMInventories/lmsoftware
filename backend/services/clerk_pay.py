"""
services/clerk_pay.py
─────────────────────
What a clerk is paid for a job, from the tariff rules set in Settings > Clerk pay.

A rule can be blanket (everyone) or aimed at one person, a role, a client, a job type or a
range of bedrooms. When several rules match a job the most specific one wins:
person > role > client > job type > bedrooms, and the newest rule breaks any tie.

Methods:
  fixed      pay a flat amount per job
  percent    pay a percentage of the job's fee
  fee_minus  pay the fee less a flat amount (the master sheet's "fee minus £5 office fee")
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from services.billing import money

METHODS = ('fixed', 'percent', 'fee_minus')

_WEIGHTS = {'user': 1000, 'role': 500, 'client': 100, 'job': 40, 'beds': 20}

# The sheet took £5 off every job, whoever did it; new databases start with the same rule.
DEFAULT_OFFICE_FEE = 5


def _matches(rule, user, client_id, job, beds) -> Optional[int]:
    """Specificity score if the rule applies to this job, else None."""
    score = 0
    if rule.user_id is not None:
        if user is None or rule.user_id != user.id:
            return None
        score += _WEIGHTS['user']
    if rule.role is not None:
        if user is None or rule.role != user.role:
            return None
        score += _WEIGHTS['role']
    if rule.client_id is not None:
        if rule.client_id != client_id:
            return None
        score += _WEIGHTS['client']
    if rule.job is not None:
        if rule.job != job:
            return None
        score += _WEIGHTS['job']
    size = beds or 0
    if rule.min_beds is not None or rule.max_beds is not None:
        if rule.min_beds is not None and size < rule.min_beds:
            return None
        if rule.max_beds is not None and size > rule.max_beds:
            return None
        score += _WEIGHTS['beds']
    return score


def best_rule(rules, user, client_id, job, beds):
    best, best_key = None, None
    for rule in rules:
        score = _matches(rule, user, client_id, job, beds)
        if score is None:
            continue
        key = (score, rule.id or 0)
        if best_key is None or key > best_key:
            best, best_key = rule, key
    return best


def pay_for(rule, fee) -> Optional[Decimal]:
    """The clerk's pay under `rule` for a job of `fee`; None when there is no fee or no rule."""
    if rule is None or fee is None:
        return None
    amount, fee = Decimal(str(rule.amount or 0)), Decimal(str(fee))
    if rule.method == 'fixed':
        return money(amount)
    if rule.method == 'percent':
        return money(fee * amount / Decimal(100))
    if rule.method == 'fee_minus':
        return money(max(fee - amount, Decimal(0)))
    return None


def clerk_pay(rules, user, client_id, job, beds, fee) -> Optional[Decimal]:
    return pay_for(best_rule(rules, user, client_id, job, beds), fee)


def seed_default_rule() -> bool:
    """Create the sheet's blanket rule (fee minus the £5 office fee) if there are no rules at all."""
    from models import db, ClerkTariffRule
    if ClerkTariffRule.query.first() is not None:
        return False
    db.session.add(ClerkTariffRule(method='fee_minus', amount=DEFAULT_OFFICE_FEE,
                                   note='Everyone: fee less the office fee (as the master sheet did)'))
    db.session.commit()
    return True
