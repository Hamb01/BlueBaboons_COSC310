"""FastAPI app configuration and global exception handling for the Blue Baboons API."""



"""We used centralized error handling through exception translators to map domain exceptions to 
HTTP responses. This allows us to keep our route handlers clean and focused on business logic, while still providing 
meaningful error messages to clients.
***Accredited to: Issac ***"""
import logging
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import (
    get_swagger_ui_html,
    get_swagger_ui_oauth2_redirect_html,
)
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.api.routes import (
    cart_routes,
    customer_routes,
    delivery_routes,
    health_routes,
    menu_routes,
    order_routes,
    report_routes,
    restaurant_routes,
    user_authentication_routes,
)
from app.core.config import get_settings
from app.core.exceptions import (
    AccountNotActiveError,
    BadDataInPersistenceLayerError,
    CartItemNotFoundError,
    CartRestaurantConflictError,
    CheckoutConflictError,
    DataPersistenceError,
    DeliveryNotFoundError,
    DomainError,
    EmptyMenuError,
    ExpiredTokenError,
    InsufficientBalanceError,
    InvalidRequestError,
    MenuItemNotFoundError,
    MenuItemUnavailableError,
    OrderNotFoundError,
    RestaurantNotFoundError,
    ServerError,
    TokenBelongsToUnknownUserError,
    TokenIsInvalidError,
    UserNameAlreadyTakenError,
    UserAuthenticationError,
    UserNotAuthorizedError,
    UserNotFoundError,
)
from app.schemas.exception_schema import System_Error_Message

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "COSC 310 VFood-Delivery Application REST API by Team Blue Baboons.\n\n"
        "Foundation setup providing service health verification and OpenAPI "
        "documentation."
    ),
    docs_url=None,
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)


@app.get("/docs", include_in_schema=False)
async def swagger_ui_html(request: Request) -> HTMLResponse:
    """Serve Swagger UI without unused OAuth client credential inputs."""
    root_path = request.scope.get("root_path", "").rstrip("/")
    if app.openapi_url is None:
        raise RuntimeError("Swagger UI requires the OpenAPI schema to be enabled.")
    openapi_url = root_path + app.openapi_url
    oauth2_redirect_url = app.swagger_ui_oauth2_redirect_url
    if oauth2_redirect_url:
        oauth2_redirect_url = root_path + oauth2_redirect_url

    response = get_swagger_ui_html(
        openapi_url=openapi_url,
        title=f"{app.title} - Swagger UI",
        oauth2_redirect_url=oauth2_redirect_url,
        init_oauth=app.swagger_ui_init_oauth,
        swagger_ui_parameters=app.swagger_ui_parameters,
    )
    html = response.body.decode("utf-8").replace(
        "</body>",
        """
        <script>
        const hideOAuthClientCredentialFields = () => {
            for (const id of [
                "client_id_password",
                "client_secret_password",
                "password_type",
            ]) {
                const input = document.getElementById(id);
                const label = document.querySelector(`label[for="${id}"]`);
                if (input) input.required = false;
                const row =
                    input?.closest(".row") ||
                    label?.closest(".row") ||
                    input?.parentElement?.parentElement;
                if (row) row.style.display = "none";
            }

            const passwordType = document.getElementById("password_type");
            if (passwordType && passwordType.value !== "request-body") {
                passwordType.value = "request-body";
                passwordType.dispatchEvent(new Event("change", { bubbles: true }));
            }
        };
        new MutationObserver(hideOAuthClientCredentialFields).observe(
            document.body,
            { childList: true, subtree: true },
        );
        hideOAuthClientCredentialFields();
        </script>
        </body>
        """,
    )
    return HTMLResponse(content=html, status_code=response.status_code)


if app.swagger_ui_oauth2_redirect_url:
    async def swagger_ui_oauth2_redirect(_: Request) -> HTMLResponse:
        return get_swagger_ui_oauth2_redirect_html()

    app.add_route(
        app.swagger_ui_oauth2_redirect_url,
        swagger_ui_oauth2_redirect,
        include_in_schema=False,
    )


# Enable CORS for local development and frontend clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health_routes.router)
app.include_router(restaurant_routes.router)
app.include_router(menu_routes.router)
app.include_router(user_authentication_routes.router)
app.include_router(customer_routes.router)
app.include_router(cart_routes.router)
app.include_router(delivery_routes.router)
app.include_router(order_routes.router)
app.include_router(report_routes.router)

# The development checkout includes these assets. The split release serves them via nginx.
frontend_dir = Path(__file__).resolve().parent / "frontend"
if frontend_dir.is_dir():
    app.mount("/ui", StaticFiles(directory=frontend_dir, html=True), name="frontend")


@app.get("/", tags=["Root"], summary="API Root Overview")
def root_overview():
    """Return links to the service documentation and core endpoints."""
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "documentation": "/docs",
        "restaurants": "/restaurants",
        "health_check": "/health",
    }


# Create a simple logger to keep track of errors that arise while using the system
log_file = settings.base_dir / "docs" / "ErrorLog.log"
log_file.parent.mkdir(parents=True, exist_ok=True)
log_file.touch(exist_ok=True)
logging.basicConfig(filename=str(log_file))
error_logger = logging.getLogger(__name__)


@app.exception_handler(DomainError)
def handle_application_domain_exceptions(
    _request: Request, exception: DomainError
) -> JSONResponse:
    """Map domain exceptions to their corresponding HTTP responses."""
    if isinstance(exception, (InvalidRequestError,)):
        exception.status_code = status.HTTP_400_BAD_REQUEST
    elif isinstance(
        exception,
        (
            ExpiredTokenError,
            TokenBelongsToUnknownUserError,
            TokenIsInvalidError,
            UserAuthenticationError,
        ),
    ):
        exception.status_code = status.HTTP_401_UNAUTHORIZED
    elif isinstance(
        exception,
        (
            AccountNotActiveError,
            UserNotAuthorizedError,
        ),
    ):
        exception.status_code = status.HTTP_403_FORBIDDEN
    elif isinstance(
        exception,
        (
            RestaurantNotFoundError,
            MenuItemNotFoundError,
            CartItemNotFoundError,
            EmptyMenuError,
            OrderNotFoundError,
            UserNotFoundError,
            DeliveryNotFoundError,
        ),
    ):
        exception.status_code = status.HTTP_404_NOT_FOUND
    elif isinstance(
        exception,
        (
            CartRestaurantConflictError,
            CheckoutConflictError,
            InsufficientBalanceError,
            MenuItemUnavailableError,
            UserNameAlreadyTakenError,
        ),
    ):
        exception.status_code = status.HTTP_409_CONFLICT
    elif isinstance(
        exception,
        (
            ServerError,
            BadDataInPersistenceLayerError,
            DataPersistenceError,
        ),
    ):
        exception.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    else:
        exception.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        if not exception.message:
            exception.message = "An unknown error occurred"
        exception.details = f"{exception.details} Exception is not properly caught"

    error_message = System_Error_Message.model_validate(
        {
            "status_code": exception.status_code,
            "message": exception.message,
            "details": exception.details,
        }
    )

    error_logger.error(
        "Status code: %s, Message: %s, Details: %s",
        error_message.status_code,
        error_message.message,
        error_message.details,
    )

    return JSONResponse(
        status_code=error_message.status_code,
        content={
            "status_code": error_message.status_code,
            "message": error_message.message,
            "details": error_message.details,
        },
    )


@app.exception_handler(ValidationError)
def handle_system_exceptions(_request: Request, exception: ValidationError) -> JSONResponse:
    """Handle request-validation failures for Pydantic models."""
    error_count = exception.error_count()
    error_logger.error(
        "Status code: %s, Message: %s errors when validating model, Details: %s",
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        error_count,
        str(exception),
    )

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "status_code": status.HTTP_422_UNPROCESSABLE_CONTENT,
            "message": f"{error_count} errors when validating model",
            "details": "",
        },
    )