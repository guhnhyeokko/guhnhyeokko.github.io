#!/usr/bin/env python

import os
import sys
import tempfile
import yaml
from datetime import datetime
from scholarly import scholarly


def load_scholar_user_id() -> str:
    """Load the Google Scholar user ID from the configuration file, or use PI's ID as default."""
    config_file = "_data/socials.yml"
    default_scholar_id = "Z8N1TMIAAAAJ"  # PI's default Scholar ID

    if not os.path.exists(config_file):
        print(
            f"Configuration file {config_file} not found. Using default PI Scholar ID: {default_scholar_id}"
        )
        return default_scholar_id
    try:
        with open(config_file, "r") as f:
            config = yaml.safe_load(f)
        scholar_user_id = config.get("scholar_userid")
        if not scholar_user_id:
            print(
                f"No 'scholar_userid' found in the configuration file. Using default PI Scholar ID: {default_scholar_id}"
            )
            return default_scholar_id
        return scholar_user_id
    except yaml.YAMLError as e:
        print(
            f"Error parsing YAML file {config_file}: {e}. Using default PI Scholar ID: {default_scholar_id}"
        )
        return default_scholar_id


SCHOLAR_USER_ID: str = load_scholar_user_id()
OUTPUT_FILE: str = "_data/citations.yml"


def get_scholar_citations() -> None:
    """Fetch and update Google Scholar citation data."""
    print(f"Fetching citations for Google Scholar ID: {SCHOLAR_USER_ID}")
    today = datetime.now().strftime("%Y-%m-%d")

    # Read and validate existing data before fetching. Never overwrite an unreadable file.
    existing_data = {}
    if os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            existing_data = yaml.safe_load(f)
        if (
            not isinstance(existing_data, dict)
            or not isinstance(existing_data.get("metadata"), dict)
            or not isinstance(existing_data.get("papers"), dict)
        ):
            raise ValueError(f"Invalid existing citation data in {OUTPUT_FILE}")
        if existing_data["metadata"].get("last_updated") == today:
            print("Citations data is already up-to-date. Skipping fetch.")
            return

    existing_papers = existing_data.get("papers", {})
    citation_data = {
        "metadata": {**existing_data.get("metadata", {}), "last_updated": today},
        "papers": {},
    }

    scholarly.set_timeout(15)
    scholarly.set_retries(3)
    author = scholarly.search_author_id(SCHOLAR_USER_ID)
    author_data = scholarly.fill(author)
    if not author_data or not author_data.get("publications"):
        raise ValueError("Google Scholar returned no publications; keeping existing data.")

    for pub in author_data["publications"]:
        pub_id = pub.get("pub_id") or pub.get("author_pub_id")
        title = pub.get("bib", {}).get("title")
        citations = pub.get("num_citations")
        if (
            not isinstance(pub_id, str)
            or not pub_id.strip()
            or pub_id in citation_data["papers"]
            or not isinstance(title, str)
            or not title.strip()
            or type(citations) is not int
            or citations < 0
        ):
            raise ValueError(f"Malformed or duplicate publication: {pub_id!r}; keeping existing data.")

        old_paper = existing_papers.get(pub_id, {})
        year = pub.get("bib", {}).get("pub_year") or old_paper.get("year", "Unknown Year")
        citation_data["papers"][pub_id] = {
            **old_paper,
            "title": title,
            "year": year,
            "citations": citations,
        }

    # A partial response (or changed IDs) must not silently delete tracked publications.
    missing_ids = existing_papers.keys() - citation_data["papers"].keys()
    if missing_ids:
        raise ValueError(
            f"Google Scholar response is missing {len(missing_ids)} tracked publication(s); "
            "review the profile before removing any existing records."
        )

    if existing_papers == citation_data["papers"]:
        print("No changes in citation data. Skipping file update.")
        return

    # Write atomically in the same directory so interruptions cannot truncate the old file.
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=os.path.dirname(OUTPUT_FILE),
            prefix=".citations-", suffix=".tmp", delete=False
        ) as f:
            temp_name = f.name
            yaml.safe_dump(citation_data, f, width=1000, sort_keys=True)
        os.replace(temp_name, OUTPUT_FILE)
        print(f"Citation data saved to {OUTPUT_FILE}")
    finally:
        if temp_name is not None and os.path.exists(temp_name):
            os.unlink(temp_name)


if __name__ == "__main__":
    try:
        get_scholar_citations()
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)
