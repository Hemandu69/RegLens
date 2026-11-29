"""Paragraph parser: HTML/PDF -> Blocks -> numbered paragraphs with heading paths."""

from reglens_ingest.parse.assemble import ParsedParagraph, ParseOutput, assemble
from reglens_ingest.parse.blocks import Block, Footnote

__all__ = ["Block", "Footnote", "ParseOutput", "ParsedParagraph", "assemble"]
