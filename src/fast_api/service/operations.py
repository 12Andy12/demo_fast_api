from fast_api.schemas.create_wallet_request import CreateWalletRequest
from fast_api.schemas.operations_request import OperationsRequest
from sqlalchemy.orm import Session


def add_income(session: Session, operation: OperationsRequest):
    pass


def add_expense(session: Session, operation: OperationsRequest):
    pass
