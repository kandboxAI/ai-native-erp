"""行业插件提供申领人分类；库存只处理分类键和指定审批人。"""
from dataclasses import dataclass
from typing import Awaitable, Callable
from uuid import UUID


@dataclass(frozen=True)
class ApplicantReviewType:
    key: str
    label: str
    reviewer_role_no: str | None = None


@dataclass(frozen=True)
class ApplicantReviewProvider:
    plugin_key: str
    types: tuple[ApplicantReviewType, ...]
    classify: Callable[..., Awaitable[str | None]]
    reviewer_org_ids: Callable[..., Awaitable[set[UUID]]] | None = None


_providers: dict[str, ApplicantReviewProvider] = {}


def register_applicant_review_provider(provider: ApplicantReviewProvider) -> None:
    _providers[provider.plugin_key] = provider


def active_providers(user):
    return [provider for key, provider in _providers.items() if key in user.enabled_plugin_keys]


def review_types(user):
    return {kind.key: kind for provider in active_providers(user) for kind in provider.types}
