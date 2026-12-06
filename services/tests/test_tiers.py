from factory.tiers import Tier, policy


def test_rigor_increases_with_tier():
    p, d, prod = (policy(t) for t in Tier)
    assert not p.require_spec_approval and d.require_spec_approval and prod.require_deploy_approval
    assert p.max_fix_rounds < d.max_fix_rounds < prod.max_fix_rounds
    assert p.ttl_days == 7 and prod.ttl_days is None


def test_policy_accepts_strings():
    assert policy("demo").tier is Tier.DEMO
