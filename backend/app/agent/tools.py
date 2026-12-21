import json
import re
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import String, any_, bindparam, func, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import grounding, rules
from app.agent.llm import ToolDefinition
from app.models import Carrier, InboundEmail, Load
from app.schemas.carrier import NonBlankText
from app.schemas.email import Decision, NoNul
from app.schemas.load import Rate


class InvalidOutput(Exception):
    """The model's output broke the rules. The message is shown to the model on the retry."""


def drop_hash(reference: str) -> str:
    """Carriers often write a load number as #4521."""
    reference = reference.removeprefix("#").strip()
    if not reference:
        raise ValueError("must not be empty")
    return reference


LoadReference = Annotated[NonBlankText, AfterValidator(drop_hash)]

# Words carriers put before a load number: "LD-4521", "Load #4521", "load no. 4521", "No: 4521".
# The prefix must end in a separator or be followed by a digit, so "LDN7" keeps its letters.
REFERENCE_PREFIX = re.compile(
    r"^(?:load\s*(?:no\b\.?|number\b|#)?|ld|no\b\.?)(?:[\s#.:-]+|(?=\d))", re.IGNORECASE
)


def normalize_reference(reference: str) -> str | None:
    """The reference without a leading # or load prefix, or None if that changes nothing."""
    normalized = REFERENCE_PREFIX.sub("", reference.strip().lstrip("#").strip()).strip()
    return normalized if normalized and normalized != reference else None


def reference_forms(references: Iterable[str]) -> set[str]:
    """Each reference as written and normalized: "LD-4521" also gives "4521"."""
    forms = set(references)
    return forms | {form for ref in forms if (form := normalize_reference(ref)) is not None}


def reference_candidates(text: str) -> set[str]:
    """Every word of the text that could be a load reference, in the cases it may be stored in."""
    words = set(re.findall(r"\w+(?:-\w+)*", text)) | set(re.findall(r"\w+", text))
    return {form for word in words for form in (word, word.upper(), word.lower())}


class ToolArguments(BaseModel):
    # An unknown argument, such as org_id, is an error.
    model_config = ConfigDict(extra="forbid")


class FindLoadArguments(ToolArguments):
    reference_number: LoadReference


class GetCarrierArguments(ToolArguments):
    pass


class CheckRateRulesArguments(ToolArguments):
    reference_number: LoadReference
    offered_rate: Rate


class AgentResult(ToolArguments):
    """The arguments of draft_reply: the agent's final answer."""

    load_reference: LoadReference
    offered_rate: Rate
    decision: Decision
    counter_rate: Rate | None
    reply_text: Annotated[NonBlankText, NoNul]
    confidence: Annotated[float, Field(ge=0, le=1)]


def define(name: str, description: str, arguments: type[BaseModel]) -> ToolDefinition:
    schema = arguments.model_json_schema()
    schema.pop("title", None)
    return ToolDefinition(name=name, description=description, parameters=schema)


TOOL_DEFINITIONS = (
    define(
        "find_load",
        "Look up a load of this brokerage by its reference number.",
        FindLoadArguments,
    ),
    define(
        "get_carrier",
        "Look up the carrier who sent the email, by the sender's address.",
        GetCarrierArguments,
    ),
    define(
        "check_rate_rules",
        "Apply the brokerage's rate rules to an offer. Its decision is final.",
        CheckRateRulesArguments,
    ),
    define(
        "draft_reply",
        "Finish: give the result and the reply to the carrier. Call this last.",
        AgentResult,
    ),
)


def parse[T: BaseModel](model: type[T], raw_arguments: str) -> T:
    """Turn the model's raw JSON arguments into a checked Pydantic object."""
    try:
        return model.model_validate_json(raw_arguments or "{}")
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in problem['loc']) or 'arguments'}: {problem['msg']}"
            for problem in error.errors(include_url=False)
        )
        raise InvalidOutput(f"Invalid arguments: {problems}") from None


class AgentTools:
    """The lookup tools for one email. The org and the sender come from the email row,
    never from the model, and every query filters by the org."""

    def __init__(self, session: AsyncSession, email: InboundEmail) -> None:
        self.session = session
        self.org_id = email.org_id
        self.from_email = email.from_email
        # The load whose negotiation this email continues, if any, and how far it got.
        self.conversation_load_id: int | None = None
        self.earlier_counters: Sequence[Decimal] = ()
        self.price_edited = False

    async def load_by_reference(self, reference_number: str) -> Load | None:
        """The exact reference wins, since some brokerages really use "LD-4521"; then the
        reference without its prefix."""
        for reference in (reference_number, normalize_reference(reference_number)):
            if reference is None:
                continue
            query = select(Load).where(
                Load.org_id == self.org_id, Load.reference_number == reference
            )
            load = (await self.session.execute(query)).scalar_one_or_none()
            if load is not None:
                return load
        return None

    async def loads_mentioned(self, text: str) -> list[str]:
        """The references of this org's loads that the text mentions, sorted. One query."""
        candidates = bindparam("candidates", sorted(reference_candidates(text)), ARRAY(String))
        query = select(Load.reference_number).where(
            Load.org_id == self.org_id, Load.reference_number == any_(candidates)
        )
        found = set((await self.session.execute(query)).scalars().all())
        spans = {ref: grounding.reference_spans(text, ref) for ref in found}

        def inside_longer(ref: str, start: int, end: int) -> bool:
            """True if this mention is part of a longer reference, like 4521 in LD-4521."""
            return any(
                len(other) > len(ref) and other_start <= start and end <= other_end
                for other in found
                for other_start, other_end in spans[other]
            )

        # A load counts only where it is mentioned on its own.
        return sorted(
            ref for ref in found if any(not inside_longer(ref, *span) for span in spans[ref])
        )

    async def carriers_for_sender(self) -> Sequence[Carrier]:
        """At most two carriers: two means the address is shared, so the sender is unclear."""
        query = (
            select(Carrier)
            .where(
                Carrier.org_id == self.org_id,
                func.lower(Carrier.email) == self.from_email.lower(),
            )
            .order_by(Carrier.id)
            .limit(2)
        )
        return (await self.session.execute(query)).scalars().all()

    async def find_load(self, arguments: FindLoadArguments) -> dict[str, Any]:
        load = await self.load_by_reference(arguments.reference_number)
        if load is None:
            return {"found": False}
        # Never max_rate: the model must not see the brokerage's ceiling.
        return {
            "found": True,
            "reference_number": load.reference_number,
            "origin": load.origin,
            "destination": load.destination,
            "pickup_date": load.pickup_date.isoformat(),
            "posted_rate": str(load.posted_rate),
            "status": load.status,
        }

    async def get_carrier(self, arguments: GetCarrierArguments) -> dict[str, Any]:
        carriers = await self.carriers_for_sender()
        if not carriers:
            return {"found": False}
        if len(carriers) > 1:
            return {"found": False, "reason": "several carriers use this address"}
        return {"found": True, "name": carriers[0].name, "mc_number": carriers[0].mc_number}

    def rates_for(self, load: Load, offered_rate: Decimal) -> rules.RateDecision:
        """The rate rules, with the counters this carrier already got for the load."""
        if load.id != self.conversation_load_id:
            return rules.check_rate_rules(load, offered_rate)
        rates = rules.check_rate_rules(load, offered_rate, self.earlier_counters)
        # After a broker set a price by hand, only an acceptable offer has a clear answer.
        return rules.NO_ANSWER if self.price_edited and rates.decision != "accept" else rates

    async def check_rate_rules(self, arguments: CheckRateRulesArguments) -> dict[str, Any]:
        load = await self.load_by_reference(arguments.reference_number)
        if load is None:
            return {"found": False}
        result = self.rates_for(load, arguments.offered_rate)
        counter_rate = None if result.counter_rate is None else str(result.counter_rate)
        return {"decision": result.decision, "counter_rate": counter_rate, "reason": result.reason}

    async def run(self, name: str, raw_arguments: str) -> str:
        """Run one lookup tool and return its result as JSON text for the model."""
        if name == "find_load":
            result = await self.find_load(parse(FindLoadArguments, raw_arguments))
        elif name == "get_carrier":
            result = await self.get_carrier(parse(GetCarrierArguments, raw_arguments))
        elif name == "check_rate_rules":
            result = await self.check_rate_rules(parse(CheckRateRulesArguments, raw_arguments))
        else:
            raise InvalidOutput(f"Unknown tool: {name}")
        return json.dumps(result)
