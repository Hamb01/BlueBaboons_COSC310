"""Read-only order reporting routes."""

from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_active_user, get_reporting_service
from app.schemas.report_schema import OrderReportsResponse
from app.schemas.user_schema import User
from app.services.reporting_service import ReportingService

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get(
    "/orders",
    response_model=OrderReportsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Order Reports",
    description=(
        "Returns delivered revenue by restaurant and item rankings from delivered "
        "orders, plus order counts by status. Restaurant administrators can view "
        "all restaurants; restaurant owners can view only their own restaurants."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"description": "Not authorized to view reports"},
    },
)
def get_order_reports(
    user: User = Depends(get_current_active_user),
    service: ReportingService = Depends(get_reporting_service),
) -> OrderReportsResponse:
    """Return read-only order reports to an authorized restaurant administrator."""
    return service.get_order_reports(user)
