from typing import Dict, Optional, Tuple
import logging
from app.services.hubspot_service import hubspot_service
from app.services.linear import AllLinearAPIServices
from enum import Enum


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# class DealStage(Enum):
#     PRE_LOI = "appointmentscheduled"
#     DEPLOYMENT = "qualifiedtobuy"
#     PARTNER_FIRM_ROLLOUT = "presentationscheduled"
#     FUND_LAUNCH = "decisionmakerboughtin"
#     POST_LOI_LOST = "closedlost"
#     PRE_LOI_LOST = "246363807"

class Milestone(Enum):
    PRE_REQS = "Pre-reqs"
    DRAFT_FUND_FORMATION_DOCUMENTS = "Draft Fund Formation Documents"
    SELECT_UNDERLYING_MANAGERS = "Select Underlying Managers"
    OPERATIONS_KICK_OFF = "Operations Kick Off"
    FINALIZED_SOFTWARE_INSTANCE = "Finalized Software Instance"
    FINALIZE_FUND_FORMATION_DOCS = "Finalize Fund Formation Docs"
    CUSTODIAN_RECOGNITION = "Custodian Recognition"
    REPORTING_PROVIDER_RECOGNITION = "Reporting Provider Recognition"


class IssueTemplate(Enum):
    DEPLOYMENT_PRE_REQS = "Deployment Pre-reqs"
    LEGAL_KICK_OFF = "Legal Kick Off"
    FUND_FORMATION_DOCUMENTS = "Fund Formation Documents"


class DealStage(Enum):
    RIA_INTERNAL_SIGNOFF = "appointmentscheduled"
    DEPLOYMENT = "qualifiedtobuy"
    PARTNER_FIRM_ROLLOUT = "presentationscheduled"
    FUND_LAUNCH = "decisionmakerboughtin"
    POST_LOI_LOST = "closedlost"
    PRE_LOI_LOST = "closedlost"

class MilestoneGroups:
    MILESTONE_STAGE_GROUPS = {
        "m_group_1": {
            "milestone_names": [
                (Milestone.PRE_REQS.value, IssueTemplate.DEPLOYMENT_PRE_REQS.value)
            ],
            "next_stage": DealStage.DEPLOYMENT.value,
        },
        "m_group_2": {
            "milestone_names": [
                (
                    Milestone.DRAFT_FUND_FORMATION_DOCUMENTS.value,
                    IssueTemplate.LEGAL_KICK_OFF.value,
                    IssueTemplate.FUND_FORMATION_DOCUMENTS.value,
                ),
                (Milestone.SELECT_UNDERLYING_MANAGERS.value,),
                (Milestone.OPERATIONS_KICK_OFF.value,),
                (
                    Milestone.FINALIZED_SOFTWARE_INSTANCE.value,
                    "Obtain logo and branding kit",
                    "Create WL instance",
                    "SSO (optional)",
                    "Add initial users to software",
                ),
            ],
            "next_stage": DealStage.PARTNER_FIRM_ROLLOUT.value,
        },
        "m_group_3": {
            "milestone_names": [
                ("Gather feedback on fund docs", "Gather feedback on legal docs"),
                (Milestone.FINALIZE_FUND_FORMATION_DOCS.value,),
                (Milestone.CUSTODIAN_RECOGNITION.value,),
                (Milestone.REPORTING_PROVIDER_RECOGNITION.value,),
            ],
            "next_stage": DealStage.FUND_LAUNCH.value,
        },
    }


class DealUpdateLogic:
    STAGE_HIERARCHY: Dict[str, int] = {
        DealStage.RIA_INTERNAL_SIGNOFF.value: 1,
        DealStage.DEPLOYMENT.value: 2,
        DealStage.PARTNER_FIRM_ROLLOUT.value: 3,
        DealStage.FUND_LAUNCH.value: 4,
    }

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.linear_service = AllLinearAPIServices()

    def extract_deal_name(self, payload: Dict) -> str:
        if payload["type"] == "Issue":
            project = payload["data"].get("project")
            return project.get("name", "") if project else ""
        if payload["type"] == "Project":
            return payload["data"].get("name")
        return ""

    def is_milestone_complete(self, milestone_data: Dict) -> bool:
        return all(
            [
                issue["state"]["name"] == "Done" if issue["parent"] is None else True
                for issue in milestone_data["issues"]["nodes"]
            ]
        )

    def update_deal_stage(self, deal_id: str, new_stage_id: str, current_stage_id: str):
        """Update deal stage to the specified new stage only if it's a higher stage."""
        if self.STAGE_HIERARCHY.get(new_stage_id, -1) > self.STAGE_HIERARCHY.get(
            current_stage_id, -1
        ):
            hubspot_service.update_deal_stage(deal_id, new_stage_id)

            logger.info("Deal stage updated to '%s'.", new_stage_id)
            return {"message": f"Deal stage updated to '{new_stage_id}'"}, 200
        else:
            logger.warning(
                "Stage '%s' is not higher than current stage '%s'. No update made.",
                new_stage_id,
                current_stage_id,
            )
            return {
                "message": f"No update made. Current stage is '{current_stage_id}'. No change to '{new_stage_id}'."
            }, 200

    def check_milestone_group_completion(
        self, group_key: str, group_info: Dict, milestone_name_to_id: Dict[str, str]
    ):
        """Check if all milestones in a group are complete before triggering a stage change."""

        milestones_to_check = group_info["milestone_names"]
        next_stage = group_info["next_stage"]

        all_complete = True
        for milestone_tuple in milestones_to_check:
            milestone_found = False
            for milestone_name in milestone_tuple:
                milestone_id = milestone_name_to_id.get(milestone_name)

                if not milestone_id:
                    logger.warning(
                        "Milestone '%s' not found in the project", milestone_name
                    )
                    continue

                milestone_found = True
                milestone_data = self.linear_service.get_milestone_by_id(milestone_id)

                if not self.is_milestone_complete(milestone_data):
                    all_complete = False
                    logger.warning(
                        "Milestone '%s' (ID: %s) is not complete.",
                        milestone_name,
                        milestone_id,
                    )
                    break

                break

            if not milestone_found:
                all_complete = False

            if not all_complete:
                break

        if all_complete:
            return next_stage

    def log_unhandled_action_to_console(self, payload: Dict):
        """Log unhandled actions to the console."""
        action = payload.get("action")
        logger.info("Logged unhandled action '%s' to the console.", action)
        return {"message": f"No specific handling for action '{action}'"}, 200

    def determine_highest_stage(self, completed_stages: list) -> Optional[str]:
        """Determine the highest stage to update to based on completed stages."""

        stage_order = [
            DealStage.RIA_INTERNAL_SIGNOFF.value,
            DealStage.DEPLOYMENT.value,
            DealStage.PARTNER_FIRM_ROLLOUT.value,
            DealStage.FUND_LAUNCH.value,
        ]

        for stage in reversed(stage_order):
            if stage in completed_stages:
                return stage
        return None

    def handle_cancelled_cases(
        self,
        project_id: str,
        milestone_id: str,
        issue_title: str,
        deal_name: str,
    ) -> Tuple[Dict[str, str], int]:
        """Check the project status and handle the cancellation case."""
        project_status = self.linear_service.get_project_status_with_specific_issue(
            project_id=project_id, milestone_id=milestone_id, issue_title=issue_title
        )

        issue_status = project_status["issue_status"]

        deal_ids = hubspot_service.get_deal_ids_by_name(deal_name)

        if not deal_ids:
            logger.info("No HubSpot deals found for deal name: '%s'", deal_name)
            return {"message": "No HubSpot deals found."}, 400

        if len(deal_ids) > 1:
            logger.info("Multiple HubSpot deals found for deal name: '%s'", deal_name)
            return {
                "message": f"Multiple HubSpot deals found. Deal IDs: {deal_ids}"
            }, 400

        hubspot_deal_id = deal_ids[0]

        if issue_status == "Done":
            hubspot_deal_stage = DealStage.POST_LOI_LOST
        else:
            hubspot_deal_stage = DealStage.PRE_LOI_LOST

        update_response = hubspot_service.update_deal_stage(
            hubspot_deal_id, hubspot_deal_stage.value
        )

        if update_response:
            logger.info(
                "Successfully updated HubSpot deal %s to stage %s.",
                hubspot_deal_id,
                hubspot_deal_stage,
            )
            return {"message": "Deal stage updated successfully."}, 200
        else:
            logger.info("Failed to update HubSpot deal %s.", hubspot_deal_id)
            return {"message": "Failed to update deal stage."}, 500
