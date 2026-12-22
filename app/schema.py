"""The shape of a guide. The library and the live agent both use it."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

Topic = Literal["need_own_app", "prerequisite", "step", "review_trigger", "review_submission", "review_wait",
                "rejection", "limit", "cost", "blocker", "contact", "automation"]


class M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Claim(M):
    topic: Topic
    claim: str
    label: Literal["official", "community", "unknown"]
    url: Optional[str]
    quote: Optional[str]
    about: Literal["oauth_app", "other"] = "oauth_app"  # "other": true, but not about setting up or approving an OAuth app


class Finish(M):
    """One finish line: testing with your own account, or launching to real users."""
    difficulty: Literal["Easy", "Medium", "Hard"]
    rule: str
    hands_on_min_minutes: int
    hands_on_max_minutes: int
    hands_on_basis: str
    wait_min_days: Optional[float]
    wait_max_days: Optional[float]
    wait_text: str
    wait_note: Optional[str] = None
    wait_source: Literal["official", "community", "estimate", "not_stated", "no_review"]
    evidence: list[str]


class Gate(M):
    """The one question the page exists to answer: what must be passed before customers can connect?"""
    review_before_customers: Literal["yes", "no", "not_found"]
    what: str
    unlisted_limits: str
    listing_review: str
    evidence: list[str]


class Prereq(M):
    item: str
    why: str
    needed_for: Literal["test", "launch"]
    evidence: list[str]


class Step(M):
    title: str
    detail: str
    stage: Literal["test", "launch"]
    who: Literal["agent", "prepare", "you"]
    link: Optional[str]
    evidence: list[str]


class Item(M):
    text: str
    evidence: list[str]


class Blocker(M):
    see: str
    do: str
    contact: Optional[str]
    evidence: list[str]


class Message(M):
    send_to: str
    subject: str
    body: str


class Guide(M):
    headline: str
    biggest_blocker: str
    biggest_blocker_evidence: list[str]
    own_app_advice: str
    test: Finish
    launch: Finish
    customer_gate: Gate
    prerequisites: list[Prereq]
    steps: list[Step]
    approval_trigger: Item
    approval_submit: list[Item]
    approval_rejections: list[Item]
    blockers: list[Blocker]
    message: Message
    next_action: str
    unknowns: list[str]
