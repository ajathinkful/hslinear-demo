from typing import Dict
import logging
from app.funcs.deal_update_logic import DealStage, DealUpdateLogic, MilestoneGroups, Milestone
from app.services.hubspot_service import hubspot_service
import json
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

deal_update_logic = DealUpdateLogic()


def handle_project_creation(project_name: str):
    """Handle 'create' action for a project, creating a deal in HubSpot."""
    if not project_name:
        return {"error": "Project name not found in payload"}, 400

    logger.info("Creating deal in HubSpot called: %s", project_name)
    try:
        hubspot_service.create_deal_in_hubspot(project_name)
        return {"message": "Deal created in HubSpot successfully"}, 200
    except Exception as e:
        logger.error(
            "Failed to create deal in HubSpot for project '%s': %s", project_name, e
        )
        return {"error": "Failed to create deal in HubSpot"}, 500


def handle_issue_or_project_update(payload: Dict):
    """Handles updates to Issues or Projects."""
    deal_name = deal_update_logic.extract_deal_name(payload)
    if not deal_name:
        return {"error": "Deal name not found in payload"}, 400

    deal_ids = hubspot_service.get_deal_ids_by_name(deal_name)
    if not deal_ids:
        return {"error": "No deals found for the given name"}, 400

    if len(deal_ids) > 1:
        logger.warning(
            "Multiple deals found for name '%s'. Deal IDs: %s", deal_name, deal_ids
        )
        return {
            "error": "Multiple deals found for name '%s'. Deal IDs: %s"
            % (deal_name, deal_ids)
        }, 400

    deal_id = deal_ids[0]

    action = payload.get("action")
    data = payload.get("data") or {}
    updated_at = data.get("updatedAt")

    if action == "update" and "state" in data:
        title = data.get("title", "")
        state_name = data.get("state", {}).get("name")

        if "Asset allocation mix" in title:
            relevant_data = extract_relevant_data_for_html_update(payload)
            return check_and_update_or_create_note(deal_id, relevant_data)

        elif "Attach signed LOI" in title and state_name == "Done":
            if updated_at:
                try:
                    parsed_date = datetime.fromisoformat(updated_at)
                    loi_sign_date = parsed_date.date().isoformat()
                    hubspot_service.update_deal_property(
                        deal_id, "loi_sign_date", loi_sign_date
                    )
                except ValueError:
                    logger.error(
                        "Invalid `updatedAt` format: %s. Skipping update.", updated_at
                    )
            else:
                logger.warning("updatedAt is None; skipping LOI sign date update.")

        

    if action == "update" and "status" in data:
        current_status = data.get("status", {}).get("name", "")
        milestones = data.get("milestones", [])
        linear_deal_id = data.get("id", "")
        return handle_project_status_update(
            current_status, deal_id, deal_name, milestones, linear_deal_id
        )

    return deal_update_logic.log_unhandled_action_to_console(payload)


def handle_project_status_update(
    current_status: str,
    deal_id: str,
    deal_name: str,
    milestones: list,
    linear_deal_id: str,
):
    """Handle updates to project statuses."""

    try:
        deal = hubspot_service.get_deal_by_id(deal_id)
        if deal is None:
            logger.error(
                "Deal not found or could not be fetched for deal ID %s.", deal_id
            )
            return {
                "message": "Could not get HubSpot deal associated with ID %s. No change to stage ID made."
                % deal_id
            }, 400
        stage_id = deal.properties.get("dealstage")
    except Exception as e:
        logger.error("Error retrieving deal: %s", e)
        return {
            "message": "Could not get hubspot deal associated with id of %s. No change to stage id made."
            % deal_id
        }, 400

    if current_status == "In Progress":
        if stage_id is None:
            stage_id = DealStage.RIA_INTERNAL_SIGNOFF.value
            hubspot_service.update_deal_stage(deal_id, stage_id)
            logger.info("Stage was not set. Initialized stage to 'Pre-LOI'.")
        elif stage_id == DealStage.RIA_INTERNAL_SIGNOFF.value:
            logger.info("Stage is already 'Pre-LOI'. ")

    milestone_name_to_id = {
        milestone["name"]: milestone["id"] for milestone in milestones
    }

    if current_status == "Canceled":
        milestone_name = Milestone.PRE_REQS.value
        milestone_issue = "Attach signed LOI"
        milestone_id = ""
        for milestone in milestones:
            if milestone["name"] == milestone_name:
                milestone_id = milestone["id"]
                break

        if milestone_id:
            logger.info("%s, %s, %s", linear_deal_id, milestone_id, milestone_name)
            deal_update_logic.handle_cancelled_cases(
                linear_deal_id,
                milestone_id,
                milestone_issue,
                deal_name,
            )
            return {"message": "Handled cancellation case."}, 200
        else:
            return {"message": f"Milestone '{milestone_name}' not found."}, 404

    completed_stages = []

    for group_key, group_info in MilestoneGroups.MILESTONE_STAGE_GROUPS.items():
        next_stage = deal_update_logic.check_milestone_group_completion(
            group_key, group_info, milestone_name_to_id
        )
        if next_stage:
            completed_stages.append(next_stage)

    final_stage = deal_update_logic.determine_highest_stage(completed_stages)

    if current_status == "In Progress" and stage_id not in [
        DealStage.RIA_INTERNAL_SIGNOFF.value,
        DealStage.DEPLOYMENT.value,
        DealStage.PARTNER_FIRM_ROLLOUT.value,
        DealStage.FUND_LAUNCH.value,
    ]:
        if stage_id != DealStage.RIA_INTERNAL_SIGNOFF.value:
            deal_update_logic.update_deal_stage(
                deal_id, DealStage.RIA_INTERNAL_SIGNOFF.value, stage_id
            )

    if final_stage and final_stage != stage_id:
        deal_update_logic.update_deal_stage(deal_id, final_stage, stage_id)


def extract_relevant_data_for_html_update(payload: Dict) -> Dict:
    """Extract relevant information for an HTML table update."""
    data = payload.get("data", {})
    title = data.get("title", "")
    description_data_str = data.get("descriptionData", "{}")

    try:
        description_data = json.loads(description_data_str)
    except json.JSONDecodeError as e:
        logger.error(
            "Failed to parse descriptionData: %s. Error: %s", description_data_str, e
        )
        raise ValueError("Invalid descriptionData: JSON decoding failed.") from e

    allocation_mix = "TBD"
    target_launch_date = "TBD"
    target_first_close_total = "TBD"
    target_overall_fundraise = "TBD"

    if "content" in description_data:
        for item in description_data["content"]:
            if item.get("type") == "table":
                for row in item.get("content", []):
                    if row.get("type") == "table_row":
                        cells = row.get("content", [])
                        if len(cells) == 2:
                            item_name = ""
                            response_value = ""

                            for cell in cells[0].get("content", []):
                                for text in cell.get("content", []):
                                    item_name += text.get("text", "").strip()
                            for cell in cells[1].get("content", []):
                                for text in cell.get("content", []):
                                    response_value += text.get("text", "").strip()

                            if "Allocation mix" in item_name:
                                allocation_mix = response_value or "TBD"
                            elif "Target launch date" in item_name:
                                target_launch_date = response_value or "TBD"
                            elif "Target first close total" in item_name:
                                target_first_close_total = response_value or "TBD"
                            elif "Target overall fundraise" in item_name:
                                target_overall_fundraise = response_value or "TBD"

    return {
        "title": title,
        "allocation_mix": allocation_mix,
        "target_launch_date": target_launch_date,
        "target_first_close_total": target_first_close_total,
        "target_overall_fundraise": target_overall_fundraise,
    }


def check_and_update_or_create_note(deal_id: str, extracted_data: Dict) -> dict:
    """
    Check if a note with the hidden template marker exists.
    If it exists, update the note with the extracted data; if not, create a new note with the extracted data.

    :param deal_id: The ID of the deal to check for notes.
    :param extracted_data: A dictionary containing the extracted data (title, allocation_mix, etc.).
    :return: The updated or newly created note object.
    """
    template_marker = "## Asset allocation mix - Do Not Edit"
    notes = hubspot_service.search_notes_for_marker(deal_id, template_marker)

    for note in notes:
        if template_marker in note["content"]:
            note_id = note["id"]
            new_content = format_note_content(extracted_data)
            updated_note = hubspot_service.update_note(note_id, new_content)
            if updated_note:
                return {"message": f"Note {note_id} updated successfully."}
            else:
                return {"error": "Failed to update existing note."}

    content = format_note_content(extracted_data)
    created_note = hubspot_service.create_note(deal_id, content)
    if created_note:
        return {"message": f"New note created and associated with deal {deal_id}."}
    else:
        return {"error": "Failed to create new note."}


def format_note_content(extracted_data: Dict) -> str:
    """
    Format the extracted data into the content structure for the note, including the hidden marker.

    :param extracted_data: A dictionary containing the extracted data.
    :return: A string representing the formatted content for the note.
    """
    title = extracted_data.get("title", "No Title")
    allocation_mix = extracted_data.get("allocation_mix", "TBD")
    target_launch_date = extracted_data.get("target_launch_date", "TBD")
    target_first_close_total = extracted_data.get("target_first_close_total", "TBD")
    target_overall_fundraise = extracted_data.get("target_overall_fundraise", "TBD")

    content = f"""
    ## Asset allocation mix - Do Not Edit
    <h3>{title}</h3>
    <table style="border-collapse: collapse; width: 100%;">
        <tr>
            <th style="border: 1px solid black; padding: 8px;">Item</th>
            <th style="border: 1px solid black; padding: 8px;">Response</th>
        </tr>
        <tr>
            <td style="border: 1px solid black; padding: 8px;">Allocation Mix</td>
            <td style="border: 1px solid black; padding: 8px;">{allocation_mix}</td>
        </tr>
        <tr>
            <td style="border: 1px solid black; padding: 8px;">Target Launch Date</td>
            <td style="border: 1px solid black; padding: 8px;">{target_launch_date}</td>
        </tr>
        <tr>
            <td style="border: 1px solid black; padding: 8px;">Target First Close Total</td>
            <td style="border: 1px solid black; padding: 8px;">{target_first_close_total}</td>
        </tr>
        <tr>
            <td style="border: 1px solid black; padding: 8px;">Target Overall Fundraise</td>
            <td style="border: 1px solid black; padding: 8px;">{target_overall_fundraise}</td>
        </tr>
    </table>
    <p>Make sure Confluence is updated.</p>
    <p>Once complete with RIA, mark as complete, and tag Malone, who will then add managers.</p>
    """
    return content
