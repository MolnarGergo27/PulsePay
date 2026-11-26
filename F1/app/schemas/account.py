from pydantic import BaseModel, Field, computed_field, field_validator
from typing import Literal
from decimal import Decimal
from datetime import datetime

Currency = Literal["HUF", "EUR", "USD"]

class AccountCreate(BaseModel):
    owner_id: str
    currency: Currency
    initial_balance: Decimal = Field(default=Decimal("0.00"), ge=0, decimal_places=2)
    iban: str
    
    @field_validator("iban", mode="before")
    @classmethod
    def normalize_iban(cls, value: str) -> str:
        if isinstance(value, str):
            return "".join(value.split()).upper()
        return value
    
class AccountResponse(BaseModel):
    id: str
    owner_id: str
    iban: str
    currency: Currency
    available_balance: Decimal
    reserved_balance: Decimal
    updated_at: datetime
    
    @computed_field
    @property
    def total_balance(self) -> Decimal:
        return self.reserved_balance + self.available_balance