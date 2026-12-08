import math
from collections import defaultdict

from creiq.underwriting.finance import edate, pmt, remaining_balance, xirr
from creiq.underwriting.inputs import BudgetLine, DealInputs

_LOAN_BASED = {"pct_loan", "loan_origination", "recordation_dot", "construction_interest"}
_CATEGORIES = ("acquisition", "soft", "hard", "ffe", "financing", "contingency", "developer_fee")
_EXIT_CHANGES = (-0.005, -0.0025, 0.0, 0.0025, 0.005)
_NOI_CHANGES = (-0.1, -0.05, 0.0, 0.05, 0.1)


def _ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def _retail_lc_total(inputs: DealInputs) -> float:
    total = 0.0
    for bay in inputs.retail_bays:
        rent_y1 = bay.sf * bay.rent_psf
        if bay.escalation == 0:
            rent_over_term = rent_y1 * bay.term_years
        else:
            rent_over_term = rent_y1 * ((1 + bay.escalation) ** bay.term_years - 1) / bay.escalation
        total += rent_over_term * bay.lc_rate
    return total


def _line_qty_rate(
    line: BudgetLine,
    inputs: DealInputs,
    program: dict,
    subtotals: dict[str, float],
    loan: float = 0.0,
) -> tuple[float, float]:
    basis = line.basis
    land_price = inputs.acquisition.land_price
    if basis == "lump_sum":
        return line.qty if line.qty is not None else 1.0, line.rate or 0.0
    if basis == "per_gsf":
        return program["gsf"], line.rate or 0.0
    if basis == "per_unit":
        return program["units"], line.rate or 0.0
    if basis == "per_retail_sf":
        return program["retail_sf"], line.rate or 0.0
    if basis == "per_month":
        return float(inputs.timing.construction_months), line.rate or 0.0
    if basis == "pct_price":
        return land_price, line.rate or 0.0
    if basis == "purchase_price":
        return 1.0, land_price
    if basis == "transfer_taxes":
        above_threshold = land_price > inputs.acquisition.yield_threshold
        rate = inputs.acquisition.buyer_share_taxes * (
            inputs.acquisition.state_transfer_rate
            + inputs.acquisition.city_transfer_rate
            * (1 + inputs.acquisition.yield_surcharge_transfer if above_threshold else 1)
            + inputs.acquisition.recordation_rate
            * (1 + inputs.acquisition.yield_surcharge_recordation if above_threshold else 1)
        )
        return land_price, rate
    if basis == "brokerage":
        return land_price, inputs.acquisition.brokerage_pct * inputs.acquisition.buyer_share_brokerage
    if basis == "re_tax_during_construction":
        rate = (
            inputs.taxes.predevelopment_assessed_value
            * (inputs.taxes.city_rate + inputs.taxes.state_rate)
            / 12
        )
        return float(inputs.timing.construction_months), rate
    if basis == "retail_ti":
        rate = (
            sum(bay.sf * bay.ti_psf for bay in inputs.retail_bays) / program["retail_sf"]
            if program["retail_sf"]
            else 0.0
        )
        return program["retail_sf"], rate
    if basis == "retail_lc":
        rate = _retail_lc_total(inputs) / program["retail_sf"] if program["retail_sf"] else 0.0
        return program["retail_sf"], rate
    if basis == "pct_hard":
        return subtotals.get("hard", 0.0), line.rate or 0.0
    if basis == "pct_trade":
        return subtotals.get("trade_base", 0.0), line.rate or 0.0
    if basis == "pct_soft":
        return subtotals.get("soft", 0.0), line.rate or 0.0
    if basis == "pct_hard_soft_ffe":
        return (
            subtotals.get("hard", 0.0) + subtotals.get("soft", 0.0) + subtotals.get("ffe", 0.0),
            line.rate or 0.0,
        )
    if basis == "pct_loan":
        return loan, line.rate or 0.0
    if basis == "loan_origination":
        return loan, inputs.construction_loan.origination_fee
    if basis == "recordation_dot":
        rate = inputs.acquisition.recordation_rate * (1 + inputs.acquisition.yield_surcharge_recordation)
        return loan, rate
    if basis == "construction_interest":
        rate = (
            (inputs.construction_loan.index_rate + inputs.construction_loan.spread)
            * inputs.timing.construction_months
            / 12
            * inputs.construction_loan.avg_outstanding
        )
        return loan, rate
    if basis == "predevelopment_loan":
        return line.qty or 0.0, line.rate or 0.0
    raise ValueError(f"unsupported budget basis: {basis}")


def _program(inputs: DealInputs) -> dict:
    units = sum(unit.units for unit in inputs.unit_mix)
    beds = sum(unit.units * unit.beds_per_unit for unit in inputs.unit_mix)
    res_nsf = sum(unit.units * unit.nsf_per_unit for unit in inputs.unit_mix)
    retail_sf = sum(bay.sf for bay in inputs.retail_bays)
    spaces = sum(parking.spaces for parking in inputs.parking)
    revenue_area = retail_sf + res_nsf
    return {
        "units": units,
        "beds": beds,
        "res_nsf": res_nsf,
        "retail_sf": retail_sf,
        "parking_spaces": spaces,
        "gsf": inputs.program.gsf,
        "covered_parking_sf": inputs.program.covered_parking_sf,
        "pro_rata": retail_sf / revenue_area if revenue_area else 0.0,
    }


def _budget(inputs: DealInputs, program: dict) -> tuple[dict, float, float, float]:
    subtotals: dict[str, float | list] = {"hard_lines": []}
    resolved: dict[str, dict] = {}
    grouped: dict[str, list[BudgetLine]] = defaultdict(list)
    for line in inputs.budget:
        grouped[line.category].append(line)

    for line in grouped["acquisition"]:
        qty, rate = _line_qty_rate(line, inputs, program, subtotals)
        resolved[line.wbs] = {"line": line, "qty": qty, "rate": rate, "amount": qty * rate}

    hard_lines = grouped["hard"]
    for line in hard_lines:
        if line.basis == "pct_trade":
            continue
        qty, rate = _line_qty_rate(line, inputs, program, subtotals)
        amount = qty * rate
        resolved[line.wbs] = {"line": line, "qty": qty, "rate": rate, "amount": amount}
        subtotals["hard_lines"].append({"amount": amount, "in_trade_base": line.in_trade_base})
    subtotals["trade_base"] = sum(
        row["amount"] for row in subtotals["hard_lines"] if row["in_trade_base"]
    )
    for line in hard_lines:
        if line.basis == "pct_trade":
            qty, rate = _line_qty_rate(line, inputs, program, subtotals)
            amount = qty * rate
            resolved[line.wbs] = {"line": line, "qty": qty, "rate": rate, "amount": amount}
            subtotals["hard_lines"].append({"amount": amount, "in_trade_base": line.in_trade_base})
    subtotals["hard"] = sum(
        row["amount"] for row in resolved.values() if row["line"].category == "hard"
    )

    for line in grouped["soft"]:
        qty, rate = _line_qty_rate(line, inputs, program, subtotals)
        resolved[line.wbs] = {"line": line, "qty": qty, "rate": rate, "amount": qty * rate}
    subtotals["soft"] = sum(
        row["amount"] for row in resolved.values() if row["line"].category == "soft"
    )

    for line in grouped["ffe"]:
        qty, rate = _line_qty_rate(line, inputs, program, subtotals)
        resolved[line.wbs] = {"line": line, "qty": qty, "rate": rate, "amount": qty * rate}
    subtotals["ffe"] = sum(
        row["amount"] for row in resolved.values() if row["line"].category == "ffe"
    )

    for category in ("contingency", "developer_fee"):
        for line in grouped[category]:
            qty, rate = _line_qty_rate(line, inputs, program, subtotals)
            resolved[line.wbs] = {"line": line, "qty": qty, "rate": rate, "amount": qty * rate}
        subtotals[category] = sum(
            row["amount"] for row in resolved.values() if row["line"].category == category
        )

    for line in grouped["financing"]:
        if line.basis in _LOAN_BASED:
            continue
        qty, rate = _line_qty_rate(line, inputs, program, subtotals)
        resolved[line.wbs] = {"line": line, "qty": qty, "rate": rate, "amount": qty * rate}

    costs_before_loan = sum(
        row["amount"] for row in resolved.values() if row["line"].basis not in _LOAN_BASED
    )
    loan_cost_factor = sum(
        _line_qty_rate(line, inputs, program, subtotals)[1]
        for line in inputs.budget
        if line.basis in _LOAN_BASED
    )
    denominator = 1 - inputs.construction_loan.ltc * loan_cost_factor
    if denominator <= 0:
        raise ValueError("loan-based budget costs make total development cost undefined")
    tdc = costs_before_loan / denominator
    construction_loan = inputs.construction_loan.ltc * tdc

    for line in inputs.budget:
        if line.wbs in resolved:
            continue
        qty, rate = _line_qty_rate(line, inputs, program, subtotals, construction_loan)
        resolved[line.wbs] = {"line": line, "qty": qty, "rate": rate, "amount": qty * rate}

    by_category = {category: 0.0 for category in _CATEGORIES}
    lines = []
    for line in inputs.budget:
        row = resolved[line.wbs]
        amount = row["amount"]
        by_category[line.category] += amount
        lines.append(
            {
                "wbs": line.wbs,
                "name": line.name,
                "category": line.category,
                "timing": line.timing,
                "basis": line.basis,
                "qty": row["qty"],
                "rate": row["rate"],
                "amount": amount,
                "pct_tdc": _ratio(amount, tdc),
            }
        )
    equity = tdc - construction_loan
    return (
        {"lines": lines, "by_category": by_category, "tdc": tdc},
        costs_before_loan,
        loan_cost_factor,
        equity,
    )


def _nmtc(inputs: DealInputs) -> dict:
    schedule = []
    sale_date = edate(inputs.timing.start_date, inputs.timing.construction_months + 12 * inputs.timing.sale_year)
    counted_total = 0.0
    for year, rate in enumerate(inputs.nmtc.rates, start=1):
        date = edate(inputs.timing.start_date, inputs.nmtc.qei_month + 12 * (year - 1))
        credit = inputs.nmtc.qei * rate
        counted = 0.0
        if inputs.nmtc.enabled and date <= sale_date:
            counted = credit * inputs.nmtc.share_counted
            if year == 1:
                counted -= inputs.nmtc.transaction_costs
        counted_total += counted
        schedule.append({"year": year, "date": date.isoformat(), "rate": rate, "credit": credit, "counted": counted})
    return {"schedule": schedule, "counted_total": counted_total}


def _draw(inputs: DealInputs, budget: dict, construction_loan: float, equity: float) -> dict:
    months = inputs.timing.construction_months
    construction_rate = inputs.construction_loan.index_rate + inputs.construction_loan.spread
    balance = 0.0
    cumulative_equity = 0.0
    modeled_interest = 0.0
    peak_balance = 0.0
    draws = []

    def scurve_cumulative(month: int) -> float:
        return 1.0 if month >= months else (1 - math.cos(math.pi * month / months)) / 2

    for month in range(months + 1):
        costs = 0.0
        unlevered_cost = 0.0
        for line in budget["lines"]:
            if line["timing"] == "I":
                continue
            if line["timing"] == "C":
                fraction = 1.0 if month == 0 else 0.0
            elif line["timing"] == "L":
                fraction = 1 / months if 1 <= month <= months else 0.0
            elif line["timing"] == "S":
                fraction = scurve_cumulative(month) - scurve_cumulative(month - 1) if month > 0 else 0.0
            else:
                fraction = 1.0 if month == months else 0.0
            costs += line["amount"] * fraction
            if line["category"] != "financing":
                unlevered_cost += line["amount"] * fraction
        equity_draw = max(0.0, min(costs, equity - cumulative_equity))
        cumulative_equity += equity_draw
        loan_draw = costs - equity_draw
        interest = balance * construction_rate / 12 if month > 0 else 0.0
        balance += loan_draw + interest
        modeled_interest += interest
        peak_balance = max(peak_balance, balance)
        draws.append(
            {
                "month": month,
                "date": edate(inputs.timing.start_date, month).isoformat(),
                "costs": costs,
                "equity": equity_draw,
                "loan_draw": loan_draw,
                "interest": interest,
                "balance": balance,
                "unlevered_cost": unlevered_cost,
            }
        )
    budget_interest = sum(line["amount"] for line in budget["lines"] if line["timing"] == "I")
    denominator = construction_loan * construction_rate * months / 12
    return {
        "months": draws,
        "modeled_interest": modeled_interest,
        "budget_interest": budget_interest,
        "cushion": budget_interest - modeled_interest,
        "unlevered_costs": sum(row["unlevered_cost"] for row in draws),
        "implied_avg_balance": _ratio(modeled_interest, denominator),
        "peak_balance": peak_balance,
    }


def _debt(inputs: DealInputs, cfbds_y2: float, stabilized_value: float, construction_loan: float) -> dict:
    terms = inputs.permanent_loan
    rate = terms.index_rate + terms.spread
    constant = pmt(rate / 12, terms.amort_years * 12, -1) * 12
    loan_ltv = terms.max_ltv * stabilized_value
    loan_dscr = cfbds_y2 / terms.min_dscr / constant if terms.min_dscr and constant else None
    loan_dy = cfbds_y2 / terms.min_debt_yield if terms.min_debt_yield else None
    loan_limits = [("Loan-To-Value", loan_ltv)]
    if loan_dscr is not None:
        loan_limits.append(("Debt Service Coverage", loan_dscr))
    if loan_dy is not None:
        loan_limits.append(("Debt Yield", loan_dy))
    constraint, sized_loan = min(loan_limits, key=lambda limit: limit[1])
    loan = max(0.0, sized_loan)
    costs = loan * terms.cost_pct
    net_refi = loan - costs - construction_loan
    monthly_payment = pmt(rate / 12, terms.amort_years * 12, -loan)
    schedule = []
    begin = 0.0
    for year in range(1, 13):
        loan_year = year - 1
        amort_months = min(max(0, loan_year - terms.io_years) * 12, terms.amort_years * 12)
        end = max(0.0, remaining_balance(loan, rate / 12, monthly_payment, amort_months))
        debt_service = (
            0.0
            if begin == 0.0 or loan_year < 1
            else loan * rate
            if loan_year <= terms.io_years
            else monthly_payment * 12
        )
        principal = max(0.0, begin - end) if loan_year >= 1 else 0.0
        interest = max(0.0, debt_service - principal) if loan_year >= 1 else 0.0
        schedule.append(
            {
                "year": year,
                "loan_year": loan_year,
                "begin": begin,
                "debt_service": debt_service,
                "interest": interest,
                "principal": principal,
                "end": end,
            }
        )
        begin = end
    return {
        "uw_cf": cfbds_y2,
        "value": stabilized_value,
        "rate": rate,
        "amort_years": terms.amort_years,
        "io_years": terms.io_years,
        "constant": constant,
        "loan_ltv": loan_ltv,
        "loan_dscr": loan_dscr,
        "loan_dy": loan_dy,
        "loan": loan,
        "constraint": constraint,
        "costs": costs,
        "payoff": construction_loan,
        "net_refi": net_refi,
        "monthly_payment": monthly_payment,
        "ltv": _ratio(loan, stabilized_value),
        "dscr_y2": _ratio(cfbds_y2, schedule[1]["debt_service"]),
        "debt_yield": _ratio(cfbds_y2, loan),
        "schedule": schedule,
    }


def _pro_forma(
    inputs: DealInputs,
    program: dict,
    tdc: float,
    construction_loan: float,
    debt: dict,
    nmtc: dict,
) -> list[dict]:
    units = program["units"]
    retail_sf = program["retail_sf"]
    pro_rata = program["pro_rata"]
    construction_rate = inputs.construction_loan.index_rate + inputs.construction_loan.spread
    assessed_value = inputs.taxes.assessment_ratio_of_tdc * tdc
    retained_credit_by_year: dict[int, float] = {}
    credit_horizon = max(11, inputs.taxes.abatement_years)
    annual: list[dict] = []
    for year in range(1, 13):
        income_factor = (1 + inputs.revenue.income_escalation) ** (year - 1)
        expense_factor = (1 + inputs.opex.expense_escalation) ** (year - 1)
        year_end = edate(inputs.timing.start_date, inputs.timing.construction_months + 12 * year)
        residential_gpr = sum(unit.units * unit.monthly_rent * 12 for unit in inputs.unit_mix) * income_factor
        res_vacancy_rate = (
            inputs.revenue.res_vacancy_year1 if year == 1 else inputs.revenue.res_vacancy_stabilized
        )
        residential_vacancy = -residential_gpr * res_vacancy_rate
        collection_loss = -residential_gpr * inputs.revenue.res_collection_loss
        other_income = units * inputs.revenue.other_income_per_unit * income_factor
        net_residential = residential_gpr + residential_vacancy + collection_loss + other_income

        retail_base = sum(bay.sf * bay.rent_psf for bay in inputs.retail_bays) * income_factor
        retail_vacancy_rate = (
            inputs.revenue.retail_vacancy_year1 if year == 1 else inputs.revenue.retail_vacancy_stabilized
        )
        retail_vacancy = -retail_base * retail_vacancy_rate
        re_tax_gross = assessed_value * (inputs.taxes.city_rate + inputs.taxes.state_rate) * expense_factor
        abatement_credit = (
            -(
                inputs.taxes.abatement_pct
                * inputs.taxes.city_rate
                * max(0.0, assessed_value - inputs.taxes.predevelopment_assessed_value)
                * expense_factor
            )
            if year <= inputs.taxes.abatement_years
            else 0.0
        )
        recovery_base = pro_rata * (re_tax_gross + abatement_credit) + retail_sf * (
            inputs.opex.insurance_retail_psf + inputs.opex.retail_cam_psf
        ) * expense_factor
        retail_recoveries = recovery_base * (1 - retail_vacancy_rate) + (
            inputs.opex.management_fee_recovery_share
            * inputs.opex.management_fee_pct
            * (retail_base + retail_vacancy + recovery_base * (1 - retail_vacancy_rate))
        )
        net_retail = retail_base + retail_vacancy + retail_recoveries

        parking_gross = 0.0
        parking_vacancy = 0.0
        for parking in inputs.parking:
            periods = parking.periods_per_year
            revenue = parking.spaces * parking.rate * periods
            if parking.basis == "hourly":
                revenue *= parking.paid_hours_per_day or 0.0
            revenue *= income_factor
            parking_gross += revenue
            vacancy_rate = parking.vacancy_year1 if year == 1 else parking.vacancy_stabilized
            parking_vacancy -= revenue * vacancy_rate
        net_parking = parking_gross + parking_vacancy
        egi = net_residential + net_retail + net_parking

        payroll = units * inputs.opex.payroll_per_unit * expense_factor
        repairs = units * inputs.opex.repairs_per_unit * expense_factor
        turnover = units * inputs.opex.turnover_per_unit * expense_factor
        contract_services = units * inputs.opex.contract_services_per_unit * expense_factor
        utilities = units * inputs.opex.utilities_per_unit * expense_factor
        ga = units * inputs.opex.ga_per_unit * expense_factor
        marketing = (
            inputs.opex.marketing_initial
            if year < inputs.opex.marketing_stepdown_year
            else inputs.opex.marketing_after
        )
        management_fee = inputs.opex.management_fee_pct * egi
        insurance = (
            units * inputs.opex.insurance_res_per_unit + retail_sf * inputs.opex.insurance_retail_psf
        ) * expense_factor
        retail_cam = retail_sf * inputs.opex.retail_cam_psf * expense_factor
        parking_opex = inputs.opex.parking_opex_pct * net_parking
        parking_tax = inputs.opex.parking_tax_pct * net_parking
        total_opex = (
            payroll
            + repairs
            + turnover
            + contract_services
            + utilities
            + ga
            + marketing
            + management_fee
            + insurance
            + retail_cam
            + parking_opex
            + parking_tax
            + re_tax_gross
            + abatement_credit
        )
        noi = egi - total_opex
        retained_credit = -abatement_credit * (1 - pro_rata * (1 - retail_vacancy_rate))
        retained_credit_by_year[year] = retained_credit
        unabated_noi = noi - retained_credit
        reserves = -units * inputs.opex.reserves_per_unit * expense_factor
        cfbds = noi + reserves
        construction_interest = -construction_loan * construction_rate if year == 1 else 0.0
        debt_service = -debt["schedule"][year - 1]["debt_service"]
        cfads = cfbds + construction_interest + debt_service
        refi_proceeds = debt["net_refi"] if year == 1 else 0.0
        annual.append(
            {
                "year": year,
                "year_end": year_end.isoformat(),
                "res_gpr": residential_gpr,
                "res_vacancy": residential_vacancy,
                "collection_loss": collection_loss,
                "other_income": other_income,
                "net_residential": net_residential,
                "retail_base": retail_base,
                "retail_vacancy": retail_vacancy,
                "retail_recoveries": retail_recoveries,
                "net_retail": net_retail,
                "parking_gross": parking_gross,
                "parking_vacancy": parking_vacancy,
                "net_parking": net_parking,
                "egi": egi,
                "payroll": payroll,
                "repairs": repairs,
                "turnover": turnover,
                "contract_services": contract_services,
                "utilities": utilities,
                "ga": ga,
                "marketing": marketing,
                "management_fee": management_fee,
                "insurance": insurance,
                "retail_cam": retail_cam,
                "parking_opex": parking_opex,
                "parking_tax": parking_tax,
                "re_tax_gross": re_tax_gross,
                "abatement_credit": abatement_credit,
                "total_opex": total_opex,
                "opex_per_unit": _ratio(total_opex, units),
                "noi": noi,
                "retained_credit": retained_credit,
                "unabated_noi": unabated_noi,
                "opex_ratio": _ratio(total_opex, egi),
                "reserves": reserves,
                "cfbds": cfbds,
                "construction_interest": construction_interest,
                "perm_debt_service": debt_service,
                "cfads": cfads,
                "refi_proceeds": refi_proceeds,
            }
        )

    for credit_year in range(13, credit_horizon + 1):
        expense_factor = (1 + inputs.opex.expense_escalation) ** (credit_year - 1)
        abatement_credit = -(
            inputs.taxes.abatement_pct
            * inputs.taxes.city_rate
            * max(0.0, assessed_value - inputs.taxes.predevelopment_assessed_value)
            * expense_factor
        )
        retained_credit_by_year[credit_year] = -abatement_credit * (
            1 - pro_rata * (1 - inputs.revenue.retail_vacancy_stabilized)
        )

    for row in annual:
        year = row["year"]
        forward_noi = annual[year]["unabated_noi"] if year < 12 else None
        pv_credit = sum(
            retained_credit_by_year[credit_year]
            / (1 + inputs.valuation.credit_discount_rate) ** (credit_year - year)
            for credit_year in range(year + 1, credit_horizon + 1)
        )
        row["forward_noi"] = forward_noi
        row["pv_credit"] = pv_credit
        row["value_exit"] = (
            forward_noi / inputs.valuation.exit_cap + pv_credit if forward_noi is not None else None
        )
        row["value_stabilized"] = (
            forward_noi / inputs.valuation.stabilized_cap + pv_credit if forward_noi is not None else None
        )
        row["net_sale"] = (
            row["value_exit"] * (1 - inputs.valuation.cost_of_sale)
            if year == inputs.timing.sale_year
            else 0.0
        )
        row["loan_payoff"] = (
            -debt["schedule"][year - 1]["end"] if year == inputs.timing.sale_year else 0.0
        )
        row["levered_cf"] = (
            row["cfads"] + row["refi_proceeds"] if year <= inputs.timing.sale_year else 0.0
        ) + row["net_sale"] + row["loan_payoff"]
        row["unlevered_cf"] = (
            row["cfbds"] if year <= inputs.timing.sale_year else 0.0
        ) + row["net_sale"]
        denominator = -(row["construction_interest"] + row["perm_debt_service"])
        row["dscr"] = _ratio(row["cfbds"], denominator) if denominator > 0 else None
        balance_begin = debt["schedule"][year - 1]["begin"]
        debt_balance = construction_loan if year == 1 else balance_begin
        row["debt_yield"] = _ratio(row["cfbds"], debt_balance)
        row["cash_on_cash"] = _ratio(row["cfads"], debt["equity"] if "equity" in debt else 0.0)
    return annual


def _return_metrics(flows: list[dict]) -> dict:
    levered = [row["levered"] for row in flows]
    unlevered = [row["unlevered"] for row in flows]
    dates = [row["date_obj"] for row in flows]
    equity_invested = -sum(value for value in levered if value < 0)
    distributions = sum(value for value in levered if value > 0)
    return {
        "unlevered_irr": xirr(unlevered, dates),
        "levered_irr": xirr(levered, dates),
        "equity_invested": equity_invested,
        "distributions": distributions,
        "multiple": _ratio(distributions, equity_invested),
        "net_profit": distributions - equity_invested,
    }


def _returns(inputs: DealInputs, draw: dict, annual: list[dict], nmtc: dict, equity: float) -> dict:
    flows = []
    for row in draw["months"]:
        flows.append(
            {
                "label": f"Construction month {row['month']}",
                "kind": "construction",
                "date_obj": edate(inputs.timing.start_date, row["month"]),
                "unlevered": -row["unlevered_cost"],
                "levered": -row["equity"],
            }
        )
    for row in annual[:11]:
        flows.append(
            {
                "label": f"Operating year {row['year']}",
                "kind": "operating",
                "date_obj": edate(inputs.timing.start_date, inputs.timing.construction_months + 12 * row["year"]),
                "unlevered": row["unlevered_cf"],
                "levered": row["levered_cf"],
            }
        )
    for row in nmtc["schedule"]:
        flows.append(
            {
                "label": f"NMTC year {row['year']}",
                "kind": "nmtc",
                "date_obj": edate(inputs.timing.start_date, inputs.nmtc.qei_month + 12 * (row["year"] - 1)),
                "unlevered": row["counted"],
                "levered": row["counted"],
            }
        )
    base_metrics = _return_metrics(flows)
    non_nmtc = [row for row in flows if row["kind"] != "nmtc"]
    unlevered_pre = xirr([row["unlevered"] for row in non_nmtc], [row["date_obj"] for row in non_nmtc])
    levered_pre = xirr([row["levered"] for row in non_nmtc], [row["date_obj"] for row in non_nmtc])
    sale_year = inputs.timing.sale_year
    avg_cash_on_cash = _ratio(
        sum(row["cfads"] for row in annual[1:sale_year]),
        (sale_year - 1) * equity,
    )

    exit_scenarios = []
    for change in _EXIT_CHANGES:
        cap = inputs.valuation.exit_cap + change
        if cap <= 0:
            exit_scenarios.append(
                {
                    "change": change,
                    "cap": cap,
                    "levered_irr": None,
                    "multiple": None,
                    "unlevered_irr": None,
                }
            )
            continue
        scenario_flows = [
            {
                **row,
                "unlevered": row["unlevered"],
                "levered": row["levered"],
            }
            for row in flows
        ]
        for row in annual[:11]:
            year = row["year"]
            net_sale = (
                (row["forward_noi"] / cap + row["pv_credit"]) * (1 - inputs.valuation.cost_of_sale)
                if year == sale_year
                else 0.0
            )
            payoff = row["loan_payoff"] if year == sale_year else 0.0
            levered_cf = (
                row["cfads"] + row["refi_proceeds"] if year <= sale_year else 0.0
            ) + net_sale + payoff
            unlevered_cf = (row["cfbds"] if year <= sale_year else 0.0) + net_sale
            scenario_row = next(
                flow
                for flow in scenario_flows
                if flow["kind"] == "operating" and flow["label"] == f"Operating year {year}"
            )
            scenario_row["levered"] = levered_cf
            scenario_row["unlevered"] = unlevered_cf
        metrics = _return_metrics(scenario_flows)
        exit_scenarios.append(
            {
                "change": change,
                "cap": cap,
                "levered_irr": metrics["levered_irr"],
                "multiple": metrics["multiple"],
                "unlevered_irr": metrics["unlevered_irr"],
            }
        )

    serialized_flows = [
        {
            "label": row["label"],
            "kind": row["kind"],
            "date": row["date_obj"].isoformat(),
            "unlevered": row["unlevered"],
            "levered": row["levered"],
        }
        for row in flows
    ]
    return {
        **base_metrics,
        "unlevered_irr_pre_nmtc": unlevered_pre,
        "levered_irr_pre_nmtc": levered_pre,
        "avg_cash_on_cash": avg_cash_on_cash,
        "flows": serialized_flows,
        "exit_cap": exit_scenarios,
    }


def _sensitivity(inputs: DealInputs, summary: dict, year1: dict, year2: dict) -> dict:
    stab_cap = inputs.valuation.stabilized_cap
    net_tdc = summary["net_tdc"]
    units = summary["units"]
    land_price = inputs.acquisition.land_price
    unabated_noi = year2["unabated_noi"]
    noi = year2["noi"]
    pv_credit = year1["pv_credit"]
    profit_values = []
    for cap_change in _EXIT_CHANGES:
        cap = stab_cap + cap_change
        profit_values.append(
            [None] * len(_NOI_CHANGES)
            if cap <= 0 or net_tdc <= 0
            else [
                (unabated_noi * (1 + noi_change) / cap + pv_credit - net_tdc) / net_tdc
                for noi_change in _NOI_CHANGES
            ]
        )
    yield_values = []
    for cost_change in _NOI_CHANGES:
        denominator = net_tdc * (1 + cost_change)
        yield_values.append(
            [None] * len(_NOI_CHANGES)
            if denominator <= 0
            else [noi * (1 + noi_change) / denominator for noi_change in _NOI_CHANGES]
        )
    residual_land = []
    for change in _EXIT_CHANGES:
        cap = stab_cap + change
        if cap <= 0:
            residual_land.append(
                {
                    "change": change,
                    "cap": cap,
                    "value": None,
                    "residual_land_value": None,
                    "per_unit": None,
                    "vs_land": None,
                }
            )
            continue
        value = unabated_noi / cap + pv_credit
        residual = value / (1 + inputs.valuation.target_profit_on_cost) - (net_tdc - land_price)
        residual_land.append(
            {
                "change": change,
                "cap": cap,
                "value": value,
                "residual_land_value": residual,
                "per_unit": _ratio(residual, units),
                "vs_land": residual - land_price,
            }
        )
    return {
        "profit_on_cost": {
            "caps": [stab_cap + change for change in _EXIT_CHANGES],
            "noi_changes": list(_NOI_CHANGES),
            "values": profit_values,
        },
        "yield_on_cost": {
            "cost_changes": list(_NOI_CHANGES),
            "noi_changes": list(_NOI_CHANGES),
            "values": yield_values,
        },
        "residual_land": residual_land,
    }


def _check(key: str, label: str, actual, expected, status: str) -> dict:
    return {"key": key, "label": label, "actual": actual, "expected": expected, "status": status}


def _checks(
    inputs: DealInputs,
    program: dict,
    budget: dict,
    draw: dict,
    debt: dict,
    summary: dict,
    annual: list[dict],
) -> dict:
    tdc = budget["tdc"]
    financing_cost = budget["by_category"]["financing"]
    draws_costs = sum(row["costs"] for row in draw["months"])
    equity_drawn = sum(row["equity"] for row in draw["months"])
    unlevered_costs = sum(row["unlevered_cost"] for row in draw["months"])
    items = []

    def tie(key, label, actual, expected):
        items.append(_check(key, label, actual, expected, "OK" if abs(actual - expected) <= 0.5 else "FLAG"))

    tie("sources_equal_uses", "Sources equal uses", tdc, debt["construction_loan"] + debt["equity"])
    tie(
        "budget_by_timing_equals_tdc",
        "Budget by timing equals TDC",
        sum(row["amount"] for row in budget["lines"]),
        tdc,
    )
    tie(
        "draw_costs_equal_tdc_less_interest",
        "Draw costs equal TDC less interest reserve",
        draws_costs,
        tdc - draw["budget_interest"],
    )
    tie("equity_drawn_equals_requirement", "Equity drawn equals requirement", equity_drawn, debt["equity"])
    tie(
        "unlevered_costs_equal_tdc_less_financing",
        "Unlevered costs equal TDC less financing",
        unlevered_costs,
        tdc - financing_cost,
    )
    items.append(
        _check(
            "interest_reserve_cushion",
            "Interest reserve cushion",
            draw["cushion"],
            0.0,
            "OK" if draw["cushion"] >= 0 else "FLAG",
        )
    )
    in_guidance = inputs.guidance.tdc_low <= tdc <= inputs.guidance.tdc_high
    items.append(
        _check(
            "tdc_within_guidance",
            "TDC within guidance",
            tdc,
            {"low": inputs.guidance.tdc_low, "high": inputs.guidance.tdc_high},
            "OK" if in_guidance else "FLAG",
        )
    )
    for key, label, actual in (
        ("tdc_psf_vs_floor", "TDC per GSF versus floor", _ratio(tdc, program["gsf"])),
        ("net_tdc_psf_vs_floor", "Net TDC per GSF versus floor", _ratio(summary["net_tdc"], program["gsf"])),
    ):
        items.append(
            _check(
                key,
                label,
                actual,
                inputs.guidance.cost_floor_psf,
                "OK" if actual is not None and actual >= inputs.guidance.cost_floor_psf else "FLAG",
            )
        )
    items.append(
        _check(
            "construction_months",
            "Construction months",
            inputs.timing.construction_months,
            36,
            "OK" if inputs.timing.construction_months <= 36 else "FLAG",
        )
    )
    items.append(
        _check(
            "sale_year",
            "Sale year",
            inputs.timing.sale_year,
            "2..10",
            "OK" if 2 <= inputs.timing.sale_year <= 10 else "FLAG",
        )
    )
    dscr_check_status = (
        "INFO"
        if inputs.permanent_loan.min_dscr == 0
        else "OK"
        if debt["dscr_y2"] is not None and debt["dscr_y2"] >= inputs.permanent_loan.min_dscr
        else "FLAG"
    )
    items.append(
        _check(
            "perm_dscr",
            "Permanent loan DSCR",
            debt["dscr_y2"],
            inputs.permanent_loan.min_dscr,
            dscr_check_status,
        )
    )
    items.append(
        _check(
            "perm_ltv",
            "Permanent loan LTV",
            debt["ltv"],
            inputs.permanent_loan.max_ltv,
            "OK" if debt["ltv"] is not None and debt["ltv"] <= inputs.permanent_loan.max_ltv else "FLAG",
        )
    )
    items.append(
        _check(
            "refi_net_proceeds",
            "Net refinance proceeds",
            debt["net_refi"],
            0.0,
            "OK" if debt["net_refi"] >= 0 else "FLAG",
        )
    )
    year1 = annual[0]
    commercial_share = _ratio(year1["net_retail"] + year1["net_parking"], year1["egi"])
    if commercial_share is not None and commercial_share > 0.2:
        items.append(
            _check("commercial_share_y1_revenue", "Commercial share of year 1 revenue", commercial_share, 0.2, "INFO")
        )
    year2 = annual[1]
    residential_share = _ratio(year2["net_residential"], year2["egi"])
    if inputs.nmtc.enabled and residential_share is not None and residential_share < 0.8:
        items.append(
            _check("residential_share_of_egi_y2", "Residential share of year 2 EGI", residential_share, 0.8, "INFO")
        )
    if inputs.nmtc.enabled:
        sale_inside = (
            inputs.timing.construction_months + 12 * inputs.timing.sale_year
            < inputs.nmtc.qei_month + 84
        )
        if sale_inside:
            items.append(
                _check("sale_inside_nmtc_compliance", "Sale inside NMTC compliance period", True, False, "INFO")
            )
    flags = sum(item["status"] == "FLAG" for item in items)
    infos = sum(item["status"] == "INFO" for item in items)
    status = f"{flags} FLAG(S) – REVIEW" if flags else f"NO FLAGS – {infos} INFO ITEM(S)" if infos else "ALL CHECKS OK"
    return {"items": items, "status": status}


def run(inputs: DealInputs) -> dict:
    program = _program(inputs)
    budget, costs_before_loan, loan_cost_factor, equity = _budget(inputs, program)
    tdc = budget["tdc"]
    construction_loan = inputs.construction_loan.ltc * tdc
    nmtc = _nmtc(inputs)
    net_tdc = tdc - nmtc["counted_total"]
    draw = _draw(inputs, budget, construction_loan, equity)

    interim_debt = {
        "schedule": [
            {"year": year, "begin": 0.0, "end": 0.0, "debt_service": 0.0}
            for year in range(1, 13)
        ],
        "net_refi": 0.0,
        "equity": equity,
    }
    interim = _pro_forma(inputs, program, tdc, construction_loan, interim_debt, nmtc)
    permanent_debt = _debt(inputs, interim[1]["cfbds"], interim[0]["value_stabilized"], construction_loan)
    permanent_debt["equity"] = equity
    annual = _pro_forma(inputs, program, tdc, construction_loan, permanent_debt, nmtc)
    returns = _returns(inputs, draw, annual, nmtc, equity)

    units = program["units"]
    y2 = annual[1]
    sale = annual[inputs.timing.sale_year - 1]
    hard_cost = budget["by_category"]["hard"]
    land_price = inputs.acquisition.land_price
    potential_residential = sum(unit.units * unit.monthly_rent * 12 for unit in inputs.unit_mix)
    potential_retail = sum(bay.sf * bay.rent_psf for bay in inputs.retail_bays)
    potential_parking = sum(
        parking.spaces
        * parking.rate
        * parking.periods_per_year
        * (parking.paid_hours_per_day if parking.basis == "hourly" else 1.0)
        for parking in inputs.parking
    )
    stabilized_value = annual[0]["value_stabilized"]
    development_profit = stabilized_value - net_tdc
    unabated_yield_on_cost = _ratio(y2["unabated_noi"], net_tdc)
    guidance_position = _ratio(tdc - inputs.guidance.tdc_low, inputs.guidance.tdc_high - inputs.guidance.tdc_low)
    summary = {
        "units": units,
        "beds": program["beds"],
        "res_nsf": program["res_nsf"],
        "retail_sf": program["retail_sf"],
        "parking_spaces": program["parking_spaces"],
        "gsf": program["gsf"],
        "y1_potential_revenue": {
            "residential": potential_residential,
            "retail": potential_retail,
            "parking": potential_parking,
            "total": potential_residential + potential_retail + potential_parking,
        },
        "tdc": tdc,
        "tdc_per_gsf": _ratio(tdc, program["gsf"]),
        "tdc_per_unit": _ratio(tdc, units),
        "guidance_position": guidance_position,
        "tdc_in_guidance": inputs.guidance.tdc_low <= tdc <= inputs.guidance.tdc_high,
        "nmtc_counted": nmtc["counted_total"],
        "net_tdc": net_tdc,
        "net_tdc_per_gsf": _ratio(net_tdc, program["gsf"]),
        "hard_cost": hard_cost,
        "hard_cost_per_gsf": _ratio(hard_cost, program["gsf"]),
        "land_price": land_price,
        "land_per_unit": _ratio(land_price, units),
        "construction_loan": construction_loan,
        "equity": equity,
        "y2_egi": y2["egi"],
        "y2_opex": y2["total_opex"],
        "y2_opex_ratio": y2["opex_ratio"],
        "y2_abatement_credit": y2["abatement_credit"],
        "y2_noi": y2["noi"],
        "y2_noi_per_unit": _ratio(y2["noi"], units),
        "y2_unabated_noi": y2["unabated_noi"],
        "stabilized_value": stabilized_value,
        "development_profit": development_profit,
        "profit_on_cost": _ratio(development_profit, net_tdc),
        "yield_on_cost": _ratio(y2["noi"], net_tdc),
        "unabated_yield_on_cost": unabated_yield_on_cost,
        "development_spread": (
            unabated_yield_on_cost - inputs.valuation.stabilized_cap
            if unabated_yield_on_cost is not None
            else None
        ),
        "residual_land_value": stabilized_value / (1 + inputs.valuation.target_profit_on_cost)
        - (net_tdc - land_price),
        "residual_vs_land": stabilized_value / (1 + inputs.valuation.target_profit_on_cost)
        - (net_tdc - land_price)
        - land_price,
        "perm_loan": permanent_debt["loan"],
        "perm_constraint": permanent_debt["constraint"],
        "perm_dscr": permanent_debt["dscr_y2"],
        "perm_debt_yield": permanent_debt["debt_yield"],
        "net_refi": permanent_debt["net_refi"],
        "sale_year": inputs.timing.sale_year,
        "gross_sale_value": sale["value_exit"],
        "unlevered_irr": returns["unlevered_irr"],
        "levered_irr": returns["levered_irr"],
        "multiple": returns["multiple"],
        "net_profit": returns["net_profit"],
        "avg_cash_on_cash": returns["avg_cash_on_cash"],
    }
    permanent_debt.pop("equity")
    return {
        "summary": summary,
        "program": program,
        "budget": budget,
        "sources_uses": {
            "uses": [
                {
                    "category": category,
                    "amount": budget["by_category"][category],
                    "pct_tdc": _ratio(budget["by_category"][category], tdc),
                    "per_gsf": _ratio(budget["by_category"][category], program["gsf"]),
                    "per_unit": _ratio(budget["by_category"][category], units),
                }
                for category in _CATEGORIES
            ],
            "costs_before_loan": costs_before_loan,
            "loan_cost_factor": loan_cost_factor,
            "ltc": inputs.construction_loan.ltc,
            "tdc": tdc,
            "construction_loan": construction_loan,
            "equity": equity,
            "nmtc_counted": nmtc["counted_total"],
            "net_tdc": net_tdc,
        },
        "draw": draw,
        "pro_forma": {"years": annual[:11]},
        "debt": permanent_debt,
        "nmtc": nmtc,
        "returns": returns,
        "sensitivity": _sensitivity(inputs, summary, annual[0], y2),
        "checks": _checks(
            inputs,
            program,
            budget,
            draw,
            permanent_debt | {"construction_loan": construction_loan, "equity": equity},
            summary,
            annual,
        ),
    }
