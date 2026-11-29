from fastapi import APIRouter

from ..nlp import Token, analyze_text
from ..schemas import TextRequest

router = APIRouter(prefix="/nlp", tags=["nlp"])


@router.post("/analyze")
def analyze(payload: TextRequest) -> dict[str, list[Token]]:
    return {"tokens": analyze_text(payload.text, payload.lang)}
