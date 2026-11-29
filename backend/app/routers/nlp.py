from fastapi import APIRouter, Depends

from ..auth import require_permission
from ..nlp import Token, analyze_text
from ..schemas import TextRequest

router = APIRouter(prefix="/nlp", tags=["nlp"], dependencies=[Depends(require_permission("vocab.read"))])


@router.post("/analyze")
def analyze(payload: TextRequest) -> dict[str, list[Token]]:
    return {"tokens": analyze_text(payload.text, payload.lang)}
