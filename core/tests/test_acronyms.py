from reglens_core.retrieval.acronyms import expansions, find_definitions, rare


def test_finds_definitions_whose_initials_match() -> None:
    defs = find_definitions(
        [
            "The NBFC shall issue a detailed Show Cause Notice (SCN) to the persons concerned.",
            "Every borrower gets a Key Facts Statement (KFS) and a Video based Customer "
            "Identification Process (V-CIP) where needed.",
            "Lenders shall comply with clause (a) and pay (Rs 50,000) under item (iv) (KYC).",
        ]
    )
    assert defs["SCN"] == "Show Cause Notice"
    assert defs["KFS"] == "Key Facts Statement"
    assert defs["V-CIP"] == "Video based Customer Identification Process"
    assert "KYC" not in defs and "iv" not in defs  # brackets that aren't definitions


def test_expansions_only_where_the_abbreviation_stands_alone() -> None:
    defs = {"SCN": "Show Cause Notice", "KFS": "Key Facts Statement"}
    clause = "The NBFC shall give not less than 21 days to respond to the said SCN."
    assert expansions(clause, defs) == "Abbreviations: SCN = Show Cause Notice"
    assert expansions("Issue a Show Cause Notice (SCN) first.", defs) is None  # spelled out
    assert expansions("SCNs and KFSX are different words.", defs) is None


def test_rare_drops_everyday_abbreviations() -> None:
    texts = ["REs shall do this."] * 30 + ["The SCN shall be issued."]
    assert rare({"REs": "Regulated Entities", "SCN": "Show Cause Notice"}, texts) == {
        "SCN": "Show Cause Notice"
    }
