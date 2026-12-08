import calendar
import math
from datetime import date


def pmt(rate: float, n: int, pv: float) -> float:
    if n <= 0:
        raise ValueError("n must be positive")
    if rate == 0:
        return -pv / n
    factor = (1 + rate) ** n
    return -(pv * factor) * rate / (factor - 1)


def remaining_balance(principal: float, rate: float, payment: float, periods: int) -> float:
    if periods < 0:
        raise ValueError("periods must be non-negative")
    if periods == 0:
        return principal
    if rate == 0:
        return principal - payment * periods
    factor = (1 + rate) ** periods
    return principal * factor - payment * (factor - 1) / rate


def edate(value: date, months: int) -> date:
    month_index = value.year * 12 + value.month - 1 + months
    year, month = divmod(month_index, 12)
    month += 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def xirr(flows: list[float], dates: list[date]) -> float | None:
    if len(flows) != len(dates) or not flows or not any(flow < 0 for flow in flows) or not any(
        flow > 0 for flow in flows
    ):
        return None
    start = dates[0]
    periods = [(day - start).days / 365 for day in dates]

    def value(rate: float) -> float:
        return sum(flow / (1 + rate) ** period for flow, period in zip(flows, periods, strict=True))

    low, high = -0.99, 10.0
    low_value, high_value = value(low), value(high)
    if low_value == 0:
        return low
    if high_value == 0:
        return high
    if low_value * high_value > 0:
        lower_log = math.log1p(low)
        upper_log = math.log1p(high)
        brackets = []
        previous_rate = low
        previous_value = low_value
        for index in range(1, 400):
            log_rate = lower_log + (upper_log - lower_log) * index / 399
            current_rate = math.expm1(log_rate)
            current_value = value(current_rate)
            if current_value == 0:
                return current_rate
            if (previous_value < 0 < current_value) or (current_value < 0 < previous_value):
                brackets.append((previous_rate, current_rate, previous_value, current_value))
            previous_rate = current_rate
            previous_value = current_value
        if not brackets:
            return None
        low, high, low_value, high_value = min(
            brackets,
            key=lambda bracket: abs((bracket[0] + bracket[1]) / 2 - 0.1),
        )

    rate = 0.1
    if not low < rate < high:
        rate = (low + high) / 2
    for _ in range(100):
        npv = value(rate)
        if abs(npv) < 1e-10:
            return rate
        if low_value * npv <= 0:
            high, high_value = rate, npv
        else:
            low, low_value = rate, npv
        derivative = sum(
            -period * flow / (1 + rate) ** (period + 1)
            for flow, period in zip(flows, periods, strict=True)
        )
        newton = rate - npv / derivative if derivative and math.isfinite(derivative) else math.nan
        rate = newton if low < newton < high and math.isfinite(newton) else (low + high) / 2
        if high - low < 1e-12:
            return (low + high) / 2
    return (low + high) / 2
