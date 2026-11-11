from typing import Annotated

from fast_api.repository.database import get_db, CurrentSession
from fastapi import APIRouter

from fast_api.schemas.create_wallet_request import CreateWalletRequest
from fast_api.schemas.operations_request import OperationsRequest
from fast_api.service import operations as operations_service
from sqlalchemy.orm import Session

router = APIRouter( prefix="/operations", tags=["operations"])


@router.post("/income")
def add_income(operation: OperationsRequest, session: CurrentSession):
    operations_service.add_income(session, operation)


@router.post("/expanse")
def add_expense(operation: OperationsRequest, session: CurrentSession):
    operations_service.add_expense(session, operation)
