"""Figures as they are written in French."""


def nombre(x: float, decimales: int = 0) -> str:
    texte = f"{x:,.{decimales}f}".replace(",", " ").replace(".", ",").replace("-", "−")
    return texte.removeprefix("−") if not any(c in "123456789" for c in texte) else texte


def pourcent(x: float, decimales: int = 0) -> str:
    return f"{nombre(100 * x, decimales)} %"
