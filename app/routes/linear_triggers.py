from typing import Dict
import logging
from fastapi import APIRouter, Request, Depends
from app.funcs.deal_update_logic import DealUpdateLogic
from app.funcs.linear_triggers_helper_funcs import (
    handle_issue_or_project_update,
    handle_project_creation,
)
from app.auth import validate_linear_signature

router = APIRouter(prefix="/linear")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@router.post("/webhook")
async def handle_webhook(request: Request):
    try:
        body = await request.body()
        validate_linear_signature(request, body)

        payload = await request.json()
        action = payload.get("action")
        update_type = payload.get("type")

        if not action or not update_type:
            return {"error": "Invalid payload structure"}

        deal_update_logic = DealUpdateLogic()

        if update_type == "Project" and action == "create":
            project_name = payload.get("data", {}).get("name")
            response, status_code = handle_project_creation(project_name)
            return response

        elif update_type == "Issue" or update_type == "Project":
            return handle_issue_or_project_update(payload)

        return deal_update_logic.log_unhandled_action_to_console(payload)

    except Exception as e:
        logger.error("Error processing webhook: %s", str(e))
        return {"error": "Something unexpected happened while processing linear webhook"}