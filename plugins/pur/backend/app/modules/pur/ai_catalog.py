"""采购价格、图纸和验收均不开放给模型。"""
from app.framework.ai_catalog import AiProvider

PROVIDER = AiProvider(domain="pur", resources=(), http_modules=("pur",))
