from fastapi import APIRouter

from domain import frame_routes, lightbox_routes, scan_routes

router=APIRouter()
router.include_router(frame_routes.router)
router.include_router(scan_routes.router)
router.include_router(lightbox_routes.router)
