from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CategoryBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)


class CategoryCreate(CategoryBase):
    pass


class CategoryRead(CategoryBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class ExpenseBase(BaseModel):
    category_id: int
    title: str = Field(..., min_length=1, max_length=300)
    amount: Decimal = Field(..., gt=0)
    expense_date: date
    notes: str | None = None


class ExpenseCreate(ExpenseBase):
    pass


class ExpenseRead(ExpenseBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    receipt_path: str | None
    created_at: datetime


class SummaryRow(BaseModel):
    category_id: int
    category_name: str
    total: Decimal
    count: int


class SummaryResponse(BaseModel):
    from_date: date | None
    to_date: date | None
    category_id: int | None
    rows: list[SummaryRow]
    grand_total: Decimal


class PlannedExpenseBase(BaseModel):
    category_id: int
    title: str = Field(..., min_length=1, max_length=300)
    amount: Decimal = Field(..., gt=0)
    due_date: date
    notes: str | None = None


class PlannedExpenseCreate(PlannedExpenseBase):
    pass


class PlannedExpenseRead(PlannedExpenseBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class PlannedSummaryResponse(BaseModel):
    rows: list[SummaryRow]
    grand_total: Decimal
