import logging

from core.models import ExtractedJobData

logger = logging.getLogger(__name__)


class LocalEmbedder:
    """Generates 768-dim normalized embeddings locally using sentence-transformers."""

    def __init__(self, model_name: str = "BAAI/bge-base-en-v1.5") -> None:
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading local embedding model '%s'...", self.model_name)
            self._model = SentenceTransformer(self.model_name)
        return self._model

    @staticmethod
    def build_embedding_text(job: ExtractedJobData) -> str:
        parts = [f"Title: {job.title}"]
        if job.department:
            parts.append(f"Department: {job.department}")
        if job.seniority_level:
            parts.append(f"Seniority: {job.seniority_level.value}")
        parts.append(f"Work Mode: {job.work_mode.value}")
        if job.location:
            loc = ", ".join(p for p in [job.location.city, job.location.state, job.location.country] if p)
            if loc:
                parts.append(f"Location: {loc}")
        parts.append(f"Description:\n{job.description[:4000]}")
        return "\n".join(parts)

    def embed(self, job: ExtractedJobData) -> list[float]:
        model = self._get_model()
        text = self.build_embedding_text(job)
        vector = model.encode(text, normalize_embeddings=True)
        return vector.tolist()
