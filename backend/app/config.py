"""Environment configuration; never log secrets."""
import os
os.environ.setdefault('HF_HUB_DISABLE_XET', '1')
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    """Typed runtime configuration loaded from environment and the local .env file."""
    model_config = SettingsConfigDict(env_prefix="PASSAI_", env_file=".env", extra="ignore")
    material_rating_prior_weight: float = Field(default=5,gt=0)
    material_rating_prior_mean: float = Field(default=1,ge=0,le=2)
    material_match_weight: float = 10
    material_trust_weight: float = 2
    material_rating_weight: float = 2
    material_recency_weight: float = 1
    material_recency_days: float = Field(default=180,gt=0)
    material_provenance_scores: dict[str,float] = Field(default_factory=lambda: {'teacher':1,'student_notes':.7,'unknown':.3,'ai_inference':.1})
    database_url: str = "postgresql+psycopg://passai:passai_local@127.0.0.1:55432/passai?connect_timeout=5"
    redis_url: str = "redis://127.0.0.1:56379/0"
    qdrant_url: str = "http://127.0.0.1:56333"
    storage: Path = Path("data/files")
    cookie_secure: bool = False
    ai_consent: bool = False
    api_key: str = ""
    llm_base: str = ""
    llm_model: str = ""
    embedding_model: str = ""
    embedding_dim: int = 0
    embedding_provider: str = 'remote'
    embedding_local_path: str = ''
    embedding_api_key: str = ''
    embedding_base: str = ''
    retrieval_mode: str = Field(default='bm25', pattern='^(dense|bm25|hybrid|hybrid_rerank)$')
    chunk_strategy: str = Field(default='fixed', pattern='^(fixed|structured)$')
    retrieval_candidates: int = Field(default=32,ge=8,le=100)
    rrf_k: int = Field(default=60,ge=1,le=200)
    rerank_limit: int = Field(default=12,ge=4,le=64)
    reranker_path: str = ''
    reranker_threads: int = Field(default=4,ge=1,le=16)
    dense_min_score: float = Field(default=0.30,ge=-1,le=1)
    rerank_min_score: float = Field(default=0.,ge=0,le=1)
    answer_context_tokens: int = Field(default=3200,ge=256,le=16000)
    variant_context_tokens: int = Field(default=4400,ge=256,le=16000)
    embedding_revision: str = ''
    ai_budget_enabled: bool = True
    daily_model_calls: int = 150
    daily_user_model_calls: int = Field(default=600,ge=1,le=10000)
    daily_token_budget: int = Field(default=300000,ge=1000)
    daily_user_token_budget: int = Field(default=600000,ge=1000)
    auto_generate_answers: bool = False
    simple_model: str = ''
    complex_model: str = ''
    review_model: str = ''
    fallback_model: str = ''
    model_cache_version: str = 'core-v1'
    model_cache_hours: int = Field(default=168,ge=1,le=8760)
    generation_call_budget: int = Field(default=1,ge=1,le=4)
    review_call_budget: int = Field(default=3,ge=0,le=8)
    retry_call_budget: int = Field(default=1,ge=0,le=4)
    repair_attempts: int = Field(default=1,ge=0,le=2)
    review_max_tokens: int = Field(default=900,ge=256,le=4000)
    repair_max_tokens: int = Field(default=4000,ge=256,le=16000)
    model_rates: dict[str,tuple[float,float,float]] = Field(default_factory=dict)
    generation_max_tokens: int = Field(default=6000,ge=1000,le=16000)
    extract_chunk_chars: int = Field(default=2800,ge=1000,le=6000)
    extract_max_segments: int = Field(default=256,ge=8,le=512)
    extract_max_tokens: int = Field(default=10000,ge=1000,le=32000)
    extract_repair_max_groups: int = Field(default=2,ge=0,le=20)
    auto_study_processing: bool = True
    auto_answer_batch_limit: int = Field(default=20,ge=1,le=60)
    vision_max_pages: int = Field(default=6,ge=1,le=20)
    page_routing_mode: str = Field(default='active',pattern='^(active|shadow)$')
    max_running_jobs: int = Field(default=2,ge=1,le=8)
    max_pending_jobs_per_user: int = Field(default=300,ge=10,le=2000)
    max_upload_bytes: int = 30 * 1024 * 1024
    identity_storage: Path = Path('data/identity-private')
    identity_retention_hours: int = 72
    mail_mode: str = 'smtp'
    mail_outbox: Path = Path('data/mail-private')
    smtp_host: str = ''
    smtp_port: int = 587
    smtp_user: str = ''
    smtp_password: str = ''
    smtp_sender: str = ''
    smtp_starttls: bool = True


settings = Settings()


def validate_private_paths():
    """Reject identity/mail storage under static web roots or document storage without printing configuration secrets."""
    public_roots=[Path('frontend/dist').resolve(),Path('frontend/public').resolve(),settings.storage.resolve()]
    for private in (settings.identity_storage.resolve(),settings.mail_outbox.resolve()):
        if any(private==root or private.is_relative_to(root) for root in public_roots):
            raise ValueError('Identity and email storage must be separate from material storage and public web directories')


validate_private_paths()
DASH = bool(os.getenv("DASHSCOPE_API_KEY"))
settings.api_key = settings.api_key or os.getenv("DASHSCOPE_API_KEY" if DASH else "OPENAI_API_KEY", "")
settings.llm_base = settings.llm_base or ("https://dashscope.aliyuncs.com/compatible-mode/v1" if DASH else "https://api.openai.com/v1")
settings.llm_model = settings.llm_model or ("qwen-plus" if DASH else "gpt-4.1-mini")
settings.embedding_model = settings.embedding_model or ("text-embedding-v4" if DASH else "text-embedding-3-small")
settings.embedding_dim = settings.embedding_dim or (1024 if DASH else 1536)
