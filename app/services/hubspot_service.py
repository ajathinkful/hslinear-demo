from typing import List, Any, Optional
import re
import html2text
import hubspot
from hubspot.crm.objects.calls import SimplePublicObject
from hubspot.crm.deals import SimplePublicObjectInput
from datetime import datetime
from hubspot.crm.associations import ApiException
from app.services.get_secret import get_secret
import logging

logger = logging.getLogger(__name__)


class HubSpotService():
    def __init__(self):
        self.client = hubspot.Client.create(access_token=self.api_key)

    @property
    def api_key(self):
        return get_secret("HUBSPOT_API_KEY")

    def get_notes_for_deal(self, deal_id: str) -> List[str]:
        """
        Get notes for a deal

        :param deal_id:
        :return:
        """
        object_type = "deals"
        associations = self.client.crm.associations.v4.basic_api.get_page(
            object_type, deal_id, "notes"
        )

        notes = []
        for association in associations.results:
            note_id = association.to_object_id
            note = self.client.crm.objects.notes.basic_api.get_by_id(
                note_id,
                properties=["hs_note_body"],
            )
            html_note = note.properties.get("hs_note_body")
            if html_note:
                text_maker = html2text.HTML2Text()
                text_maker.ignore_links = True
                plain_text = text_maker.handle(html_note)
                notes.append(plain_text.strip())

        return notes

    def search_notes_for_marker(self, deal_id: str, marker: str) -> List[dict]:
        """
        Search for notes associated with a deal that contain a specific marker.

        :param deal_id: The ID of the deal to search for notes.
        :param marker: The text marker to search for in the notes.
        :return: A list of dictionaries with the note's ID and content if the note contains the marker.
        """
        object_type = "deals"
        associations = self.client.crm.associations.v4.basic_api.get_page(
            object_type, deal_id, "notes"
        )

        notes_with_marker = []
        for association in associations.results:
            note_id = association.to_object_id
            note = self.client.crm.objects.notes.basic_api.get_by_id(
                note_id,
                properties=["hs_note_body"],
            )
            html_note = note.properties.get("hs_note_body", "")

            if marker in html_note.strip():
                notes_with_marker.append({"id": note_id, "content": html_note})

        return notes_with_marker

    def update_deal_property(
        self, deal_id: str, property_name: str, property_value: Any
    ) -> None:
        """
        A generic function to update a deal property in HubSpot.

        :param deal_id: The ID of the deal to update.
        :param property_name: The name of the property to update.
        :param property_value: The new value for the property.
        """
        update_properties = {"properties": {property_name: property_value}}

        try:
            self.client.crm.deals.basic_api.update(deal_id, update_properties)
            logger.info(
                "Deal %s updated with %s: %s.", deal_id, property_name, property_value
            )
        except Exception as err:
            logger.error(
                "Error updating %s for deal %s: %s", property_name, deal_id, err
            )
            raise

    def update_note(self, note_id: str, new_content: str) -> Optional[dict]:
        """
        Update a note in HubSpot.

        :param note_id: The ID of the note to update.
        :param new_content: The new content for the note.
        :return: The updated note object
        :raises: Exception if the update fails.
        """
        note_update = SimplePublicObjectInput(properties={"hs_note_body": new_content})
        try:
            updated_note = self.client.crm.objects.notes.basic_api.update(
                note_id, note_update
            )
            logger.info("Note %s updated successfully.", note_id)
            return updated_note
        except Exception as e:
            logger.error("Failed to update note %s: %s", note_id, e)
            raise

    def create_note(self, deal_id: str, content: str) -> SimplePublicObject:
        """
        Create a new note with content and associate it with a deal using a predefined association type for notes to deals.

        :param deal_id: The ID of the deal to associate the note with.
        :param content: The content of the new note, defaulting to an empty string.
        :return: The created note object, or raise exception.
        """

        timestamp_ms = int(datetime.now().timestamp() * 1000)

        note_create = SimplePublicObjectInput(
            properties={
                "hs_note_body": content,
                "hs_timestamp": timestamp_ms,
            }
        )

        try:
            created_note = self.client.crm.objects.notes.basic_api.create(note_create)
            note_id = created_note.id

            self.client.crm.associations.v4.batch_api.create(
                from_object_type="notes",
                to_object_type="deals",
                batch_input_public_association_multi_post={
                    "inputs": [
                        {
                            "from": {"id": note_id},
                            "to": {"id": deal_id},
                            "types": [
                                {
                                    "associationCategory": "HUBSPOT_DEFINED",
                                    "associationTypeId": 214,  # ID for note to deal from HS documentation https://developers.hubspot.com/beta-docs/guides/api/crm/associations/associations-v4#note-to-object
                                }
                            ],
                        }
                    ]
                },
            )
            logger.info(
                "Note %s created with content '%s' and associated with deal %s.",
                note_id,
                content,
                deal_id,
            )
            return created_note

        except ApiException as e:
            logger.error(
                "Failed to create or associate note for deal %s: %s", deal_id, e
            )
            raise

    def get_all_deals(self) -> List:
        deals = []
        limit = 100
        after = None

        while True:
            api_response = self.client.crm.deals.basic_api.get_page(
                limit=limit, after=after
            )
            deals.extend(api_response.results)

            if api_response.paging and api_response.paging.next:
                after = api_response.paging.next.after
            else:
                break

        return deals

    def find_deal(self, deal_name: str) -> SimplePublicObject | None:
        """
        Find a deal by name. Exact search

        :param deal_name:
        :return:
        """
        filter_obj = {
            "filters": [
                {"propertyName": "dealname", "operator": "EQ", "value": deal_name}
            ]
        }

        filter_group = {"filters": filter_obj["filters"]}

        search_request = {
            "filterGroups": [filter_group],
            "properties": ["dealname", "amount", "dealstage"],
            "limit": 1,
        }

        response = self.client.crm.deals.search_api.do_search(
            public_object_search_request=search_request
        )

        if response.results:
            return response.results[0]

        return None

    def find_deals(self, deal_name: str) -> List[SimplePublicObject]:
        """
        Find all deals by name. Exact search

        :param deal_name: The name of the deal to search for.
        :return: A list of matching deals.
        """
        filter_obj = {
            "filters": [
                {"propertyName": "dealname", "operator": "EQ", "value": deal_name}
            ]
        }

        filter_group = {"filters": filter_obj["filters"]}

        search_request = {
            "filterGroups": [filter_group],
            "properties": ["dealname", "amount", "dealstage"],
            "limit": 100,
        }

        response = self.client.crm.deals.search_api.do_search(
            public_object_search_request=search_request
        )

        return response.results or []

    def create_deal_in_hubspot(self, deal_name):
        data = SimplePublicObjectInput(properties={"dealname": deal_name})
        try:
            response = self.client.crm.deals.basic_api.create(data)
            logger.info('Deal created in HubSpot with name: "%s"', deal_name)
            return response
        except Exception as err:
            logger.error("Error creating deal in HubSpot: %s", err)
            raise

    def get_deal_ids_by_name(self, deal_name: str) -> list[str]:
        """
        Get deal ID by deal name using HubSpot's search API. If multiple deals are found with the same name
        those ids will be included in the list.

        :param deal_name: The name of the deal to search for.
        :return: The ids associated with the deal name.
        """
        deals = self.find_deals(deal_name)
        if not deals:
            logger.warning("No deal found with name '%s'", deal_name)
            return []
        deal_ids = [deal.id for deal in deals]
        logger.info(
            "Deals found with name '%s'. Found deal IDs: %s", deal_name, deal_ids
        )
        return deal_ids

    def update_deal_stage(self, deal_id: str, new_stage_id: str) -> SimplePublicObject:
        """
        Update the deal stage in HubSpot.

        :param deal_id: The ID of the deal to update.
        :param new_stage_id: The ID of the new stage to set for the deal.
        :return: The response object from HubSpot API, which contains the updated deal data.
        :raises: Exception if the API call fails.
        """
        try:
            deal_update = SimplePublicObjectInput(
                properties={"dealstage": new_stage_id}
            )
            response = self.client.crm.deals.basic_api.update(deal_id, deal_update)
            logger.info("Deal %s updated to stage %s", deal_id, new_stage_id)
            return response
        except Exception as err:
            logger.error("Error updating deal stage: %s", err)
            raise

    def get_deal_by_id(self, deal_id: str) -> Optional[SimplePublicObject]:
        """Fetch the entire deal object for a specific deal."""
        try:
            deal = self.client.crm.deals.basic_api.get_by_id(deal_id)
            return deal
        except Exception as err:
            logger.error("Failed to fetch deal for deal ID %s: %s", deal_id, err)
            raise

    @staticmethod
    def _clean_file_path(file_path: str):
        """
        Scrubs the file path of any characters that are invalid in Hubspot

        :param file_path:
        :return:
        """
        return re.sub(r"[^\w^\\^/_. -]", "_", file_path)

hubspot_service = HubSpotService()