from alembic import context

import app.agent.models  # 새 모듈의 모델도 여기서 불러와야 자동 생성에 잡힌다
import app.catalog.models
import app.cosmetics.models
import app.order.models
import app.outfit.models
import app.reco.models
import app.shop.models
import app.trend.models
import app.tryon.models  # noqa: F401
from app.db import Base, get_engine

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
