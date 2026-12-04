"""Synthetic inputs with explicit dates; amounts match the small driver fixture."""
from datetime import date
from xborder.bank_operating import operating_inputs


def rows(end=2025):
    main, income = [], []
    for year in range(end-7, end+1):
        for month, day, nim in [(3,31,2.2), (6,30,2.0), (9,30,2.1), (12,31,2.0)]:
            period = f"{year}-{month:02d}-{day}"
            known = f"{year+1}-03-28" if month == 12 else f"{year}-{month+1:02d}-28"
            row = dict(REPORT_DATE=period, NOTICE_DATE=known, UPDATE_DATE=known,
                GROSSLOANS=350., NET_INTEREST_MARGIN=nim, NONPERLOAN=1.2,
                NON_PERFORMING_LOAN=4.2, TOTALDEPOSITS=400, LOAN_PROVISION_RATIO=None, RISK_COVERAGE=None)
            main.append(row)
            income.append(dict(REPORT_DATE=period, NOTICE_DATE=known, UPDATE_DATE=known,
                CREDIT_IMPAIRMENT_LOSS=(.008+(end-year)*.001)*350*month/12,
                CREDIT_IMPAIRMENT_LOSS_YOY=-5, INTEREST_EXPENSE=10*month/12))
    return main, income


def inputs(end=2025):
    main, income = rows(end)
    return operating_inputs(main, income, date(end+1, 4, 1))
