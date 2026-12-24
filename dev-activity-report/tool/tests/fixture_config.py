"""The settings the tests use: the generic file plus made-up names, so no test depends on the private settings."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import settings  # noqa: E402

CFG = settings.merge(settings.load(local=None), {
    "timezone": "America/Chicago",
    "project_rules": [{"contains": "Orchard", "name": "Orchard"}, {"contains": "HARBOR", "name": "HARBOR"}, {"contains": "LANTERN", "name": "LANTERN"},
                      {"contains": "ACME-data", "name": "ACME-data"}],
    "code_repos": {"owner": "octo-dev", "extra": ["Acme-Org-LLC/data-hub", "Acme-Org-LLC/tool-kit"], "shared_repos": ["Acme-Org-LLC/data-hub", "Acme-Org-LLC/tool-kit"],
                   "owner_author_regex": "octo-dev|Olivia Dev", "groups": {"data": ["data-hub"]}}})
