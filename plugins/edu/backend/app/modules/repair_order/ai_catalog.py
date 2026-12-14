"""Unbundled L2 tickets keep their existing HTTP policy in an independent group."""
from app.framework.ai_catalog import AiProvider

PROVIDER = AiProvider(domain="repair_order", resources=(), metadata_key="shared_repair_order", inherit_http_policy=True)
