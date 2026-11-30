"""Evidence-based statement normalization, separate from valuation formulas."""
from .pit import finite
from .providers.eastmoney import _DEBT_COLUMNS


def reconstructed_debt(balance):
    """Accept explicit debt, or prove zero by a disjoint liability reconciliation.

    Null debt cells alone never imply zero. Only a fully reconciled reported
    liability total with identified non-borrowing items permits derived zero.
    Deposits retain the existing provider's operating-liability classification.
    """
    explicit = [balance[k] for k in _DEBT_COLUMNS if finite(balance.get(k))]
    if explicit:
        return sum(explicit), '已列示借款/债券/租赁字段之和，沿用提供器口径'
    items = ['ADVANCE_RECEIVABLES', 'CONTRACT_LIAB', 'STAFF_SALARY_PAYABLE',
             'TAX_PAYABLE', 'ACCEPT_DEPOSIT_INTERBANK', 'CURRENT_LIAB_OTHER',
             'OTHER_CURRENT_LIAB', 'SPECIAL_PAYABLE',
             'DEFER_INCOME', 'DEFER_TAX_LIAB', 'PREDICT_LIAB',
             'OTHER_NONCURRENT_LIAB', 'NONCURRENT_LIAB_OTHER']
    if not finite(balance.get('CURRENT_LIAB_OTHER')):
        items.append('ACCRUED_EXPENSE')
    items += (['NOTE_ACCOUNTS_PAYABLE'] if finite(balance.get('NOTE_ACCOUNTS_PAYABLE'))
              else ['ACCOUNTS_PAYABLE', 'NOTE_PAYABLE'])
    items += (['TOTAL_OTHER_PAYABLE'] if finite(balance.get('TOTAL_OTHER_PAYABLE'))
              else ['OTHER_PAYABLE', 'INTEREST_PAYABLE', 'DIVIDEND_PAYABLE'])
    components = {k: balance[k] for k in items if finite(balance.get(k))}
    total = balance.get('TOTAL_LIABILITIES')
    if components and finite(total) and abs(total-sum(components.values())) <= .02:
        return 0., '负债合计与不含借款项目逐项勾稽，剩余为零：' + ','.join(components)
    return None, '借款字段为空且非借款负债不能完整勾稽，未将空值填零'
