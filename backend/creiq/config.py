from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://creiq:creiq_local_dev@localhost:5432/creiq"
    cors_origins: str = "http://localhost:3000"
    registry_dir: Path = Path("/app/data/registry")
    cache_dir: Path = Path("/app/data/cache")
    db_pool_max_size: int = 10
    # Largest trade area the API will compute, as a radius in metres or an equivalent polygon area.
    max_trade_area_radius_m: float = 80_000

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
