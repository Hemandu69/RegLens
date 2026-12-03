"""The rule check of the obligation queue: duties approved, plain non-duties rejected,
anything in between left for a person."""

import pytest

from reglens_core.triage import classify

DUTIES = [
    "RE shall ensure that all data is stored only in servers located within India.",
    "A PA shall not give an option for ATM PIN as a factor of authentication.",
    "Obtain the Permanent Account Number or equivalent e-document thereof.",
    "Duly record reason(s) of rejection for any application for onboarding.",
    "Formulate a clear work flow and standard operating procedure for V-CIP.",
    "Be satisfied that the respondent bank has conducted CDD on customers.",
    "The features of such PPIs shall be clearly communicated by SMS / e-mail / any other means.",
    "Make the customer aware that no further transactions will be permitted until KYC is done.",
    "Issuer shall introduce a system where wallet debits shall be permitted only by an AFA.",
    "The use of INR denominated PPIs for cross-border transactions shall not be permitted.",
    "Provisions of PMLA, 2002 and Rules framed thereunder shall be applicable to PPI issuer.",
    "The borrower shall be given an explicit option to exit a digital loan during a cooling-off "
    "period. The period shall be determined by the Board of the RE.",
    'The acquiring company and the target company shall not be related parties, where "related '
    'party" means:',
    "Note: (1) The payment towards service charges shall be at pre-determined rates.",
]

NOT_DUTIES = [
    ("These Directions shall be applicable to all digital lending activities.", "apply to"),
    ("These Directions shall come into force with immediate effect.", "commencement"),
    (
        "Notwithstanding the repeal under sub-para (i), anything done shall be deemed valid.",
        "repeal",
    ),
    ('"Digital lending" means a remote and automated lending process.', "definition"),
    ("Banks shall, at their option, open an NRO account of a foreign student.", "permission"),
    ("PPI issuer shall be permitted to co-brand such instruments.", "permission"),
    ("PPI-MTS shall remain exempted from interoperability.", "exemption"),
    ("The above instructions shall be without derogation to any other law.", "interpretation"),
    ("For the purpose of this MD, the following definitions shall be applicable:", "definition"),
    (
        "Explanation: Unregistered trusts / partnership firms shall be included under the term "
        "'unincorporated association'.",
        "definition",
    ),
    (
        "Explanation: The eligible financial collateral specified herein shall be as defined "
        "under the Capital Adequacy Directions.",
        "definition",
    ),
    (
        "Provided that for the purpose of these Directions, the following list of entities shall "
        "be considered as REs - Commercial Banks;",
        "apply to",
    ),
]

FOR_A_PERSON = [
    "Banks shall be permitted to load / reload PPIs through BCs subject to BC guidelines.",
    "In case of non-bank PPIs, cash withdrawal shall be permitted upto Rs.2,000/- per transaction.",
    "The holders of PPIs shall be permitted to redeem the outstanding balance.",
    "Hold pooled accounts managed by professional intermediaries.",
    "The bank shall, at their option, not issue UCIC to all walk-in / occasional customers "
    "provided it is ensured that there is adequate mechanism to identify them.",
]


@pytest.mark.parametrize("text", DUTIES)
def test_duties_are_approved(text: str) -> None:
    assert classify(text)[0] == "approve"


@pytest.mark.parametrize(("text", "kind"), NOT_DUTIES)
def test_plain_non_duties_are_rejected_with_a_reason(text: str, kind: str) -> None:
    decision, reason = classify(text)
    assert decision == "reject"
    assert kind.split()[0] in reason


@pytest.mark.parametrize("text", FOR_A_PERSON)
def test_borderline_wording_is_left_for_a_person(text: str) -> None:
    assert classify(text)[0] == "leave"
