from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Program(InputModel):
    gsf: float = Field(ge=0, description="Gross building square feet, excluding covered parking.")
    covered_parking_sf: float = Field(ge=0, description="Covered parking area, reported as a memo only.")


class Timing(InputModel):
    start_date: date = Field(description="Closing and construction start date.")
    construction_months: int = Field(ge=1, le=36, strict=True, description="Construction duration in months.")
    sale_year: int = Field(ge=2, le=10, strict=True, description="Operating year in which the property is sold.")


class UnitMix(InputModel):
    name: str = Field(description="Unit type label.")
    bed_type: str = Field(description="Bedroom category.")
    beds_per_unit: float = Field(ge=0, description="Bedrooms per dwelling unit.")
    units: int = Field(ge=0, strict=True, description="Number of units of this type.")
    nsf_per_unit: float = Field(ge=0, description="Net rentable residential square feet per unit.")
    monthly_rent: float = Field(ge=0, description="Year-one monthly rent per unit.")


class RetailBay(InputModel):
    suite: str = Field(description="Retail suite identifier.")
    tenant: str = Field(description="Tenant name or placeholder.")
    sf: float = Field(ge=0, description="Rentable retail square feet.")
    rent_psf: float = Field(ge=0, description="Year-one annual base rent per square foot.")
    term_years: float = Field(ge=0, description="Lease term used to calculate leasing commissions.")
    escalation: float = Field(description="Annual lease escalation as a decimal.")
    ti_psf: float = Field(ge=0, description="Tenant improvement allowance per square foot.")
    lc_rate: float = Field(ge=0, description="Leasing commission rate.")


class Parking(InputModel):
    name: str = Field(description="Parking income stream label.")
    spaces: float = Field(ge=0, description="Revenue-generating parking spaces.")
    rate: float = Field(ge=0, description="Rate per hour or month per space.")
    basis: Literal["hourly", "monthly"] = Field(description="Rate billing basis.")
    paid_hours_per_day: float | None = Field(
        default=None, ge=0, description="Daily paid hours for hourly parking."
    )
    periods_per_year: float = Field(ge=0, description="Days or months per year, matching the rate basis.")
    vacancy_year1: float = Field(description="Year-one parking vacancy as a decimal.")
    vacancy_stabilized: float = Field(description="Stabilized parking vacancy as a decimal.")

    @model_validator(mode="after")
    def hourly_parking_requires_paid_hours(self):
        if self.basis == "hourly" and self.paid_hours_per_day is None:
            raise ValueError("paid_hours_per_day is required for hourly parking")
        return self


class Revenue(InputModel):
    income_escalation: float = Field(description="Annual income escalation as a decimal.")
    res_vacancy_year1: float = Field(description="Year-one residential physical vacancy.")
    res_vacancy_stabilized: float = Field(description="Stabilized residential physical vacancy.")
    res_collection_loss: float = Field(description="Residential collection loss.")
    retail_vacancy_year1: float = Field(description="Year-one retail vacancy and credit loss.")
    retail_vacancy_stabilized: float = Field(description="Stabilized retail vacancy and credit loss.")
    other_income_per_unit: float = Field(description="Other residential income per unit per year.")


class OperatingExpenses(InputModel):
    expense_escalation: float = Field(description="Annual expense escalation as a decimal.")
    payroll_per_unit: float = Field(description="Year-one payroll and benefits per unit.")
    repairs_per_unit: float = Field(description="Year-one repairs and maintenance per unit.")
    turnover_per_unit: float = Field(description="Year-one turnover and make-ready cost per unit.")
    contract_services_per_unit: float = Field(description="Year-one contract services per unit.")
    utilities_per_unit: float = Field(description="Year-one owner-paid utilities per unit.")
    ga_per_unit: float = Field(description="Year-one general and administrative expense per unit.")
    insurance_res_per_unit: float = Field(description="Year-one residential insurance per unit.")
    insurance_retail_psf: float = Field(description="Year-one retail insurance per square foot.")
    retail_cam_psf: float = Field(description="Year-one retail common area maintenance per square foot.")
    marketing_initial: float = Field(description="Annual marketing expense before step-down.")
    marketing_after: float = Field(description="Annual marketing expense from the step-down year.")
    marketing_stepdown_year: int = Field(
        strict=True, description="First operating year using the lower marketing cost."
    )
    management_fee_pct: float = Field(description="Management fee as a share of effective gross income.")
    management_fee_recovery_share: float = Field(description="Share of management fees recovered from retail tenants.")
    parking_opex_pct: float = Field(description="Parking operating expense as a share of net parking income.")
    parking_tax_pct: float = Field(description="Parking tax as a share of net parking income.")
    reserves_per_unit: float = Field(description="Replacement reserve per unit below NOI.")


class Taxes(InputModel):
    city_rate: float = Field(description="City real property tax rate.")
    state_rate: float = Field(description="State real property tax rate.")
    assessment_ratio_of_tdc: float = Field(description="Stabilized assessment as a share of gross TDC.")
    predevelopment_assessed_value: float = Field(description="Assessment used as the abatement credit base.")
    abatement_pct: float = Field(description="Brownfield-style credit applied to city tax increment.")
    abatement_years: int = Field(
        ge=0, le=40, strict=True, description="Number of years with an abatement credit (0–40)."
    )


class Acquisition(InputModel):
    land_price: float = Field(ge=0)
    state_transfer_rate: float = Field(description="State transfer tax rate.")
    city_transfer_rate: float = Field(description="City transfer tax rate.")
    recordation_rate: float = Field(description="Recordation tax rate.")
    yield_surcharge_transfer: float = Field(description="Yield-tax surcharge on city transfer tax.")
    yield_surcharge_recordation: float = Field(description="Yield-tax surcharge on recordation tax.")
    yield_threshold: float = Field(ge=0, description="Purchase price threshold for yield-tax surcharges.")
    buyer_share_taxes: float = Field(description="Buyer-paid share of transfer and recordation taxes.")
    brokerage_pct: float = Field(description="Brokerage commission rate on purchase price.")
    buyer_share_brokerage: float = Field(description="Buyer-paid share of brokerage commission.")


class ConstructionLoan(InputModel):
    ltc: float = Field(description="Construction loan-to-cost ratio.")
    index_rate: float = Field(description="Construction loan index rate.")
    spread: float = Field(description="Construction loan spread.")
    origination_fee: float = Field(description="Construction loan origination fee.")
    avg_outstanding: float = Field(description="Average outstanding construction balance as a share of loan.")


class PermanentLoan(InputModel):
    index_rate: float = Field(description="Permanent loan index rate.")
    spread: float = Field(description="Permanent loan spread.")
    amort_years: int = Field(ge=1, strict=True, description="Permanent loan amortization term in years.")
    io_years: int = Field(ge=0, strict=True, description="Permanent loan interest-only term in years.")
    max_ltv: float = Field(description="Maximum permanent loan-to-value ratio.")
    min_dscr: float = Field(description="Minimum permanent loan debt service coverage ratio.")
    min_debt_yield: float = Field(description="Minimum permanent loan debt yield.")
    cost_pct: float = Field(description="Permanent loan costs as a share of loan proceeds.")


class Valuation(InputModel):
    stabilized_cap: float = Field(gt=0, description="Stabilized capitalization rate.")
    exit_cap: float = Field(gt=0, description="Sale capitalization rate.")
    cost_of_sale: float = Field(description="Transaction costs as a share of gross sale value.")
    credit_discount_rate: float = Field(description="Discount rate for remaining tax-credit benefits.")
    target_profit_on_cost: float = Field(description="Target profit-on-cost for residual land value.")


class NMTC(InputModel):
    enabled: bool = Field(description="Whether NMTC benefits are included.")
    qei: float = Field(ge=0, description="Qualified equity investment.")
    rates: list[float] = Field(min_length=7, max_length=7, description="Credit rate for each of seven credit years.")
    share_counted: float = Field(description="Share of credits counted for the project.")
    transaction_costs: float = Field(ge=0, description="First-year NMTC transaction costs and CDE fees.")
    qei_month: int = Field(strict=True, description="Month from project start when QEI funds.")


class Guidance(InputModel):
    tdc_low: float = Field(ge=0, description="Low end of total development cost guidance.")
    tdc_high: float = Field(ge=0, description="High end of total development cost guidance.")
    cost_floor_psf: float = Field(ge=0, description="Minimum acceptable TDC per gross square foot.")


BudgetCategory = Literal["acquisition", "soft", "hard", "ffe", "financing", "contingency", "developer_fee"]
BudgetTiming = Literal["C", "L", "S", "E", "I"]
BudgetBasis = Literal[
    "lump_sum",
    "per_gsf",
    "per_unit",
    "per_retail_sf",
    "per_month",
    "pct_price",
    "purchase_price",
    "transfer_taxes",
    "brokerage",
    "re_tax_during_construction",
    "retail_ti",
    "retail_lc",
    "pct_hard",
    "pct_trade",
    "pct_soft",
    "pct_hard_soft_ffe",
    "pct_loan",
    "loan_origination",
    "recordation_dot",
    "construction_interest",
    "predevelopment_loan",
]


class BudgetLine(InputModel):
    wbs: str = Field(description="Work-breakdown-structure identifier.")
    name: str = Field(description="Budget line description.")
    category: BudgetCategory = Field(description="Total development cost category.")
    timing: BudgetTiming = Field(
        description="C at closing, L straight-line, S S-curve, E at completion, I interest only."
    )
    basis: BudgetBasis = Field(description="Quantity/rate calculation basis.")
    qty: float | None = Field(default=None, ge=0, description="Input quantity for bases that require it.")
    rate: float | None = Field(default=None, description="Input rate for bases that require it.")
    in_trade_base: bool = Field(
        default=True,
        description=(
            "Whether this hard-cost line is included in the trade-cost base. "
            "Ignored on pct_trade lines: trade fees are computed on a fixed base and never compound."
        ),
    )


class DealInputs(InputModel):
    name: str = Field(description="Deal name.")
    address: str | None = Field(default=None, description="Site address, if known.")
    parcel_id: int | None = Field(default=None, description="CREIQ parcel identifier, if linked.")
    program: Program = Field(description="Building size and covered-parking memo area.")
    timing: Timing = Field(description="Development and sale schedule.")
    unit_mix: list[UnitMix] = Field(description="Residential unit types and rents.")
    retail_bays: list[RetailBay] = Field(description="Retail lease assumptions by bay.")
    parking: list[Parking] = Field(description="Parking revenue streams.")
    revenue: Revenue = Field(description="Income, vacancy, and collection-loss assumptions.")
    opex: OperatingExpenses = Field(description="Operating expenses and reserves.")
    taxes: Taxes = Field(description="Property tax and abatement assumptions.")
    acquisition: Acquisition = Field(description="Land, transfer tax, and brokerage assumptions.")
    construction_loan: ConstructionLoan = Field(description="Construction loan sizing assumptions.")
    permanent_loan: PermanentLoan = Field(description="Permanent loan sizing and amortization assumptions.")
    valuation: Valuation = Field(description="Capitalization rates and valuation assumptions.")
    nmtc: NMTC = Field(description="New Markets Tax Credit assumptions.")
    guidance: Guidance = Field(description="Cost guidance and floor assumptions.")
    budget: list[BudgetLine] = Field(description="Detailed development budget.")

    @model_validator(mode="after")
    def validate_budget_bases(self):
        loan_based_bases = {"pct_loan", "loan_origination", "recordation_dot", "construction_interest"}
        for line in self.budget:
            if line.basis in loan_based_bases and line.category != "financing":
                raise ValueError(f"budget line {line.wbs}: {line.basis} requires category financing")
            if line.basis == "construction_interest" and line.timing != "I":
                raise ValueError(f"budget line {line.wbs}: construction_interest requires timing I")
        return self

    @model_validator(mode="after")
    def validate_unique_budget_wbs(self):
        seen_wbs = set()
        for line in self.budget:
            if line.wbs in seen_wbs:
                raise ValueError(f"duplicate budget WBS: {line.wbs}")
            seen_wbs.add(line.wbs)
        return self

    @model_validator(mode="after")
    def validate_percentage_basis_dependencies(self):
        allowed_categories = {
            "pct_hard": {"soft", "ffe", "contingency", "developer_fee", "financing"},
            "pct_trade": {"hard"},
            "pct_soft": {"ffe", "contingency", "developer_fee", "financing"},
            "pct_hard_soft_ffe": {"contingency", "developer_fee", "financing"},
        }
        for line in self.budget:
            categories = allowed_categories.get(line.basis)
            if categories is not None and line.category not in categories:
                raise ValueError(f"budget line {line.wbs}: {line.basis} cannot use category {line.category}")
        return self
