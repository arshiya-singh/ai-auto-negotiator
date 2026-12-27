"""Read-only, single-page US inventory research. No buyer profile access."""

import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

Name = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")]
Vin = Annotated[str, Field(pattern="^[A-HJ-NPR-Z0-9]{17}$")]


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


class Search(Filters):
    zip: str = Field(pattern=r"^[0-9]{5}$")
    make: Name
    model: Name
    year: int = Field(ge=1990, le=2100)
    condition: Literal["new", "used", "certified"]
    trim: Name | None = None
    radius: int = Field(default=50, ge=1, le=250)
    limit: int = Field(default=5, ge=1, le=20)

    def arguments(self) -> dict:
        return {
            "near": {"zip": self.zip, "radius_miles": self.radius},
            "make": [self.make],
            "model": [self.model],
            "year_min": self.year,
            "year_max": self.year,
            "condition": [self.condition],
            "limit": self.limit,
            **({"trim": [self.trim]} if self.trim else {}),
        }


class Detail(Filters):
    vin: Vin
    rooftop_slug: Name | None = None

    def arguments(self) -> dict:
        return self.model_dump(exclude_none=True)


class Decode(Filters):
    vin: Vin

    def arguments(self) -> dict:
        return {"vin": self.vin}


class VehicleSpecs(BaseModel):
    vin: Vin
    year: StrictInt
    make: Name
    model: Name
    trim: Name | None = None
    fuel_type: Name | None = None
    drivetrain: Name | None = None
    source: Literal["nhtsa_vpic"]


class Dealer(BaseModel):
    name: Name
    city: str | None = None
    state: str | None = None
    distance_miles: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    dti_grade: str | None = None
    caredge_url: str | None = None


class Listing(BaseModel):
    """Only retain relevant fields, not raw descriptions, phone numbers or images."""

    vin: Vin
    rooftop_slug: Name
    dealer: Dealer
    year: StrictInt
    make: Name
    model: Name
    trim: str | None = None
    condition: str
    miles: StrictInt | None = None
    in_transit: bool | None = None
    listed_as_of: str | None = None
    source: str | None = None
    price: str | None = None
    msrp: str | None = None
    price_with_fees: str | None = None
    doc_fee: str | None = None
    drivetrain: str | None = None
    exterior_color: str | None = None

    @field_validator("price", "msrp", "price_with_fees", "doc_fee")
    @classmethod
    def valid_amount(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(
            r"[0-9]{1,10}(?:\.[0-9]{1,2})?", value
        ):
            raise ValueError("Expected USD decimal string")
        return value

    def facts(self, freshness: dict) -> dict:
        result = self.model_dump(exclude_none=True)
        for field in ("price", "msrp", "price_with_fees", "doc_fee"):
            if field in result:
                cents = int(Decimal(result.pop(field)) * 100)
                key = "asking_price" if field == "price" else field
                result[key + "_cents"] = cents
        info = freshness.get(self.rooftop_slug, freshness)
        result["provider_freshness"] = (
            info.get("status", "unknown") if isinstance(info, dict) else "unknown"
        )
        return result


def normalize(query: Search | Detail, envelope: dict) -> dict:
    data = envelope.get("data")
    if not isinstance(data, dict):
        raise TypeError("Missing data")
    rows = data.get("rows") if isinstance(query, Search) else [data]
    if not isinstance(rows, list):
        raise TypeError("Invalid listing response")
    freshness = envelope.get("freshness") or {}
    if not isinstance(freshness, dict):
        raise TypeError("Invalid freshness")
    retrieved = datetime.now(UTC)
    listings = []
    seen = set()
    skipped = 0
    for row in rows:
        try:
            listing = Listing.model_validate(row)
        except ValueError:
            skipped += 1
            continue
        if isinstance(query, Detail) and (
            listing.vin != query.vin
            or (query.rooftop_slug and listing.rooftop_slug != query.rooftop_slug)
        ):
            raise ValueError("Unexpected vehicle")
        key = (listing.vin, listing.rooftop_slug)
        if key in seen:
            skipped += 1
            continue
        seen.add(key)
        facts = listing.facts(freshness)
        if listing.listed_as_of is not None:
            try:
                as_of = datetime.fromisoformat(listing.listed_as_of)
                if as_of.tzinfo and as_of <= retrieved:
                    facts["listing_age_days"] = (retrieved - as_of).days
            except ValueError:
                pass
        listings.append(facts)
    if rows and not listings:
        raise ValueError("No usable records")
    return {
        "status": "ok" if listings else "no_matches",
        "retrieved_at": retrieved.isoformat(),
        "source": "CarEdge MCP",
        "query": query.model_dump(exclude_none=True),
        "provider_total": data.get("total"),
        "more_pages": bool(data.get("next_cursor")),
        "skipped_rows": skipped,
        "listings": listings,
        "notice": "Listed asking prices in USD cents, not sold prices, OTD quotes or lease programs. Verify trim, listing date and availability.",
    }
