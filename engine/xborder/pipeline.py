"""Single evidence-driven research entry point.

Legacy valuation utilities remain importable for comparison tests, but are not a
fallback research path. All reports require an explicit source-bound context.
"""
from .research_context import ResearchGap
from .simulation import run_context


def build_bundle(target_key, settings=None, *, research_context=None, **legacy_options):
    if research_context is None:
        raise ResearchGap("research_context_required", "business evidence is required; generic fallback is disabled")
    if legacy_options:
        raise ResearchGap("invalid_context", "provide overrides as explicit source-bound paths in ResearchContext")
    symbol = target_key.key if hasattr(target_key, "key") else target_key
    return run_context(research_context, symbol)
