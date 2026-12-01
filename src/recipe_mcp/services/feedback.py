"""Record ratings and summarise individual plus household feedback."""

from __future__ import annotations

import re

from recipe_mcp.db.repositories import FeedbackRepository, MemberRepository, RecipeRepository
from recipe_mcp.domain import feedback as feedback_rules
from recipe_mcp.domain import limits
from recipe_mcp.domain.models import Feedback, FeedbackSummary, Sentiment, utcnow_iso

# Bare "like" is usually a comparison ("something like shakshuka", "looks like it") or
# a wish ("I'd like it less spicy", "like this but vegan"), not a verdict. It counts
# only after a plain subject ("I like it", "we really like this") or as the whole
# reply ("like", "like it", "really like this one").
_LIKE_AS_VERDICT = (
    r"\b(?:i|we|you|they)\s+(?:all\s+|both\s+|really\s+|do\s+)*like\b"
    r"|^\s*(?:really\s+)?like(?:\s+(?:it|this|that|them)(?:\s+one)?)?\s*[.!]*\s*$"
)

_SENTIMENT_PATTERNS: list[tuple[Sentiment, re.Pattern[str]]] = [
    (
        Sentiment.DISLIKE,
        re.compile(
            r"👎|\bdon'?t recommend|\b(?:didn'?t|don'?t|do not|did not) like|\bhated"
            r"|\bnot again|\bno thanks|\bdislike",
            re.I,
        ),
    ),
    (
        Sentiment.LOVE,
        re.compile(r"❤️|❤|😍|🤩|\bloved?\b|\bfavou?rite|\bamazing|\bdefinitely again", re.I),
    ),
    (
        Sentiment.LIKE,
        re.compile(
            r"👍|🙂|\bliked\b|" + _LIKE_AS_VERDICT + r"|\bgood\b|\bnice\b|\benjoyed|\bwas fine",
            re.I,
        ),
    ),
]


def parse_sentiment(text: str) -> Sentiment | None:
    """Map an emoji or short natural-language reply to a sentiment."""
    for sentiment, pattern in _SENTIMENT_PATTERNS:
        if pattern.search(text):
            return sentiment
    return None


class FeedbackService:
    def __init__(
        self,
        recipes: RecipeRepository,
        feedback: FeedbackRepository,
        members: MemberRepository,
        household_id: int,
    ) -> None:
        self.recipes = recipes
        self.feedback = feedback
        self.members = members
        self.household_id = household_id

    def rate(
        self,
        recipe_id: int,
        member_id: int,
        sentiment: Sentiment,
        notes: str | None = None,
        cooked: bool = True,
        reported_by_member_id: int | None = None,
    ) -> FeedbackSummary:
        """Store feedback for ``member_id``. When one member reports another's opinion,
        ``reported_by_member_id`` records who said it so the distinction is auditable."""
        limits.check_text("notes", notes, limits.MAX_NOTE_CHARS)
        if self.recipes.get(recipe_id) is None:
            raise LookupError(f"recipe {recipe_id} not found")
        if self.members.get(member_id) is None:
            raise LookupError(f"member {member_id} not found")
        if reported_by_member_id == member_id:
            reported_by_member_id = None
        self.feedback.add(
            Feedback(
                recipe_id=recipe_id,
                member_id=member_id,
                reported_by_member_id=reported_by_member_id,
                sentiment=sentiment,
                notes=notes,
                cooked_at=utcnow_iso() if cooked else None,
            )
        )
        return self.summary(recipe_id)

    def summary(self, recipe_id: int) -> FeedbackSummary:
        members = self.members.list_for_household(self.household_id)
        return feedback_rules.summarize(recipe_id, self.feedback.for_recipe(recipe_id), members)
