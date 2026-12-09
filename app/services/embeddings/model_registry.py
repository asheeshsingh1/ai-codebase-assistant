from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EmbeddingModel:
    name: str
    dimensions: int


OPENAI_MODELS: dict[str, EmbeddingModel] = {
    "text-embedding-3-small": EmbeddingModel(
        name="text-embedding-3-small",
        dimensions=1536,
    ),
    "text-embedding-3-large": EmbeddingModel(
        name="text-embedding-3-large",
        dimensions=3072,
    ),
    "text-embedding-ada-002": EmbeddingModel(
        name="text-embedding-ada-002",
        dimensions=1536,
    ),
}

GEMINI_MODELS: dict[str, EmbeddingModel] = {
    "gemini-embedding-001": EmbeddingModel(
        name="gemini-embedding-001",
        dimensions=768,
    ),
    "gemini-embedding-2": EmbeddingModel(
        name="gemini-embedding-2",
        dimensions=768,
    ),
    "text-embedding-004": EmbeddingModel(
        name="text-embedding-004",
        dimensions=768,
    ),
}

OPENROUTER_MODELS: dict[str, EmbeddingModel] = {
    "nvidia/nemotron-3-embed-1b:free": EmbeddingModel(
        name="nvidia/nemotron-3-embed-1b:free",
        dimensions=2048,
    ),
    "openai/text-embedding-3-small": EmbeddingModel(
        name="openai/text-embedding-3-small",
        dimensions=1536,
    ),
    "openai/text-embedding-3-large": EmbeddingModel(
        name="openai/text-embedding-3-large",
        dimensions=3072,
    ),
}
