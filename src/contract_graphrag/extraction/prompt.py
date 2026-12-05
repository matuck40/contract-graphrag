"""Instructions and inputs for the two extraction passes.

What: the fixed instructions of pass 1 (the preamble: title, dates, parties)
and pass 2 (each chunk: clauses, governing law, term), and the function that
builds the input of pass 2.

Why these rules: every fact is later kept only if its quote is in the chunk
(verify.py) and its value is in its quote (Task 5), so the model is told to
copy, not to paraphrase. Names follow the ground truth's conventions (short
jurisdiction name, legal party name), since compare_graphs counts a
different name as a different fact. The party list from pass 1 is given to
pass 2 so that "Client" in chunk 20 is known to be Vitamin Shoppe.
"""

from contract_graphrag.extraction.facts import PartyFact
from contract_graphrag.extraction.schema import CLAUSE_CATEGORIES

_QUOTE_RULES = """\
Quotes:
- Every quote must be copied word for word from the text given, with the same
  case and punctuation. Never paraphrase, shorten inside, or join two places.
- Keep each quote to the shortest passage that proves the fact.
- Text in brackets such as [*****] is redacted: never guess what it hides."""

HEADER_INSTRUCTIONS = f"""\
You read the first part of a commercial contract and return its header.

- title: the agreement's name as written, in title case (e.g. "Sponsorship Agreement").
- contract_type: the kind of agreement in one or two words (e.g. "Sponsorship"), or null.
- agreement_date, effective_date: calendar dates (YYYY-MM-DD) when the text gives
  them, else null.
- parties: every company or person that signs. For each:
  - name: the full legal name as written (e.g. "Excite, Inc.").
  - role: the defined term the contract uses for that party (e.g. "Client"); if the
    contract only uses a short form of the name, use that short form (e.g. "Excite").
  - aliases: every name the contract defines for the party, including the role.
  - quote: the passage that introduces the party.
- quote: the passage that names the agreement.

{_QUOTE_RULES}"""

_CATEGORY_LIST = "\n".join(f"- {category}" for category in CLAUSE_CATEGORIES)

CHUNK_INSTRUCTIONS = f"""\
You read one passage of a commercial contract and return the facts it states.
The parties of the contract are listed before the passage.

clauses: every clause in the passage that belongs to one of these categories
(CUAD), with its category spelled exactly as listed:
{_CATEGORY_LIST}
For each clause:
- binds: the parties the clause imposes an obligation or restriction on.
- benefits: the parties the clause grants a right or protection to.
- A clause that applies to both parties ("each party", "either party",
  "neither party") binds and benefits both. A party the clause does not
  concern gets no entry. Name parties as in the list (name or alias).
One entry per category: if the passage holds several sentences of the same
category, quote the main one and list the parties of all of them.

jurisdiction: the law that governs the contract, by the short name of the state
or country (e.g. "California", not "State of California"), or null.

term: the duration of the contract, or null.
- term_text: the sentence that sets the term.
- expiration_date: only if the text gives a calendar date, else null.
- auto_renew: true or false if the passage says whether it renews, else null.
- notice_period_days: days of notice to stop a renewal, if stated, else null.

Return empty lists and nulls when the passage states none of these.

{_QUOTE_RULES}"""


def chunk_input(chunk_text: str, parties: list[PartyFact]) -> str:
    """The input of pass 2: the parties with their aliases, then the passage."""
    lines = ["Parties of this contract:"]
    for party in parties:
        aliases = ", ".join(f'"{alias}"' for alias in party.aliases) or "none"
        lines.append(f'- {party.name} (role "{party.role}"; also called: {aliases})')
    lines += ["", "Passage:", chunk_text]
    return "\n".join(lines)
