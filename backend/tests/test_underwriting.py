import json
import math
import os
import re
from datetime import date
from pathlib import Path

import pytest

from creiq.underwriting.engine import _debt, run
from creiq.underwriting.finance import edate, pmt, remaining_balance, xirr
from creiq.underwriting.inputs import DealInputs, Timing


def _inputs(nmtc_enabled: bool = False) -> DealInputs:
    return DealInputs.model_validate(
        {
            "name": "Generic Mixed-Use Test Deal",
            "address": None,
            "parcel_id": None,
            "program": {"gsf": 120000, "covered_parking_sf": 5000},
            "timing": {"start_date": "2025-01-31", "construction_months": 12, "sale_year": 4},
            "unit_mix": [
                {"name": "One Bedroom", "bed_type": "1-BR", "beds_per_unit": 1, "units": 80,
                 "nsf_per_unit": 700, "monthly_rent": 1800},
            ],
            "retail_bays": [
                {"suite": f"R-{number}", "tenant": f"Tenant {number}", "sf": 2000, "rent_psf": 35,
                 "term_years": 10, "escalation": 0.03, "ti_psf": 45, "lc_rate": 0.02}
                for number in range(1, 5)
            ],
            "parking": [
                {"name": "Hourly", "spaces": 15, "rate": 10, "basis": "hourly", "paid_hours_per_day": 9,
                 "periods_per_year": 365, "vacancy_year1": 0.25, "vacancy_stabilized": 0.1},
                {"name": "Monthly", "spaces": 15, "rate": 150, "basis": "monthly",
                 "periods_per_year": 12, "vacancy_year1": 0, "vacancy_stabilized": 0},
            ],
            "revenue": {
                "income_escalation": 0.03, "res_vacancy_year1": 0.07, "res_vacancy_stabilized": 0.03,
                "res_collection_loss": 0.005, "retail_vacancy_year1": 0.5, "retail_vacancy_stabilized": 0.05,
                "other_income_per_unit": 240,
            },
            "opex": {
                "expense_escalation": 0.02, "payroll_per_unit": 1350, "repairs_per_unit": 300,
                "turnover_per_unit": 350, "contract_services_per_unit": 400, "utilities_per_unit": 850,
                "ga_per_unit": 300, "insurance_res_per_unit": 650, "insurance_retail_psf": 0.75,
                "retail_cam_psf": 2.5, "marketing_initial": 30000, "marketing_after": 10000,
                "marketing_stepdown_year": 3, "management_fee_pct": 0.03,
                "management_fee_recovery_share": 1, "parking_opex_pct": 0.1, "parking_tax_pct": 0.2,
                "reserves_per_unit": 300,
            },
            "taxes": {
                "city_rate": 0.02248, "state_rate": 0.00112, "assessment_ratio_of_tdc": 0.75,
                "predevelopment_assessed_value": 2000000, "abatement_pct": 0.7, "abatement_years": 10,
            },
            "acquisition": {
                "land_price": 4500000, "state_transfer_rate": 0.005, "city_transfer_rate": 0.015,
                "recordation_rate": 0.01, "yield_surcharge_transfer": 0.4,
                "yield_surcharge_recordation": 0.15, "yield_threshold": 1000000,
                "buyer_share_taxes": 0.5, "brokerage_pct": 0.045, "buyer_share_brokerage": 0.25,
            },
            "construction_loan": {
                "ltc": 0.65, "index_rate": 0.0392, "spread": 0.0325,
                "origination_fee": 0.01, "avg_outstanding": 0.35,
            },
            "permanent_loan": {
                "index_rate": 0.0485, "spread": 0.0175, "amort_years": 30, "io_years": 1,
                "max_ltv": 0.65, "min_dscr": 1.25, "min_debt_yield": 0.08, "cost_pct": 0.01,
            },
            "valuation": {
                "stabilized_cap": 0.06, "exit_cap": 0.0625, "cost_of_sale": 0.03,
                "credit_discount_rate": 0.07, "target_profit_on_cost": 0.15,
            },
            "nmtc": {
                "enabled": nmtc_enabled, "qei": 4500000, "rates": [0.05, 0.05, 0.05, 0.06, 0.06, 0.06, 0.06],
                "share_counted": 1, "transaction_costs": 0, "qei_month": 0,
            },
            "guidance": {"tdc_low": 10000000, "tdc_high": 50000000, "cost_floor_psf": 100},
            "budget": [
                {"wbs": "1.1", "name": "Purchase price", "category": "acquisition", "timing": "C",
                 "basis": "purchase_price"},
                {"wbs": "1.2", "name": "Closing costs", "category": "acquisition", "timing": "C",
                 "basis": "pct_price", "rate": 0.005},
                {"wbs": "1.3", "name": "Transfer taxes", "category": "acquisition", "timing": "C",
                 "basis": "transfer_taxes"},
                {"wbs": "1.4", "name": "Title and escrow", "category": "acquisition", "timing": "C",
                 "basis": "pct_price", "rate": 0.0035},
                {"wbs": "1.5", "name": "Legal", "category": "acquisition", "timing": "C",
                 "basis": "lump_sum", "qty": 1, "rate": 60000},
                {"wbs": "1.6", "name": "Brokerage", "category": "acquisition", "timing": "C",
                 "basis": "brokerage"},
                {"wbs": "2.1", "name": "Study", "category": "soft", "timing": "C",
                 "basis": "lump_sum", "qty": 1, "rate": 25000},
                {"wbs": "2.2", "name": "Design", "category": "soft", "timing": "L",
                 "basis": "per_gsf", "rate": 0.5},
                {"wbs": "2.3", "name": "Predevelopment taxes", "category": "soft", "timing": "L",
                 "basis": "re_tax_during_construction"},
                {"wbs": "2.4", "name": "Marketing", "category": "soft", "timing": "L",
                 "basis": "per_unit", "rate": 1500},
                {"wbs": "2.5", "name": "Leasing commission", "category": "soft", "timing": "E",
                 "basis": "retail_lc"},
                {"wbs": "3.1", "name": "Hard costs", "category": "hard", "timing": "S",
                 "basis": "per_gsf", "rate": 125},
                {"wbs": "3.2", "name": "Retail tenant improvements", "category": "hard", "timing": "E",
                 "basis": "retail_ti"},
                {"wbs": "3.3", "name": "General contractor fee", "category": "hard", "timing": "S",
                 "basis": "pct_trade", "rate": 0.05, "in_trade_base": False},
                {"wbs": "4.1", "name": "Common area FF&E", "category": "ffe", "timing": "E",
                 "basis": "lump_sum", "qty": 1, "rate": 250000},
                {"wbs": "4.2", "name": "Window treatments", "category": "ffe", "timing": "E",
                 "basis": "per_unit", "rate": 450},
                {"wbs": "5.1", "name": "Origination fee", "category": "financing", "timing": "C",
                 "basis": "loan_origination"},
                {"wbs": "5.2", "name": "Loan administration", "category": "financing", "timing": "L",
                 "basis": "per_month", "rate": 2500},
                {"wbs": "5.3", "name": "Construction interest", "category": "financing", "timing": "I",
                 "basis": "construction_interest"},
                {"wbs": "5.4", "name": "Deed of trust recording", "category": "financing", "timing": "C",
                 "basis": "recordation_dot"},
                {"wbs": "5.5", "name": "Other loan percentage cost", "category": "financing", "timing": "C",
                 "basis": "pct_loan", "rate": 0.001},
                {"wbs": "5.6", "name": "Lender legal", "category": "financing", "timing": "C",
                 "basis": "lump_sum", "qty": 1, "rate": 100000},
                {"wbs": "5.7", "name": "Predevelopment loan interest", "category": "financing", "timing": "C",
                 "basis": "predevelopment_loan", "qty": 0, "rate": 0},
                {"wbs": "6.1", "name": "Hard cost contingency", "category": "contingency", "timing": "S",
                 "basis": "pct_hard", "rate": 0.05},
                {"wbs": "6.2", "name": "Soft cost contingency", "category": "contingency", "timing": "L",
                 "basis": "pct_soft", "rate": 0.05},
                {"wbs": "7.1", "name": "Developer fee", "category": "developer_fee", "timing": "L",
                 "basis": "pct_hard_soft_ffe", "rate": 0.04},
            ],
        }
    )


def _assert_matches(actual, expected, path=""):
    if isinstance(expected, dict):
        assert isinstance(actual, dict), path
        for key, value in expected.items():
            assert key in actual, f"missing {path}{key}"
            _assert_matches(actual[key], value, f"{path}{key}." if isinstance(value, (dict, list)) else f"{path}{key}")
    elif isinstance(expected, list):
        assert len(actual) >= len(expected), path
        for index, value in enumerate(expected):
            _assert_matches(actual[index], value, f"{path}[{index}]")
    elif isinstance(expected, (int, float)) and not isinstance(expected, bool):
        assert actual == pytest.approx(expected, rel=1e-7, abs=0.01), path
    else:
        assert actual == expected, path


def _path_value(value, path):
    for key, index in re.findall(r"([A-Za-z0-9_]+)|\[(\d+)\]", path):
        value = value[key] if key else value[int(index)]
    return value


def test_xirr_matches_annual_and_irregular_cash_flows():
    assert xirr([-100, 110], [date(2025, 1, 1), date(2026, 1, 1)]) == pytest.approx(0.1, abs=1e-9)
    half_year_day = date(2025, 1, 1).toordinal() + 182
    half_year_date = date.fromordinal(half_year_day)
    final_amount = (100 - 50 / (1.1 ** (182 / 365))) * 1.1
    assert xirr(
        [-100, 50, final_amount],
        [date(2025, 1, 1), half_year_date, date(2026, 1, 1)],
    ) == pytest.approx(0.1, abs=1e-9)
    assert xirr([-100, -10], [date(2025, 1, 1), date(2026, 1, 1)]) is None


def test_xirr_finds_bracket_when_endpoint_signs_match():
    flows = [-100, 230, -132]
    dates = [date(2025, 1, 1), date(2026, 1, 1), date(2027, 1, 1)]
    result = xirr(flows, dates)

    assert result == pytest.approx(0.1, abs=1e-9)
    npv = sum(flow / (1 + result) ** ((day - dates[0]).days / 365) for flow, day in zip(flows, dates, strict=True))
    assert npv == pytest.approx(0, abs=1e-9)


def test_payment_balance_and_edate_helpers():
    payment = pmt(0.01, 12, -1000)
    assert payment == pytest.approx(88.8487886783)
    assert pmt(0, 10, 1000) == -100
    assert remaining_balance(1000, 0.01, payment, 12) == pytest.approx(0, abs=1e-9)
    assert edate(date(2025, 1, 31), 1) == date(2025, 2, 28)
    assert edate(date(2024, 1, 31), 1) == date(2024, 2, 29)


def test_underwriting_calculation_invariants():
    inputs = _inputs()
    result = run(inputs)
    assert result["sources_uses"]["construction_loan"] + result["sources_uses"]["equity"] == pytest.approx(
        result["summary"]["tdc"]
    )
    assert sum(line["amount"] for line in result["budget"]["lines"]) == pytest.approx(result["summary"]["tdc"])
    assert sum(row["costs"] for row in result["draw"]["months"]) == pytest.approx(
        result["summary"]["tdc"] - result["draw"]["budget_interest"]
    )
    assert sum(row["equity"] for row in result["draw"]["months"]) == pytest.approx(result["summary"]["equity"])
    assert result["summary"]["net_tdc"] == pytest.approx(result["summary"]["tdc"])
    assert result["returns"]["unlevered_irr"] == pytest.approx(result["returns"]["unlevered_irr_pre_nmtc"])
    assert result["returns"]["levered_irr"] == pytest.approx(result["returns"]["levered_irr_pre_nmtc"])
    assert result["debt"]["schedule"][1]["debt_service"] == pytest.approx(
        result["debt"]["loan"] * result["debt"]["rate"]
    )
    base_exit = next(row for row in result["returns"]["exit_cap"] if row["change"] == 0)
    assert base_exit["levered_irr"] == pytest.approx(result["returns"]["levered_irr"])
    assert base_exit["unlevered_irr"] == pytest.approx(result["returns"]["unlevered_irr"])
    assert base_exit["multiple"] == pytest.approx(result["returns"]["multiple"])
    assert len(result["budget"]["lines"]) == len(inputs.budget)
    assert len(result["pro_forma"]["years"]) == 11


def test_pct_trade_budget_order_does_not_change_tdc():
    input_data = _inputs().model_dump(mode="json")
    input_data["budget"].append(
        {
            "wbs": "3.4",
            "name": "Additional contractor fee",
            "category": "hard",
            "timing": "S",
            "basis": "pct_trade",
            "rate": 0.08,
            "in_trade_base": True,
        }
    )
    trade_indices = [
        index for index, line in enumerate(input_data["budget"]) if line["basis"] == "pct_trade"
    ]
    ordered = run(DealInputs.model_validate(input_data))

    input_data["budget"][trade_indices[0]], input_data["budget"][trade_indices[1]] = (
        input_data["budget"][trade_indices[1]],
        input_data["budget"][trade_indices[0]],
    )
    swapped = run(DealInputs.model_validate(input_data))

    assert ordered["summary"]["tdc"] == pytest.approx(swapped["summary"]["tdc"])
    ordered_trade_lines = [line for line in ordered["budget"]["lines"] if line["basis"] == "pct_trade"]
    assert ordered_trade_lines[0]["qty"] == pytest.approx(ordered_trade_lines[1]["qty"])


def test_nmtc_credit_schedule_and_net_tdc():
    result = run(_inputs(nmtc_enabled=True))
    assert len(result["nmtc"]["schedule"]) == 7
    assert result["nmtc"]["counted_total"] == pytest.approx(
        sum(row["counted"] for row in result["nmtc"]["schedule"])
    )
    assert result["summary"]["net_tdc"] == pytest.approx(
        result["summary"]["tdc"] - result["nmtc"]["counted_total"]
    )
    assert result["pro_forma"]["years"][0]["pv_credit"] > 0


def test_long_abatement_includes_future_retained_credits():
    inputs_11 = _inputs().model_dump(mode="json")
    inputs_11["taxes"]["abatement_years"] = 11
    result_11 = run(DealInputs.model_validate(inputs_11))

    inputs_15 = _inputs().model_dump(mode="json")
    inputs_15["taxes"]["abatement_years"] = 15
    result_15 = run(DealInputs.model_validate(inputs_15))

    year1_pv_credit_11 = result_11["pro_forma"]["years"][0]["pv_credit"]
    year1_pv_credit_15 = result_15["pro_forma"]["years"][0]["pv_credit"]
    assert year1_pv_credit_15 > year1_pv_credit_11
    assert all(math.isfinite(row["pv_credit"]) for row in result_15["pro_forma"]["years"])
    assert len(result_15["pro_forma"]["years"]) == 11


def test_nonpositive_cap_scenarios_return_null_metrics():
    input_data = _inputs().model_dump(mode="json")
    input_data["valuation"]["exit_cap"] = 0.005
    input_data["valuation"]["stabilized_cap"] = 0.005
    result = run(DealInputs.model_validate(input_data))

    assert result["summary"]["tdc"] > 0
    json.dumps(result, allow_nan=False)

    invalid_exit = next(row for row in result["returns"]["exit_cap"] if row["cap"] <= 0)
    assert invalid_exit["levered_irr"] is None
    assert invalid_exit["unlevered_irr"] is None
    assert invalid_exit["multiple"] is None

    caps = result["sensitivity"]["profit_on_cost"]["caps"]
    invalid_index = next(index for index, cap in enumerate(caps) if cap <= 0)
    assert all(value is None for value in result["sensitivity"]["profit_on_cost"]["values"][invalid_index])
    invalid_residual = next(row for row in result["sensitivity"]["residual_land"] if row["cap"] <= 0)
    assert invalid_residual["value"] is None
    assert invalid_residual["residual_land_value"] is None
    assert invalid_residual["per_unit"] is None
    assert invalid_residual["vs_land"] is None


def test_empty_budget_returns_strict_json_with_null_tdc_ratios():
    input_data = _inputs().model_dump(mode="json")
    input_data["budget"] = []
    result = run(DealInputs.model_validate(input_data))

    json.dumps(result, allow_nan=False)
    assert result["summary"]["development_spread"] is None
    assert all(
        value is None
        for row in result["sensitivity"]["profit_on_cost"]["values"]
        for value in row
    )
    assert all(
        value is None
        for row in result["sensitivity"]["yield_on_cost"]["values"]
        for value in row
    )


def test_input_validation():
    with pytest.raises(ValueError):
        Timing(start_date=date(2025, 1, 1), construction_months=40, sale_year=5)
    with pytest.raises(ValueError):
        Timing(start_date=date(2025, 1, 1), construction_months=12, sale_year=11)


def test_loan_based_budget_validation_returns_422_with_wbs():
    from fastapi.testclient import TestClient

    from creiq.api.main import app

    client = TestClient(app)
    input_data = _inputs().model_dump(mode="json")
    input_data["budget"][0]["basis"] = "pct_loan"
    input_data["budget"][0]["category"] = "soft"
    response = client.post("/api/v1/underwriting/run", json=input_data)
    assert response.status_code == 422
    assert "1.1" in response.text

    input_data = _inputs().model_dump(mode="json")
    input_data["budget"][0]["basis"] = "construction_interest"
    input_data["budget"][0]["category"] = "financing"
    input_data["budget"][0]["timing"] = "C"
    response = client.post("/api/v1/underwriting/run", json=input_data)
    assert response.status_code == 422
    assert "1.1" in response.text


def test_duplicate_budget_wbs_returns_422_with_wbs():
    from fastapi.testclient import TestClient

    from creiq.api.main import app

    input_data = _inputs().model_dump(mode="json")
    input_data["budget"][1]["wbs"] = input_data["budget"][0]["wbs"]
    response = TestClient(app).post("/api/v1/underwriting/run", json=input_data)

    assert response.status_code == 422
    assert "1.1" in response.text


@pytest.mark.parametrize(
    ("basis", "category"),
    [
        ("pct_hard", "acquisition"),
        ("pct_trade", "soft"),
        ("pct_soft", "soft"),
        ("pct_hard_soft_ffe", "ffe"),
    ],
)
def test_percentage_basis_dependency_returns_422_with_wbs(basis, category):
    from fastapi.testclient import TestClient

    from creiq.api.main import app

    input_data = _inputs().model_dump(mode="json")
    input_data["budget"][0]["basis"] = basis
    input_data["budget"][0]["category"] = category
    input_data["budget"][0]["rate"] = 0.05
    response = TestClient(app).post("/api/v1/underwriting/run", json=input_data)

    assert response.status_code == 422
    assert "1.1" in response.text


@pytest.mark.parametrize("field", ["stabilized_cap", "exit_cap"])
def test_cap_rates_must_be_positive(field):
    from fastapi.testclient import TestClient

    from creiq.api.main import app

    input_data = _inputs().model_dump(mode="json")
    input_data["valuation"][field] = 0
    response = TestClient(app).post("/api/v1/underwriting/run", json=input_data)

    assert response.status_code == 422


def test_abatement_years_over_40_returns_422():
    from fastapi.testclient import TestClient

    from creiq.api.main import app

    input_data = _inputs().model_dump(mode="json")
    input_data["taxes"]["abatement_years"] = 41
    response = TestClient(app).post("/api/v1/underwriting/run", json=input_data)

    assert response.status_code == 422


def test_negative_permanent_loan_cashflow_is_floored_at_zero():
    debt = _debt(_inputs(), -100000, 50000000, 30000000)

    assert debt["loan"] == 0
    assert debt["constraint"] == "Debt Yield"
    assert all(row["debt_service"] >= 0 for row in debt["schedule"])
    assert all(row["interest"] >= 0 for row in debt["schedule"])
    assert all(row["principal"] >= 0 for row in debt["schedule"])


def test_permanent_loan_schedule_stops_after_amortization():
    input_data = _inputs().model_dump(mode="json")
    input_data["timing"]["sale_year"] = 5
    input_data["permanent_loan"]["amort_years"] = 2
    inputs = DealInputs.model_validate(input_data)
    debt = _debt(inputs, 5000000, 50000000, 30000000)
    schedule = debt["schedule"]

    assert all(row["end"] >= 0 for row in schedule)
    payoff_year = next(row["year"] for row in schedule if row["begin"] > 0 and row["end"] == 0)
    assert payoff_year == 4
    after_payoff = [row for row in schedule if row["year"] > payoff_year]
    assert all(row["debt_service"] == 0 for row in after_payoff)
    assert all(row["interest"] == 0 for row in after_payoff)
    assert all(row["principal"] == 0 for row in after_payoff)
    assert all(row["end"] == 0 for row in after_payoff)


def test_zero_permanent_loan_thresholds_are_safe_for_json():
    input_data = _inputs().model_dump(mode="json")
    input_data["permanent_loan"]["max_ltv"] = 0
    input_data["permanent_loan"]["min_dscr"] = 0
    input_data["permanent_loan"]["min_debt_yield"] = 0
    result = run(DealInputs.model_validate(input_data))

    assert result["debt"]["loan_ltv"] == 0
    assert result["debt"]["loan_dscr"] is None
    assert result["debt"]["loan_dy"] is None
    assert result["debt"]["loan"] == 0
    assert result["debt"]["constraint"] == "Loan-To-Value"
    json.dumps(result, allow_nan=False)


def test_underwriting_template_run_and_http_validation():
    from fastapi.testclient import TestClient

    from creiq.api.main import app

    client = TestClient(app)
    template_response = client.get("/api/v1/underwriting/template")
    assert template_response.status_code == 200
    sample = template_response.json()
    run_response = client.post("/api/v1/underwriting/run", json=sample)
    assert run_response.status_code == 200
    assert run_response.json()["summary"]["units"] == 80

    invalid = {**sample, "timing": {**sample["timing"], "sale_year": 11}}
    assert client.post("/api/v1/underwriting/run", json=invalid).status_code == 422


def test_private_26_sisson_fixture():
    fixture_dir = Path(os.getenv("CREIQ_UW_FIXTURE_DIR", ""))
    inputs_path = fixture_dir / "inputs.json"
    expected_path = fixture_dir / "expected.json"
    if not os.getenv("CREIQ_UW_FIXTURE_DIR") or not inputs_path.is_file() or not expected_path.is_file():
        pytest.skip("private underwriting fixture is not configured")
    inputs = DealInputs.model_validate_json(inputs_path.read_text(encoding="utf-8"))
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    actual = run(inputs)
    if "__paths__" in expected:
        for path, value in expected["__paths__"].items():
            _assert_matches(_path_value(actual, path), value, path)
    else:
        _assert_matches(actual, expected)
