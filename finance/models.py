"""Confirmed inputs. Missing amounts remain unknown, never implicit zeroes."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Cents = Annotated[int, Field(strict=True, ge=0, le=10**12)]
Months = Annotated[int, Field(strict=True, gt=0, le=600)]
Rate = Annotated[Decimal, Field(ge=0, le=1, decimal_places=12, allow_inf_nan=False)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Vehicle(Record):
    vehicle_id: str = Field(min_length=1)
    description: str | None = None


class Limits(Record):
    max_monthly: Cents | None = None
    max_due: Cents | None = None
    max_otd: Cents | None = None
    min_annual_miles: int | None = Field(default=None, strict=True, gt=0)


class SigningBreakdown(Record):
    """Amounts actually collected at signing; security_deposit aggregates refundable deposits."""

    first_payment: Cents | None = None
    capitalized_cost_reduction: Cents | None = None
    acquisition_fee: Cents | None = None
    registration_fee: Cents | None = None
    documentation_fee: Cents | None = None
    upfront_taxes: Cents | None = None
    security_deposit: Cents | None = None
    other_fees: Cents | None = None


class Lease(Record):
    kind: Literal["lease"]
    vehicle: Vehicle
    months: Months | None = None
    annual_miles: int | None = Field(None, strict=True, gt=0)
    monthly_with_tax: Cents | None = None
    due_at_signing: Cents | None = None
    due_at_signing_breakdown: SigningBreakdown | None = None
    capitalized_fees: (
        dict[
            Literal[
                "acquisition_fee", "registration_fee", "documentation_fee", "other_fees"
            ],
            Cents,
        ]
        | None
    ) = None
    first_payment_included: bool | None = Field(None, strict=True)
    refundable_in_due: Cents | None = None
    other_required_costs: Cents | None = None
    adjusted_cap: Cents | None = None
    residual: Cents | None = None
    base_monthly: Cents | None = None
    money_factor: Rate | None = None
    monthly_tax_rate: Rate | None = None

    @model_validator(mode="after")
    def validate_cash_flows(self):
        if self.due_at_signing is not None:
            minimum = self.refundable_in_due or 0
            if self.first_payment_included:
                minimum += self.monthly_with_tax or 0
            if minimum > self.due_at_signing:
                raise ValueError("Due at signing cannot cover the included amounts")
        if self.adjusted_cap == self.residual == 0:
            raise ValueError("Capitalized cost and residual cannot both be zero")
        return self


class Loan(Record):
    principal: Cents
    apr: Rate
    months: Months


class Purchase(Record):
    kind: Literal["purchase"]
    vehicle: Vehicle
    selling_price: Cents | None = None
    taxes: Cents | None = None
    fees: Cents | None = None
    addons: Cents | None = None
    unapplied_credits: Cents | None = None
    quoted_otd: Cents | None = None
    loan: Loan | None = None


Quote = Annotated[Lease | Purchase, Field(discriminator="kind")]


class Request(Record):
    quotes: list[Quote] = Field(min_length=1)
    limits: Limits = Field(default_factory=Limits)
