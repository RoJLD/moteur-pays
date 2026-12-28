"""What we expected of France's public accounts, frozen before they come out, and what came out."""


def messages() -> dict[str, str]:
    """Every message, by expectation: the yearly accounts, then the State's monthly budget."""
    from modules.attentes import budget, comptes

    return comptes.messages() | budget.messages()
