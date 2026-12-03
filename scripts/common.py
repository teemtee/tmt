"""
Common data structures and GitHub project access shared between sprint scripts.
"""

import dataclasses
import os
import re
from collections.abc import Iterator
from typing import Any, Optional

import click
import requests

# https://docs.github.com/en/rest/about-the-rest-api/breaking-changes
GITHUB_API_URL = "https://api.github.com"
GITHUB_API_VERSION = "2026-03-10"
GITHUB_ORGANIZATION = "teemtee"
GITHUB_PROJECT_NUMBER = 1

# https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api
GITHUB_ITEMS_PER_PAGE = 100
GITHUB_NEXT_PAGE_PATTERN = re.compile(r'<([^>]+)>;\s*rel="next"')

# https://docs.github.com/en/rest/projects/fields
GITHUB_FIELD_SIZE = 252508798
GITHUB_FIELD_SPRINT = 223204946


@dataclasses.dataclass
class Item:
    """
    A sprint item (issue or pull request).
    """

    id: int
    type: str
    repo: str
    status: str
    size: Optional[int]
    url: str
    title: str

    @property
    def safe_size(self) -> int:
        return self.size or 0

    def __str__(self) -> str:
        size_str = f"[{self.size}]" if self.size is not None else "[-]"
        identifier = f"{self.repo}#{self.id}"
        return f"{identifier:<10} {size_str:>4}  {self.title}"


def github_api_get(
    path: str,
    params: Optional[dict[str, str]] = None,
) -> Iterator[list[dict[str, Any]]]:
    """
    Make a GET request to the GitHub REST API, following pagination.

    :param path: API path relative to the project endpoint,
        e.g. ``fields`` or ``items``.
    :param params: optional query parameters.
    :returns: an iterator of parsed JSON pages (each a list of items).
    """

    url = f"{GITHUB_API_URL}/orgs/{GITHUB_ORGANIZATION}/projectsV2/{GITHUB_PROJECT_NUMBER}/{path}"

    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
    }

    if token := os.environ.get("GITHUB_PERSONAL_ACCESS_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"

    page = 0
    while url:
        page += 1
        response = requests.get(url, headers=headers, params=params, timeout=30)
        response.raise_for_status()
        data: list[dict[str, Any]] = response.json()
        click.echo(f"Page {page}: {len(data)} items", err=True)
        yield data

        # Follow pagination via Link header
        link_header = response.headers.get("Link", "")
        match = GITHUB_NEXT_PAGE_PATTERN.search(link_header)
        url = match.group(1) if match else None
        params = None


def fetch_sprint_items(sprint_name: str) -> list[Item]:
    """
    Fetch all items in the given sprint.

    :param sprint_name: name of the sprint to fetch items for.
    :returns: a list of :py:class:`Item` instances sorted by id.
    """

    click.echo(
        f"Fetching items from {GITHUB_ORGANIZATION}/project/{GITHUB_PROJECT_NUMBER}"
        f" for sprint '{sprint_name}'...",
        err=True,
    )

    all_items: list[Item] = []

    params = {
        "per_page": str(GITHUB_ITEMS_PER_PAGE),
        "fields": f"{GITHUB_FIELD_SIZE},{GITHUB_FIELD_SPRINT}",
        "q": f"Sprint:'{sprint_name}'",
    }

    for page_items in github_api_get("items", params=params):
        for item in page_items:
            content = item.get("content")
            if not content:
                continue

            item_type = "pull" if item["content_type"] == "PullRequest" else "issue"
            size_field = next((f for f in item.get("fields", []) if f["name"] == "Size"), None)
            size = size_field.get("value") if size_field else None

            if item_type == "pull":
                status = "merged" if content.get("merged_at") else content["state"]
                repo = content["base"]["repo"]["name"]
            else:
                status = content["state"]
                repo = content["repository"]["name"]

            all_items.append(
                Item(
                    id=content["number"],
                    type=item_type,
                    repo=repo,
                    status=status,
                    size=size,
                    url=content["html_url"],
                    title=content["title"],
                )
            )

    all_items.sort(key=lambda item: item.id)
    click.echo(f"Total: {len(all_items)} items", err=True)
    return all_items
