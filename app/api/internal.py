"""S2-CRM 字典的本地桩：路径与真实接口一致，便于联调时一键切换。"""
from __future__ import annotations

from fastapi import APIRouter

from app.integrations.crm_dict import EMBEDDED_LEVELS

router = APIRouter(prefix="/internal", tags=["internal-stub"])


@router.get("/dict/membership-levels")
def membership_levels():
    """S2-CRM 契约：{"levels": [{"code", "name", "order"}]}。"""
    return {
        "levels": [
            {"code": level.code, "name": level.name, "order": level.order} for level in EMBEDDED_LEVELS
        ]
    }

