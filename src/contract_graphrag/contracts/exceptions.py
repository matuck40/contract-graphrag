"""The 404 answers of GET /contracts."""

from fastapi import HTTPException


class ContractNotFound(HTTPException):
    def __init__(self) -> None:
        super().__init__(404, "No contract has this id.")


class PassageNotFound(HTTPException):
    def __init__(self) -> None:
        super().__init__(404, "The contract does not hold this passage.")
