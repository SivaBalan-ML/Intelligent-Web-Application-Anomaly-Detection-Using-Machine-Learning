"""
Population page-transition model.

Serves one feature, `transition_rarity`, which asks: is the ROUTE this user
took through the site a normal one? Every other feature counts things; this
one looks at order.

A normal user reaches an export page by going /dashboard -> /documents ->
/reports. Landing directly on /admin/exports and working backwards is a rare
path even though every individual page in it is legitimate.

Honest scope
------------
This is a FIRST-ORDER model: it only knows about pairs of consecutive pages.
It cannot represent longer patterns. Proper sequence modelling would need a
Markov chain of higher order, n-grams, or a recurrent network - a different
model class that would not fit into a flat feature vector, and deep learning
is out of scope for this project. Reducing the whole route to one number is
a deliberate approximation, and the report should say so rather than claim
sequence modelling.

Like the population baseline, this is fitted once from a warm-up window and
then frozen, so scoring a session never consults data from its future.
"""

import math

from features.spec import RARITY_ALPHA


class PageTransitionModel:
    """Counts how often each page follows each other page, population-wide."""

    def __init__(self):
        self._counts: dict[tuple[str, str], int] = {}
        self._from_totals: dict[str, int] = {}
        self._vocabulary: set[str] = set()
        self.n_transitions = 0

    def fit(self, page_sequences: list[list[str]]) -> "PageTransitionModel":
        """Learn from a list of per-session page sequences."""
        for sequence in page_sequences:
            pages = [p for p in sequence if p]
            self._vocabulary.update(pages)
            for i in range(len(pages) - 1):
                key = (pages[i], pages[i + 1])
                self._counts[key] = self._counts.get(key, 0) + 1
                self._from_totals[pages[i]] = self._from_totals.get(pages[i], 0) + 1
                self.n_transitions += 1
        return self

    def transition_probability(self, from_page: str, to_page: str) -> float:
        """
        Laplace-smoothed probability of moving from one page to another.

        Smoothing matters: an unseen transition must get a small positive
        probability, not zero, or its log would be negative infinity.
        """
        vocabulary_size = max(len(self._vocabulary), 1)
        count = self._counts.get((from_page, to_page), 0)
        total = self._from_totals.get(from_page, 0)
        return (count + RARITY_ALPHA) / (total + RARITY_ALPHA * vocabulary_size)

    def score_sequence(self, pages: list[str]) -> float:
        """
        Mean negative log probability of the transitions in this session.

        Higher means a rarer route. Returns 0.0 for a session with fewer
        than two page views - there is no route to speak of - and for an
        unfitted model.
        """
        clean = [p for p in pages if p]
        if len(clean) < 2 or self.n_transitions == 0:
            return 0.0

        total = 0.0
        for i in range(len(clean) - 1):
            probability = self.transition_probability(clean[i], clean[i + 1])
            total += -math.log(max(probability, 1e-12))

        return total / (len(clean) - 1)
