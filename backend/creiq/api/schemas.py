from typing import Annotated, Literal

from pydantic import BaseModel, Field


class RadiusArea(BaseModel):
    type: Literal["radius"]
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)
    radius_m: float = Field(gt=0)


class PolygonArea(BaseModel):
    type: Literal["polygon"]
    geometry: dict


class GeographyArea(BaseModel):
    type: Literal["geography"]
    geography_id: int


TradeAreaRequest = Annotated[RadiusArea | PolygonArea | GeographyArea, Field(discriminator="type")]
