"""A second opinion on a pasted answer: check its links, look for other sources, judge each statement."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from typing import Any

from agents import answer_checker, fact_checker
from agents.answer_checker import cautious, suspicious
from agents.base import AgentReplyError, AgentSpec
from agents.fact_checker import Pair
from config.settings import Settings
from models.claim import Claim, ClaimCategory, Evidence, VerificationStatus
from models.opinion import CheckedLink, Correction, Opinion, Shows
from models.report import ResearchResult
from models.research import NO_QUESTION, Depth, ResearchRequest, Stage, Subtask, Verdict
from orchestration.agent_manager import AgentManager
from orchestration.research_workflow import CollectorFactory, ResearchFailed
from orchestration.state_manager import RunGuard, StateManager
from reports.opinion import render_opinion
from tools.answer_text import split_answer
from tools.citation_manager import SourceRegistry
from tools.passages import best_passages, split_passages
from tools.source_evaluator import evaluate, search_terms

log = logging.getLogger("tueswarm.opinion")

STATEMENTS = {Depth.QUICK: 5, Depth.STANDARD: 10, Depth.DEEP: 20}
MOST_LINKS = 20
# Posts repeat what is said elsewhere, often wrongly, and these sites do not let software read them.
SOCIAL_SITES = frozenset(
    "facebook.com instagram.com linkedin.com pinterest.com quora.com reddit.com threads.net threads.com tiktok.com "
    "twitter.com x.com youtube.com".split()
)
NEW_SOURCES_PER_CLAIM = 3
PAIRS_PER_CALL = 10
MOST_PASSAGES = 4  # For each correction
_RANK = [Shows.NOTHING, Shows.PART, Shows.ALL, Shows.DIFFERS]


class SecondOpinionWorkflow:
    """Checks one pasted answer. Create a new instance for every run."""

    def __init__(
        self,
        settings: Settings,
        manager: AgentManager,
        state: StateManager,
        guard: RunGuard,
        collector_factory: CollectorFactory,
        on_save: Callable[[ResearchResult], None] = lambda r: None,
    ):
        self.settings = settings
        self.manager = manager
        self.state = state
        self.guard = guard
        self.collector_factory = collector_factory
        self.on_save = on_save
        self.result: ResearchResult | None = None

    def run(self, request: ResearchRequest, saved: ResearchResult | None = None) -> ResearchResult:
        """Check an answer. With ``saved``, continue an interrupted check after its last finished step."""
        order = list(Depth)
        if order.index(request.depth) > order.index(Depth(self.settings.max_research_depth)):
            request = request.model_copy(update={"depth": Depth(self.settings.max_research_depth)})
            self.state.warn(f"Depth was reduced to {request.depth}, the configured maximum.")
        self.request = request
        self.result = saved.model_copy(update={"request": request}) if saved else ResearchResult(request=request)
        if self.result.opinion is None:
            self.result.opinion = Opinion(sentences=split_answer(request.answer))
        self.opinion = self.result.opinion
        # Agents read only short passages here, so sources cost little. Research has its own, lower limit.
        links = list(dict.fromkeys(u for s in self.opinion.sentences for u in s.links))
        statements = min(STATEMENTS[request.depth], self.settings.max_claims)
        self.registry = SourceRegistry(min(len(links), MOST_LINKS) + NEW_SOURCES_PER_CLAIM * statements)
        self.registry.restore(self.result.sources)
        self.collector = self.collector_factory(self.registry, request, self.state, self.guard)
        self.collector.queries = list(self.result.queries)
        self.collector.topic = ""
        self.collector.skipped_sites = SOCIAL_SITES
        self.state.sources(len(self.registry))

        for step, work in (
            ("links", lambda: self._check_links(links)),
            ("statements", self._find_statements),
            ("search", self._search),
            ("judge", self._judge),
            ("correct", self._correct),
        ):
            if step not in self.result.completed:
                self.guard.check()
                work()
                self.result.completed.append(step)
                self._save()
        self.opinion.markdown = render_opinion(self.result, self.state.progress.warnings)
        self._save()
        return self.result

    # --- 1. The answer's own links -----------------------------------------------------------

    def _check_links(self, urls: list[str]) -> None:
        if not urls:
            return
        self.state.stage(Stage.CHECKING_LINKS)
        if len(urls) > MOST_LINKS:
            self.state.warn(f"The answer has {len(urls)} links. Only the first {MOST_LINKS} were opened.")
        for url, source, state, note in self.collector.read_links(urls[:MOST_LINKS]):
            if source:
                evaluate(source, self.request.answer)
            self.opinion.links.append(
                CheckedLink(url=url, state=state, note=note, source_id=source.id if source else "")
            )
        self.result.sources = self.registry.all()

    # --- 2. The statements in it -------------------------------------------------------------

    def _find_statements(self) -> None:
        self.state.stage(Stage.READING_ANSWER)
        most = min(STATEMENTS[self.request.depth], self.settings.max_claims)
        asked = self.request.question if self.request.question != NO_QUESTION else ""
        task = answer_checker.reading_task(self.opinion.sentences, asked, most)
        try:
            output = self.manager.run_one(answer_checker.READER, task)
        except AgentReplyError as error:
            raise ResearchFailed(f"The statements in the answer could not be listed. {error}") from error
        found, self.opinion.left_out = answer_checker.claims_from(output, self.opinion.sentences, most)
        self.result.claims = [claim for claim, _, _ in found]
        self.opinion.sentence_of = {claim.id: number for claim, number, _ in found}
        self._queries = {claim.id: query for claim, _, query in found}
        if output.claims and not found:
            self.state.warn("The model listed statements that are not in the answer, so none of them was checked.")
        self.state.claims(self.result.claims, 0)

    # --- 3. Other sources --------------------------------------------------------------------

    def _search(self) -> None:
        if not self.result.claims:
            return
        self.state.stage(Stage.GATHERING)
        queries = getattr(self, "_queries", {})
        for claim in self.result.claims:
            self.collector.question = claim.text
            scholarly = claim.category in (ClaimCategory.SCIENTIFIC, ClaimCategory.HEALTH)
            query = queries.get(claim.id) or " ".join(search_terms(claim.text)[:8])
            self.collector.collect(
                [Subtask(agent="data" if scholarly else "primary", question=claim.text, search_queries=[query])],
                1,
                5,
                limit=len(self.registry) + NEW_SOURCES_PER_CLAIM,
                verification=True,
            )
            self.result.sources = self.registry.all()
            self.result.queries = list(self.collector.queries)
            self._save()
        if not any(s.for_verification for s in self.registry.all()):
            self.state.warn(
                "No other source was found for any statement, so only the answer's own links could be used."
            )

    # --- 4. Judging --------------------------------------------------------------------------

    def _pairs(self, claims: list[Claim]) -> list[Pair]:
        """For every statement, the likeliest passages of the pages it links, then of the other sources."""
        sources = [s for s in self.registry.all() if s.content]
        pairs: list[Pair] = []
        for claim in claims:
            own = [s for s in sources if s.id in {k.source_id for k in self._links_of(claim)}]
            others = [s for s in sources if s not in own]
            pairs += best_passages([claim], own, per_claim=2 * max(1, min(len(own), 3)), per_source=2, enough=0.2)
            pairs += best_passages([claim], others, per_claim=3, per_source=1)
        return pairs

    def _links_of(self, claim: Claim) -> list[CheckedLink]:
        wanted = self.opinion.sentences[self.opinion.sentence_of[claim.id] - 1].links
        return [k for k in self.opinion.links if k.url in wanted and k.source_id]

    def _judge(self) -> None:
        claims = self.result.claims
        if not claims:
            return
        self.state.stage(Stage.VERIFYING)
        # Whoever waits sees each group as soon as it is done, and an interrupted check goes on with the rest.
        for group in self._groups([c for c in claims if not c.checked]):
            self._judge_group(group)
            self.state.claims(claims, sum(c.checked for c in claims))
            self._save()

    def _groups(self, claims: list[Claim]) -> Iterator[list[Pair]]:
        """The pairs of a few statements at a time, as many as fit in one call to the judge."""
        group: list[Pair] = []
        for claim in claims:
            pairs = self._pairs([claim])
            if not pairs:
                self._decide(claim, [], had_passages=False)
                self._note_links([claim], [], {})
            if group and len(group) + len(pairs) > PAIRS_PER_CALL:
                yield group
                group = []
            group += pairs
        if group:
            yield group

    def _judge_group(self, pairs: list[Pair]) -> None:
        answers: dict[int, Shows] = {}
        doubtful: set[int] = set()
        for start in range(0, len(pairs), PAIRS_PER_CALL):
            batch = pairs[start : start + PAIRS_PER_CALL]
            try:
                output = self.manager.run_one(answer_checker.JUDGE, answer_checker.pairs_task(batch, self.registry))
            except AgentReplyError as error:
                self.state.warn(f"Some passages were not compared with the answer: {error}")
                continue
            for item in output.answers:
                if 0 < item.pair <= len(batch):
                    pair = batch[item.pair - 1]
                    answers[start + item.pair - 1] = cautious(item.shows, pair)
                    if suspicious(item.shows, pair, self._title(pair)):
                        doubtful.add(start + item.pair - 1)
        # What does not show a statement may contradict it unnoticed: "sank in 1912" for "sank in 1915".
        shown = {pairs[n][0].id for n, shows in answers.items() if shows == Shows.ALL and n not in doubtful}
        doubtful |= {n for n, shows in answers.items() if shows != Shows.ALL and pairs[n][0].id not in shown}
        self._look_again(pairs, answers, doubtful)
        claims = list({id(claim): claim for claim, _, _ in pairs}.values())
        self._note_links(claims, pairs, answers)
        for claim in claims:
            mine = {n for n, (c, _, _) in enumerate(pairs) if c is claim}
            self._decide(claim, [(pairs[n], answers[n]) for n in sorted(mine & answers.keys())], had_passages=True)

    def _title(self, pair: Pair) -> str:
        return self.registry.get(pair[1]).title

    def _look_again(self, pairs: list[Pair], answers: dict[int, Shows], doubtful: set[int]) -> None:
        """Ask once more about every contradiction, because a wrong accusation is worse than a missed one.

        ``doubtful`` pairs, where the words hint at a contradiction that the judge did not see, are asked too.
        """
        numbers = [n for n, shows in sorted(answers.items()) if shows == Shows.DIFFERS or n in doubtful]
        for start in range(0, len(numbers), PAIRS_PER_CALL):
            batch = numbers[start : start + PAIRS_PER_CALL]
            sure: set[int] = set()
            try:
                task = answer_checker.pairs_task([pairs[n] for n in batch], self.registry)
                output = self.manager.run_one(answer_checker.SECOND_LOOK, task)
                sure = {a.pair for a in output.answers if a.same_thing and not a.both_can_be_true}
            except AgentReplyError as error:
                self.state.warn(f"Some contradictions could not be confirmed, so they are not shown: {error}")
            for place, number in enumerate(batch, 1):
                pair = pairs[number]
                if place in sure and not answer_checker.repeats(pair):
                    answers[number] = Shows.DIFFERS
                elif (
                    answers[number] == Shows.DIFFERS
                    or answer_checker.denies(pair, self._title(pair))
                    or answer_checker.goes_beyond(pair)
                ):
                    answers[number] = Shows.NOTHING

    def _note_links(self, claims: list[Claim], pairs: list[Pair], answers: dict[int, Shows]) -> None:
        """Record what each linked page shows of the statements beside the link."""
        for claim in claims:
            for link in self._links_of(claim):
                asked = [n for n, (c, source, _) in enumerate(pairs) if c is claim and source == link.source_id]
                known = [answers[n] for n in asked if n in answers]
                # No answer from the model says nothing about the page. No fitting passage does.
                if known or not asked:
                    link.shows[claim.id] = max(known, key=_RANK.index, default=Shows.NOTHING)

    def _decide(self, claim: Claim, judged: list[tuple[Pair, Shows]], had_passages: bool) -> None:
        if had_passages and not judged:
            claim.explanation = "Not checked: the model gave no usable answer about this statement."
            return
        shown = {shows for _, shows in judged}
        full = Shows.ALL in shown
        S = VerificationStatus
        status = S.UNVERIFIED
        if full:
            status = S.VERIFIED
        elif Shows.DIFFERS in shown:
            status = S.CONTRADICTED
        # A passage that shows only part of a statement does not confirm it.
        evidence = [
            Evidence(source_id=source, quote=text, stance="contradicts" if shows == Shows.DIFFERS else "supports")
            for (_, source, text), shows in judged
            if shows in (Shows.ALL, Shows.DIFFERS)
        ]
        verdict = Verdict(claim_id=claim.id, status=status, explanation="", evidence=evidence)
        fact_checker.adjudicate(claim, verdict, self.registry)
        if full and answer_checker.second_source(claim, self.registry):
            claim.status = S.VERIFIED
        supports = [e.source_id for e in claim.located_evidence("supports")]
        if claim.status == S.VERIFIED and not answer_checker.well_sourced(claim, supports, self.registry):
            claim.status = S.PARTIALLY_VERIFIED
        against = [e.source_id for e in claim.located_evidence("contradicts")]
        if claim.status == S.CONTRADICTED and not answer_checker.well_sourced(claim, against, self.registry):
            claim.status = S.UNVERIFIED
        close = [source for (_, source, _), shows in judged if shows == Shows.PART]
        claim.explanation = answer_checker.explain(claim, full, self.registry, close)

    # --- 5. What is right instead --------------------------------------------------------------

    def _correct(self) -> None:
        """Find what is right instead of a contradicted statement, and check it like any other statement."""
        wrong = [c for c in self.result.claims if c.status == VerificationStatus.CONTRADICTED]
        pairs = [(c, e.source_id, e.quote) for c in wrong for e in c.located_evidence("contradicts")]
        # Claim id and right words to the corrected claim and both words.
        ideas: dict[tuple[str, str], tuple[Claim, str, str]] = {}
        found: dict[str, list[tuple[str, str, str]]] = {}
        quotes: dict[tuple[str, str], str] = {}
        try:
            for batch, item in self._asked(answer_checker.CORRECTOR, pairs):
                claim = batch[item.pair - 1][0]
                if idea := answer_checker.replaced(claim, item.wrong, item.right):
                    ideas.setdefault((claim.id, idea[2].lower()), idea)
            words = {id(new): (old, right) for new, old, right in ideas.values()}
            for batch, item in self._asked(answer_checker.JUDGE, self._passages_with(ideas, pairs)):
                new, source, passage = pair = batch[item.pair - 1]
                old, right = words[id(new)]
                if answer_checker.holds(item.shows, pair, old):
                    found.setdefault(new.id, []).append((source, old, right))
                    quotes.setdefault((new.id, source), passage)
        except AgentReplyError as error:
            self.state.warn(f"Some contradicted statements were not corrected: {error}")
        settled = {c.id: answer_checker.settle(c, found.get(c.id, []), self.registry) for c in wrong}
        backed = self._backed([(c, settled[c.id]) for c in wrong if settled[c.id]])
        for claim in wrong:
            if correction := settled[claim.id]:
                if others := backed.get(claim.id):
                    claim.status = VerificationStatus.PARTIALLY_VERIFIED
                    claim.explanation = answer_checker.explain_disagreement(correction, [e.source_id for e in others])
                    claim.evidence += self.registry.check_evidence(others)[0]
                else:
                    self.opinion.corrections[claim.id] = correction
                    claim.explanation = answer_checker.explain_correction(correction)
                # The passages that say what is right are better evidence than those that made the judge doubt.
                shown = [
                    Evidence(source_id=i, quote=quotes[claim.id, i], stance="contradicts")
                    for i in correction.source_ids
                ]
                claim.evidence = claim.located_evidence("supports") + self.registry.check_evidence(shown)[0]

    def _backed(self, corrected: list[tuple[Claim, Correction]]) -> dict[str, list[Evidence]]:
        """Passages in other pages that were read and give the very number that is about to be called wrong."""
        pairs: list[Pair] = []
        for claim, correction in corrected:
            sources = [s for s in self.registry.all() if s.content and s.id not in correction.source_ids]
            fitting = [
                (claim, source.id, passage)
                for source in sources
                for passage in split_passages(source.content)
                if answer_checker.gives(claim, correction.wrong, passage)
            ]
            pairs += fitting[:MOST_PASSAGES]
        backed: dict[str, list[Evidence]] = {}
        try:
            for batch, item in self._asked(answer_checker.JUDGE, pairs):
                claim, source, passage = pair = batch[item.pair - 1]
                if answer_checker.agrees(item.shows, pair):
                    evidence = Evidence(source_id=source, quote=passage, stance="supports")
                    backed.setdefault(claim.id, []).append(evidence)
        except AgentReplyError as error:
            self.state.warn(f"Some corrections were not compared with the other sources: {error}")
        return backed

    def _asked(self, agent: AgentSpec, pairs: list[Pair]) -> Iterator[tuple[list[Pair], Any]]:
        """Each usable answer of an agent about numbered pairs, with the pairs it was asked about."""
        for start in range(0, len(pairs), PAIRS_PER_CALL):
            batch = pairs[start : start + PAIRS_PER_CALL]
            for item in self.manager.run_one(agent, answer_checker.pairs_task(batch, self.registry)).answers:
                if 0 < item.pair <= len(batch):
                    yield batch, item

    def _passages_with(self, ideas: dict[tuple[str, str], tuple[Claim, str, str]], pairs: list[Pair]) -> list[Pair]:
        """Passages that contain the right words: those that were judged, and others in the pages that were read."""
        sources = [s for s in self.registry.all() if s.content]
        found: list[Pair] = []
        for new, _, right in ideas.values():
            known = [(new, source, text) for claim, source, text in pairs if claim.id == new.id]
            others = best_passages([new], sources, per_claim=8, per_source=2)
            fitting = [p for p in [*known, *others] if answer_checker.says(p[2], right)]
            unique = {(source, text): (new, source, text) for _, source, text in fitting}
            found += list(unique.values())[:MOST_PASSAGES]
        return found

    def _save(self) -> None:
        self.on_save(self.result)
