import json
import logging
from typing import Dict, List, Optional, Any, Tuple

import requests

from app.services.get_secret import get_secret

logging.basicConfig(level=logging.INFO)


class LinearAPIService:
    AFFECTED_ENVIRONMENT_LABEL = "Affected Environment"
    CLIENT_LABEL = "Customer"
    REGRESSION_LABEL = "Regression"
    FOUND_BY_CLIENT_LABEL = "Found by Client"

    ACCESS_AND_PROVISIONING_TEAM_ID = "7175d432-aada-49a6-9418-7fb9646dff52"
    VISO_TEAM_ID = "1f5205ad-29f1-42ea-a565-2157c2339de9"

    PRIORITY_TO_STRING = {
        0: "No priority",
        1: "Urgent",
        2: "High",
        3: "Medium",
        4: "Low",
    }

    @property
    def api_key(self):
        return get_secret("LINEAR_API_KEY")

    def run_query(self, method, data: Dict) -> Dict:
        """
        Run the graphql query

        :param method: http verb, i.e GET, PUT, etc
        :param data: dict of data fed to json kwarg of `request`
        :return:
        """
        try:
            url = "https://api.linear.app/graphql"
            headers = {"Authorization": self.api_key}

            resp = requests.request(method=method, url=url, headers=headers, json=data)

            if not resp.ok:
                raise Exception(resp.text)

            errors = resp.json().get("errors")
            if errors:
                raise Exception(errors)

        except Exception as e:
            print(f"Unable to run {method} {data} {e}")
            raise

        data = resp.json()
        logging.debug(json.dumps(data))
        return data

    def get_all_issues(self, issue_filter: Dict) -> List[Dict]:
        """
        Get all issues according to the `IssueFilter` type `filter`

        :param issue_filter: linear api `IssueFilter` object
        :return:
        """
        query = """
            query (
                $filter: IssueFilter, 
                $after: String, 
            ){
                issues(
                    first: 50, 
                    filter: $filter
                    after: $after
                ) {
                    pageInfo {
                        hasNextPage
                        endCursor
                    }
                    nodes {
                        created_at: createdAt
                        creator {
                            name
                        }
                        due_date: dueDate
                        id
                        title
                        identifier
                        url
                        description
                        priority
                        state {
                            name
                        }
                        assignee {
                            name
                            email
                        }
                        team {
                            name
                        }
                        updated_at: updatedAt
                        labels {
                            nodes {
                              name
                              parent {
                                name
                              }
                            }
                        }
                        project {
                            name
                            lead {
                                email
                                name
                            }
                        }
                    }
                }
            }
            """

        issue_filter = self.append_exclude_viso_team_filter(issue_filter)
        all_issues = []
        data = {
            "query": query,
            "variables": {
                "filter": issue_filter,
                "after": None,
            },
        }
        has_next_page = True

        while has_next_page:
            results = self.run_query("POST", data).get("data", {}).get("issues", {})
            all_issues.extend(results.get("nodes", []))
            page_info = results.get("pageInfo", {})

            # Progress through remaining pages
            has_next_page = page_info.get("hasNextPage")
            data["variables"]["after"] = page_info.get("endCursor")  # type: ignore

        return all_issues

    def append_exclude_viso_team_filter(self, issue_filter: Dict) -> Dict:
        """
        Add a filter to exclude VISO team issues

        :param issue_filter:
        :return:
        """
        # Always exclude viso team issues
        issue_filter = issue_filter or {}
        if "team" in issue_filter:
            team_filter = issue_filter.get("team") or {}
            if "id" in team_filter:
                id_filter = team_filter.get("id") or {}
                if "neq" in id_filter:
                    neq_filter = id_filter.get("neq") or {}
                    if neq_filter:
                        issue_filter["team"]["and"] = [
                            {"id": {"neq": neq_filter}},
                            {"id": {"neq": self.VISO_TEAM_ID}},
                        ]
                        team_filter.pop("id")
                    else:
                        team_filter.update({"id": {"neq": self.VISO_TEAM_ID}})
                        issue_filter["team"] = team_filter
                else:
                    id_filter.update({"neq": self.VISO_TEAM_ID})
                    issue_filter["team"]["id"] = id_filter
            else:
                team_filter.update({"id": {"neq": self.VISO_TEAM_ID}})
                issue_filter["team"] = team_filter
        else:
            issue_filter.update({"team": {"id": {"neq": self.VISO_TEAM_ID}}})

        return issue_filter

    def get_issue(self, issue_id: str) -> Dict:
        query = """
            query ($issueId: String!) {
                issue(id: $issueId) {
                    id
                    title
                    description
                    state {
                        name
                    }
                    labels {
                        nodes {
                            name
                        }
                    }
                    dueDate
                    updatedAt
                    url
                    assignee {
                        name
                    }
                    project {
                        name
                    }
                    team {
                        name
                    }
                }
            }
            """

        data = {"query": query, "variables": {"issueId": issue_id}}
        resp = self.run_query("POST", data)
        return resp["data"]["issue"]

    def get_user(self, user_name_or_email: str) -> Dict:
        """
        Get a user by username or email.

        The user must have a @optoinvest.com email

        Raises an error if the user is not found

        :param user_name_or_email:
        :return:
        """
        query = f"""
        query Users {{
            users(
                first: 1
                filter: {{
                    or: [
                        {{ name: {{eqIgnoreCase: "{user_name_or_email}" }} }},
                        {{ email: {{ eqIgnoreCase: "{user_name_or_email}" }} }}
                    ],
                    email: {{ containsIgnoreCase: "@optoinvest.com" }}
                }}
            ) {{
                nodes {{
                    id
                    name
                    email
                }}
            }}
        }}
        """

        data = {"query": query}
        results = (
            self.run_query("POST", data)
            .get("data", {})
            .get("users", {})
            .get("nodes", {})
        )
        if len(results) == 1:
            return results[0]
        raise ValueError(f"User {user_name_or_email} not found")

    def get_template(
        self, name: str, template_type: str, team_name: Optional[str] = None
    ) -> Dict | None:
        """

        :param name:
        :param template_type: issue, bug or project
        :param team_name:
        :return:
        """
        query = """
        query Templates {
          templates {
            id
            name
            type
            templateData
            team {
              name
              id
            }
          }
        }
        """
        if template_type not in ("issue", "bug", "project"):
            raise ValueError(
                f"template_type {template_type} not supported. Must be 'issue', 'bug', or 'project'"
            )

        data: dict = {
            "query": query,
            "variables": {"after": None},
        }
        has_next_page = True

        while has_next_page:
            results = self.run_query("POST", data).get("data", {})
            page_info = results.get("pageInfo", {})

            for row in results.get("templates", []):
                if (
                    row.get("name") == name
                    and row.get("type") == template_type
                    and (row.get("team", {}) or {}).get("name") == team_name
                ):
                    return row
            # Progress through remaining pages
            has_next_page = page_info.get("hasNextPage")
            data["variables"]["after"] = page_info.get("endCursor")

        return None

    def get_users(self):
        query = """
        query ($after: String) {
            users(first: 50, after: $after) {
                nodes {
                    id
                    name
                    email
                }
                pageInfo {
                    hasNextPage
                    endCursor
                }
            }
        }
        """

        all_users = []
        data = {"query": query, "variables": {"after": None}}
        has_next_page = True

        while has_next_page:
            results = self.run_query("POST", data).get("data", {}).get("users", {})
            all_users.extend(results.get("nodes", []))
            page_info = results.get("pageInfo", {})

            # Progress through remaining pages
            has_next_page = page_info.get("hasNextPage")
            data["variables"]["after"] = page_info.get("endCursor")

        return all_users

    def get_status(self, team_id: str, status_name: str) -> Dict | None:
        query = """
        query ($filter: WorkflowStateFilter){
            workflowStates(filter: $filter) {
                nodes {
                    id
                    name
                }
            }
        }
        """

        query_data = {
            "query": query,
            "variables": {
                "filter": {
                    "team": {"id": {"eq": team_id}},
                    "or": [
                        {"name": {"eqIgnoreCase": status_name}},
                        # used as a fallback
                        {"name": {"eqIgnoreCase": "backlog"}},
                    ],
                }
            },
        }
        data = self.run_query("POST", query_data)
        statuses = data["data"]["workflowStates"]["nodes"]
        for status in statuses:
            if status["name"].lower() == status_name.lower():
                return status

        # If no match, return the ID for "Backlog" or set a default status ID
        for status in statuses:
            if status["name"].lower() == "backlog":
                return status["id"]

        return None

    def create_subtask(
        self, parent_id: str, team_id: str, title: str, description: Optional[str]
    ):
        mutation_subtask = """
        mutation CreateSubtask($parentId: String!, $teamId: String!, $title: String!, $description: String) {
            issueCreate(input: {parentId: $parentId, teamId: $teamId, title: $title, description: $description}) {
                issue {
                    id
                    title
                    description
                }
            }
        }
        """
        variables_subtask = {
            "parentId": parent_id,
            "teamId": team_id,
            "title": title,
            "description": description,
        }

        query_data = {
            "query": mutation_subtask,
            "variables": variables_subtask,
        }
        data = self.run_query("POST", query_data)
        return data

    def add_comment_to_issue(self, issue_id: str, comment: str):
        mutation = """
        mutation AddComment($id: String!, $body: String!) {
            commentCreate(input: {issueId: $id, body: $body}) {
                success
                comment {
                    body
                }
            }
        }
        """

        query_data = {
            "query": mutation,
            "variables": {
                "id": issue_id,
                "body": comment,
            },
        }
        data = self.run_query("POST", query_data)
        return data

    def add_reply_comment(self, issue_id: str, parent_comment_id: str, comment: str):
        mutation = """
        mutation ($issueId: String!, $parentCommentId: String!, $body: String!) {
            commentCreate(input: {issueId: $issueId, parentId: $parentCommentId, body: $body}) {
                success
                comment {
                    id
                    body
                    createdAt
                }
            }
        }
        """
        query_data = {
            "query": mutation,
            "variables": {
                "issueId": issue_id,
                "parentCommentId": parent_comment_id,
                "body": comment,
            },
        }
        data = self.run_query("POST", query_data)
        return data

    def get_or_create_label(self, name: str):
        label = self.get_label_by_name(name)
        if not label:
            label = self.create_label(name)
        return label

    def create_label(self, name: str, parent_id: Optional[str] = None):
        query = """
        mutation IssueLabelCreate($input: IssueLabelCreateInput!) {
          issueLabelCreate(input: $input) {
            issueLabel {
              id
              name
            }
          }
        }
        """
        query_data = {
            "query": query,
            "variables": {"input": {"name": name, "parentId": parent_id}},
        }
        data = self.run_query("POST", query_data)
        return data["data"]["issueLabelCreate"]["issueLabel"]

    def create_linear_ticket(
        self,
        team_id: str,
        issue_title: Optional[str] = None,
        issue_description: Optional[str] = None,
        project_id: Optional[str] = None,
        subtasks: Optional[List[Dict[Any, Any]]] = None,
        # List of dicts, each containing title and description of a subtask
        due_date: Optional[str] = None,
        assignee_name: Optional[str] = None,
        status_name: str = "Backlog",
        status_id: Optional[str] = None,
        labels: Optional[List[str]] = None,
        create_as_user: Optional[str] = None,
        issue_template_id: Optional[str] = None,
        project_milestone_id: Optional[str] = None,
    ) -> Tuple[str, str]:
        """
        Create a linear ticket

        i.e

        create_linear_ticket(
            team_id="474f33fc-f12b-4d21-81ea-300366db2c32",
            issue_title='Main Issue Title',
            issue_description='Main Issue Description',
            subtasks=[{'title': 'Subtask 1', 'description':
              'Details of Subtask 1'},
              {'title': 'Subtask 2',
              'description': 'Details of Subtask 2'}]
        )

        :param team_id:
        :param issue_title:
        :param issue_description:
        :param project_id:
        :param subtasks:
        :param due_date:  str of a datetime
        :param assignee_name:
        :param status_name:
        :param status_id:
        :param labels: list of labels to add to the ticket.
            The ids will be looked up automatically and applied. If the label
            does not exist, it will be created
        :param create_as_user: the user that created the ticket
        :param issue_template_id: if this is provided, it will use the issue template
            but other provided args take priority
        :param project_milestone_id:
        :return: a tuple of issue_url and its id
        """
        if not issue_template_id and not all([issue_title, issue_description]):
            raise ValueError(
                "Please provide team_id, issue_title, issue_description or just a issue_template_id"
            )

        # Fetch the status ID based on the provided status name
        if not status_id:
            state = self.get_status(team_id, status_name)
            if not state:
                raise ValueError(f"{status_name} does not exist")
            status_id = state["id"]

        mutation = """
        mutation CreateIssue(
            $input: IssueCreateInput!, 
        ) {
            issueCreate(
                input: $input) {
                    issue {
                        id
                        title
                        description
                        url
                    }
                }
            }
        """

        query_input = {
            "teamId": team_id,
            "stateId": status_id,
        }

        if issue_title:
            query_input["title"] = issue_title
        if issue_description:
            query_input["description"] = issue_description
        if due_date:
            query_input["dueDate"] = due_date
        if project_id:
            query_input["projectId"] = project_id
        if assignee_name:
            assignee_id = self.get_user(assignee_name)["id"]
            if assignee_id:
                query_input["assigneeId"] = assignee_id
        if labels:
            query_input["labelIds"] = []  # type: ignore
            for label in labels:
                label_id = self.get_or_create_label(label).get("id")
                if label_id:
                    query_input["labelIds"].append(label_id)  # type: ignore
            if not query_input["labelIds"]:
                query_input.pop("labelIds")
        if project_milestone_id:
            query_input["projectMilestoneId"] = project_milestone_id
        if issue_template_id:
            query_input["templateId"] = issue_template_id

        if create_as_user:
            query_input["createAsUser"] = create_as_user

        query_data = {"query": mutation, "variables": {"input": query_input}}
        data = self.run_query("POST", query_data)
        parent_issue_id = data["data"]["issueCreate"]["issue"]["id"]
        issue_url = data["data"]["issueCreate"]["issue"]["url"]
        logging.info("created ticket: %s", issue_url)
        if subtasks:
            for subtask in subtasks:
                subtask_response = self.create_subtask(
                    parent_issue_id, team_id, subtask["title"], subtask["description"]
                )
                logging.debug(json.dumps(subtask_response))

        return issue_url, parent_issue_id

    def get_label_by_name(self, label: str) -> Dict:
        query = """
        query IssueLabels($filter: IssueLabelFilter) {
          issueLabels(filter: $filter, first: 1) {
            nodes {
              id
              name
            }
          }
        }
        """

        query_data = {
            "query": query,
            "variables": {
                "filter": {
                    "name": {"eqIgnoreCase": label},
                }
            },
        }
        data = self.run_query("POST", query_data)
        label_data = data["data"]["issueLabels"]["nodes"]
        if label_data:
            return label_data[0]
        return {}

    def get_teams(self):
        query = """
        query Teams {
          teams {
            nodes {
              id
              name
            }
          }
        }
        """

        query_data = {
            "query": query,
        }
        data = self.run_query("POST", query_data)
        return data

    def get_team(self, team_name: str) -> Dict:
        query = """
        query Teams ($filter: TeamFilter) {
          teams(filter: $filter, first: 1) {
            nodes {
              id
              name
            }
          }
        }
        """

        query_data = {
            "query": query,
            "variables": {
                "filter": {
                    "name": {"eqIgnoreCase": team_name},
                }
            },
        }
        data = self.run_query("POST", query_data)
        team_data = data["data"]["teams"]["nodes"]
        if team_data:
            return team_data[0]
        return {}

    def get_projects(self, project_filter: Optional[Dict] = None):
        query = """
        query Projects($filter: ProjectFilter) {
            projects(filter: $filter) {
                nodes {
                    id
                    name
                }
            }
        }
        """

        data = {
            "query": query,
            "variables": {
                "filter": project_filter,
                "after": None,
            },
        }
        all_data = []
        has_next_page = True
        while has_next_page:
            results = self.run_query("POST", data).get("data", {}).get("projects", {})
            all_data.extend(results.get("nodes", []))
            page_info = results.get("pageInfo", {})

            # Progress through remaining pages
            has_next_page = page_info.get("hasNextPage")
            data["variables"]["after"] = page_info.get("endCursor")  # type: ignore

        return all_data

    def get_milestone_by_id(self, milestone_id: str):
        query = """
        query GetMilestone
        ($projectMilestoneId: String!) {
          projectMilestone(id: $projectMilestoneId) {
            id
            name
            description
            createdAt
            targetDate
            issues {
              nodes {
                parent {
                  id
                }
                labels {
                    nodes {
                      name
                      parent {
                        name
                      }
                    }
                }
                id
                title
                description
                dueDate
                state {
                  name
                }
              }
            }
          }
        }
        """
        query_data = {
            "query": query,
            "variables": {"projectMilestoneId": milestone_id},
        }

        data = self.run_query("POST", query_data)
        return data["data"]["projectMilestone"]

    def get_milestones_from_project(self, project_filter: Optional[Dict] = None):
        query = """
        query Projects($filter: ProjectFilter) {
            projects(filter: $filter) {
                nodes {
                    id
                    name
                    projectMilestones {
                        nodes {
                          id
                          name
                    }
                  }
                }
            }
        }
        """

        data = {
            "query": query,
            "variables": {
                "filter": project_filter,
                "after": None,
            },
        }
        all_data = []
        has_next_page = True
        while has_next_page:
            results = self.run_query("POST", data).get("data", {}).get("projects", {})
            all_data.extend(results.get("nodes", []))
            page_info = results.get("pageInfo", {})

            # Progress through remaining pages
            has_next_page = page_info.get("hasNextPage")
            data["variables"]["after"] = page_info.get("endCursor")  # type: ignore

        return [
            {
                "id": data.get("id"),
                "name": data.get("name"),
                "milestones": data.get("projectMilestones", {}).get("nodes", {}),
            }
            for data in all_data
        ]

    def create_project(
        self,
        name: str,
        team_id: str,
        project_template_id: str,
    ):
        query = """
        mutation ProjectCreate($input: ProjectCreateInput!) {
          projectCreate(input: $input) {
            project {
              id
              name
              url
            }
          }
        }
        """
        query_data = {
            "query": query,
            "variables": {
                "input": {
                    "name": name,
                    "teamIds": [team_id],
                    "lastAppliedTemplateId": project_template_id,
                }
            },
        }

        data = self.run_query("POST", query_data)
        return data["data"]["projectCreate"]["project"]

    def create_milestone(
        self,
        name: str,
        project_id: str,
    ):
        query = """
        mutation ProjectMilestoneCreate($input: ProjectMilestoneCreateInput!) {
          projectMilestoneCreate(input: $input) {
            projectMilestone {
              id
              name
              project {
                name
                id
              }
            }
          }
        }
        """
        query_data = {
            "query": query,
            "variables": {"input": {"name": name, "projectId": project_id}},
        }

        data = self.run_query("POST", query_data)
        return data["data"]["projectMilestoneCreate"]["projectMilestone"]

    @classmethod
    def convert_priority_to_string(cls, priority: int):
        return cls.PRIORITY_TO_STRING[priority]

    def get_project_by_id(self, project_id: str):
        query = """
        query GetProject($projectId: String!) {
          project(id: $projectId) {
            id,
            name,
            description,
            createdAt,
            status {
              id,
              name
            }
          }
        }
        """
        query_data = {
            "query": query,
            "variables": {"projectId": project_id},
        }

        data = self.run_query("POST", query_data)
        return data["data"]["project"]

    def get_project_status_with_specific_issue(
        self, project_id: str, milestone_id: str, issue_title: str
    ):
        query = """
        query GetProjectWithMilestone($projectId: String!) {
        project(id: $projectId) {
            id
            name
            status {
            name
            }
            projectMilestones {
            nodes {
                id
                name
                issues {
                nodes {
                    title
                    state {
                    name
                    }
                }
                }
            }
            }
        }
        }
        """
        query_data = {
            "query": query,
            "variables": {"projectId": project_id},
        }

        data = self.run_query("POST", query_data)

        # Extract project and filter milestone data
        project_data = data["data"]["project"]
        milestone = next(
            (
                m
                for m in project_data["projectMilestones"]["nodes"]
                if m["id"] == milestone_id
            ),
            None,
        )

        if not milestone:
            raise ValueError(
                "Milestone with the given ID not found in the project milestones"
            )

        # Filter to get specific issue in the milestone
        issue = next(
            (
                issue
                for issue in milestone["issues"]["nodes"]
                if issue["title"] == issue_title
            ),
            None,
        )

        if not issue:
            raise ValueError("Specified issue title not found in the milestone issues")

        # Prepare and return relevant data
        return {
            "project_id": project_data["id"],
            "project_name": project_data["name"],
            "project_status": project_data["status"]["name"],
            "milestone_id": milestone["id"],
            "milestone_name": milestone["name"],
            "issue_title": issue["title"],
            "issue_status": issue["state"]["name"],
        }

class AllLinearAPIServices(LinearAPIService):
    pass