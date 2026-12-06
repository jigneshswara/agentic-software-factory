"""Quality tiers. One pipeline serves all tiers; the tier decides how deep each stage goes."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Tier(str, Enum):
    PROTOTYPE = "prototype"
    DEMO = "demo"
    PRODUCTION = "production"


@dataclass(frozen=True)
class TierPolicy:
    tier: Tier
    require_spec_approval: bool
    require_architecture_approval: bool
    require_deploy_approval: bool
    max_fix_rounds: int
    test_guidance: str
    review_guidance: str
    doc_guidance: str
    ttl_days: int | None


POLICIES: dict[Tier, TierPolicy] = {
    Tier.PROTOTYPE: TierPolicy(
        tier=Tier.PROTOTYPE,
        require_spec_approval=False,
        require_architecture_approval=False,
        require_deploy_approval=False,
        max_fix_rounds=2,
        test_guidance="Add one smoke test per API route. Speed matters more than coverage.",
        review_guidance="Flag only defects that would stop the app from building, deploying or working.",
        doc_guidance="Keep documents short: a one-page spec and a sketch architecture.",
        ttl_days=7,
    ),
    Tier.DEMO: TierPolicy(
        tier=Tier.DEMO,
        require_spec_approval=True,
        require_architecture_approval=True,
        require_deploy_approval=False,
        max_fix_rounds=3,
        test_guidance="Unit tests for every handler and an end-to-end happy path for each user story.",
        review_guidance="Flag defects, missing validation, obvious security issues and poor UX in the main flows.",
        doc_guidance="Write a full spec, architecture and design document.",
        ttl_days=None,
    ),
    Tier.PRODUCTION: TierPolicy(
        tier=Tier.PRODUCTION,
        require_spec_approval=True,
        require_architecture_approval=True,
        require_deploy_approval=True,
        max_fix_rounds=4,
        test_guidance=(
            "Unit and integration tests with at least 80% line coverage, plus end-to-end tests "
            "for every user story and input validation tests."
        ),
        review_guidance=(
            "Review like a senior engineer before a production launch: correctness, security "
            "(OWASP top 10, least-privilege IAM), error handling, observability and cost."
        ),
        doc_guidance="Write full documents plus ADRs, a threat model and an operations runbook.",
        ttl_days=None,
    ),
}


def policy(tier: str | Tier) -> TierPolicy:
    return POLICIES[Tier(tier)]
