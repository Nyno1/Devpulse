from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError
from app.core.redis import get_redis
from app.core.security import INVALID_TOKEN, TokenPayload, decode_access_token
from app.database.session import get_db
from app.models import User
from app.services.token_blocklist import TokenBlocklist
from app.services.user import UserService
from app.services.monitor import MonitorService
from app.services.monitor_check import MonitorCheckService
from app.services.incident import IncidentService
from app.services.analytics import AnalyticsService
from app.services.status_page import StatusPageService
from app.services.public_status import PublicStatusService
from app.services.notification_preference import NotificationPreferenceService


# auto_error=False: kita sendiri yang membalas 401 dengan format error yang konsisten.
bearer_scheme = HTTPBearer(auto_error=False)

DbSession = Annotated[AsyncSession, Depends(get_db)]


def get_user_service(db: DbSession) -> UserService:
    return UserService(db)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]

def get_monitor_service(db: DbSession) -> MonitorService:
    return MonitorService(db)

MonitorServiceDep = Annotated[MonitorService, Depends(get_monitor_service)]

def get_monitor_check_service(db: DbSession) -> MonitorCheckService:
    return MonitorCheckService(db)


MonitorCheckServiceDep = Annotated[MonitorCheckService, Depends(get_monitor_check_service)]

def get_token_blocklist(redis: Annotated[Redis, Depends(get_redis)]) -> TokenBlocklist:
    return TokenBlocklist(redis)


BlocklistDep = Annotated[TokenBlocklist, Depends(get_token_blocklist)]

def get_incident_service(db: DbSession) -> IncidentService:
    return IncidentService(db)


IncidentServiceDep = Annotated[IncidentService, Depends(get_incident_service)]

def get_analytics_service(db: DbSession) -> AnalyticsService:
    return AnalyticsService(db)


AnalyticsServiceDep = Annotated[AnalyticsService, Depends(get_analytics_service)]

def get_public_status_service(db: DbSession) -> PublicStatusService:
    return PublicStatusService(db)


PublicStatusServiceDep = Annotated[PublicStatusService, Depends(get_public_status_service)]

def get_status_page_service(db: DbSession) -> StatusPageService:
    return StatusPageService(db)


StatusPageServiceDep = Annotated[StatusPageService, Depends(get_status_page_service)]


def get_notification_preference_service(db: DbSession) -> NotificationPreferenceService:
    return NotificationPreferenceService(db)


NotificationPreferenceServiceDep = Annotated[NotificationPreferenceService, Depends(get_notification_preference_service)]


async def get_token_payload(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    blocklist: BlocklistDep,
) -> TokenPayload:
    if credentials is None:
        raise AuthenticationError("Token autentikasi tidak ditemukan")
    payload = decode_access_token(credentials.credentials)
    if await blocklist.is_blocked(payload.jti):
        raise AuthenticationError(INVALID_TOKEN)
    return payload


TokenPayloadDep = Annotated[TokenPayload, Depends(get_token_payload)]


async def get_current_user(payload: TokenPayloadDep, service: UserServiceDep) -> User:
    user = await service.get_by_id(payload.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError(INVALID_TOKEN)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
