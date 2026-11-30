"""Root router. Sub-routers are tried in the order they are included."""

from aiogram import Router

from bot.handlers import (
    admin,
    autoposts,
    channels,
    common,
    fallback,
    membership,
    moderation,
    onboarding,
    posts,
    prompts,
    settings,
)

router = Router(name="root")
router.include_routers(
    membership.router,
    common.router,
    onboarding.router,
    channels.router,
    prompts.router,
    autoposts.router,
    posts.router,
    moderation.router,
    settings.router,
    admin.router,
    # The fallback router must stay last: it answers everything nobody else handled.
    fallback.router,
)

__all__ = ["router"]
