"""AI ROI module (v2): token spend ledger, proposed journals, benefits and project cost.

``portable/`` is the customer-portable SQL; ``demo/`` generates the synthetic
sources for the demo industries.
"""


def seed_ai_roi(*args, **kwargs):
    """Seed the module for one industry (see ``seed.seed_ai_roi``).

    Imported lazily, so ``seed_industries`` can check for pandas / pyarrow before
    anything that needs them is loaded.
    """
    from .seed import seed_ai_roi as _seed
    return _seed(*args, **kwargs)
